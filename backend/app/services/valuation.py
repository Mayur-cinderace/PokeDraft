from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pokemon_data import CompetitiveStat, DatasetVersion, PokemonEligibility
from app.models.valuation import PokemonValuation, ValuationVersion

FORMULA_VERSION = "v1"
METRIC_WEIGHTS: dict[str, Decimal] = {
    "usage_pct": Decimal("0.35"),
    "win_rate_pct": Decimal("0.30"),
    "top_cut_pct": Decimal("0.20"),
    "championship_pct": Decimal("0.15"),
}
SOURCE_PRIORITY = ["munchstats", "pikalytics"]
GROUPING_PRIORITY = ["online_mega_separate", "mega_separate", "species_including_mega"]


class ValuationError(ValueError):
    """Raised when valuation preconditions fail."""


def select_global_source(
    candidates: list[tuple[str, str, str]],
    source_priority: list[str] | None = None,
    grouping_priority: list[str] | None = None,
) -> tuple[str, str, str] | None:
    """Deterministically select one (source_id, grouping, period_label) for the entire cohort."""
    if not candidates:
        return None
    src_order = {s: idx for idx, s in enumerate(source_priority or SOURCE_PRIORITY)}
    grp_order = {g: idx for idx, g in enumerate(grouping_priority or GROUPING_PRIORITY)}

    def _sort_key(item: tuple[str, str, str]) -> tuple[int, int, str, str]:
        src, grp, period = item
        # Negate period_label via inverted codepoints? Use tuple with reverse sort by passing
        # (-1) or two-pass sort. Two-pass sort is exact and crystal clear.
        return (src_order.get(src, 999), grp_order.get(grp, 999), src, grp)

    # First sort descending by period_label, then ascending by (source_priority, grouping_priority)
    by_period_desc = sorted(set(candidates), key=lambda x: x[2], reverse=True)
    return min(by_period_desc, key=_sort_key)


def round_base_bid(percentile: Decimal) -> int:
    """Compute 10 + 140 * p^1.5, rounded half-up to nearest multiple of 5, clamped to [10, 150]."""
    raw = Decimal("10") + Decimal("140") * (percentile ** Decimal("1.5"))
    multiples = (raw / Decimal("5")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    bid = int(multiples) * 5
    return max(10, min(150, bid))


def compute_cohort_valuations(
    eligible_ids: list[str],
    stats_by_pokemon: dict[str, dict[str, Decimal | None]],
    selected_source: tuple[str, str, str] | None,
) -> list[dict[str, Any]]:
    """Pure deterministic valuation calculation for an eligible Pokémon cohort."""
    metric_keys = list(METRIC_WEIGHTS.keys())

    # 1. Compute independent max per metric across the cohort
    max_per_metric: dict[str, Decimal] = {}
    for k in metric_keys:
        vals = [
            stats_by_pokemon[pid][k]
            for pid in eligible_ids
            if pid in stats_by_pokemon and stats_by_pokemon[pid][k] is not None
        ]
        max_per_metric[k] = max(vals) if vals else Decimal("0")

    # 2. Normalize, renormalize weights, and compute S_p
    prelim: list[dict[str, Any]] = []
    for pid in sorted(eligible_ids):
        raw = stats_by_pokemon.get(pid, dict.fromkeys(metric_keys))
        available = [k for k in metric_keys if raw.get(k) is not None]

        raw_json = {k: (str(raw[k]) if raw.get(k) is not None else None) for k in metric_keys}
        if not available:
            prelim.append(
                {
                    "pokemon_id": pid,
                    "status": "insufficient_data",
                    "score": None,
                    "percentile": None,
                    "base_bid": None,
                    "raw_metrics": raw_json,
                    "normalized_metrics": dict.fromkeys(metric_keys),
                    "effective_weights": dict.fromkeys(metric_keys),
                    "data_coverage": {
                        "available_count": 0,
                        "total_count": 4,
                        "available_metrics": [],
                    },
                    "source_provenance": (
                        {
                            "source_id": selected_source[0],
                            "grouping": selected_source[1],
                            "period_label": selected_source[2],
                            "matched": False,
                        }
                        if selected_source
                        else {"matched": False}
                    ),
                }
            )
            continue

        weight_sum = sum(METRIC_WEIGHTS[k] for k in available)
        norm_json: dict[str, str | None] = {}
        eff_weights: dict[str, str | None] = {}
        score = Decimal("0")

        for k in metric_keys:
            val = raw.get(k)
            if val is None:
                norm_json[k] = None
                eff_weights[k] = None
            else:
                m_max = max_per_metric[k]
                norm_val = (val / m_max) if m_max > Decimal("0") else Decimal("0")
                eff_w = METRIC_WEIGHTS[k] / weight_sum
                norm_json[k] = str(norm_val.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
                eff_weights[k] = str(eff_w.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
                score += eff_w * norm_val

        score_q = score.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        prelim.append(
            {
                "pokemon_id": pid,
                "status": "valued",
                "score": score_q,
                "percentile": None,
                "base_bid": None,
                "raw_metrics": raw_json,
                "normalized_metrics": norm_json,
                "effective_weights": eff_weights,
                "data_coverage": {
                    "available_count": len(available),
                    "total_count": 4,
                    "available_metrics": available,
                },
                "source_provenance": (
                    {
                        "source_id": selected_source[0],
                        "grouping": selected_source[1],
                        "period_label": selected_source[2],
                        "matched": True,
                    }
                    if selected_source
                    else {"matched": True}
                ),
            }
        )

    # 3. Midrank percentile across valued Pokémon
    valued = [r for r in prelim if r["status"] == "valued"]
    n = len(valued)
    if n == 1:
        p = Decimal("0.500000")
        valued[0]["percentile"] = p
        valued[0]["base_bid"] = round_base_bid(p)
    elif n > 1:
        valued_sorted = sorted(valued, key=lambda r: r["score"])
        i = 0
        while i < n:
            j = i
            while j + 1 < n and valued_sorted[j + 1]["score"] == valued_sorted[i]["score"]:
                j += 1
            midrank = Decimal(i + j) / Decimal("2")
            p = (midrank / Decimal(n - 1)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            bid = round_base_bid(p)
            for k in range(i, j + 1):
                valued_sorted[k]["percentile"] = p
                valued_sorted[k]["base_bid"] = bid
            i = j + 1

    return prelim


async def create_valuation_snapshot(
    session: AsyncSession,
    ruleset: str = "champions-md",
) -> dict[str, Any]:
    """Compute and persist an immutable valuation snapshot for the active dataset version."""
    dv = await session.scalar(select(DatasetVersion).where(DatasetVersion.is_active.is_(True)))
    if dv is None:
        raise ValuationError("No active dataset version found.")

    eligible_ids = list(
        (
            await session.scalars(
                select(PokemonEligibility.pokemon_id).where(
                    PokemonEligibility.dataset_version_id == dv.id,
                    PokemonEligibility.ruleset == ruleset,
                )
            )
        ).all()
    )
    if not eligible_ids:
        raise ValuationError(f"No eligible Pokémon found for ruleset '{ruleset}'.")

    stat_rows = (
        await session.scalars(
            select(CompetitiveStat).where(
                CompetitiveStat.dataset_version_id == dv.id,
                CompetitiveStat.ruleset == ruleset,
            )
        )
    ).all()

    candidates = [(s.source_id, s.grouping, s.period_label) for s in stat_rows]
    selected_source = select_global_source(candidates)

    stats_by_pokemon: dict[str, dict[str, Decimal | None]] = {}
    if selected_source is not None:
        sel_src, sel_grp, sel_period = selected_source
        for s in stat_rows:
            if (s.source_id, s.grouping, s.period_label) == (sel_src, sel_grp, sel_period):
                stats_by_pokemon[s.pokemon_id] = {
                    "usage_pct": s.usage_pct,
                    "win_rate_pct": s.win_rate_pct,
                    "top_cut_pct": s.top_cut_pct,
                    "championship_pct": s.championship_pct,
                }

    rows = compute_cohort_valuations(eligible_ids, stats_by_pokemon, selected_source)

    config = {
        "weights": {k: str(v) for k, v in METRIC_WEIGHTS.items()},
        "normalization_method": "max_scaling",
        "percentile_method": "midrank",
        "rounding_config": {"formula": "10 + 140 * p^1.5", "mode": "ROUND_HALF_UP", "step": 5},
        "source_priority": SOURCE_PRIORITY,
        "grouping_priority": GROUPING_PRIORITY,
        "selected_source": (
            {
                "source_id": selected_source[0],
                "grouping": selected_source[1],
                "period_label": selected_source[2],
            }
            if selected_source
            else None
        ),
    }

    vv = ValuationVersion(
        dataset_version_id=dv.id,
        ruleset=ruleset,
        formula_version=FORMULA_VERSION,
        config=config,
        is_active=False,
    )
    session.add(vv)
    await session.flush()

    for r in rows:
        session.add(
            PokemonValuation(
                valuation_version_id=vv.id,
                dataset_version_id=dv.id,
                **r,
            )
        )
    await session.flush()

    await session.execute(
        update(ValuationVersion)
        .where(
            ValuationVersion.dataset_version_id == dv.id,
            ValuationVersion.ruleset == ruleset,
        )
        .values(is_active=False)
    )
    await session.execute(
        update(ValuationVersion).where(ValuationVersion.id == vv.id).values(is_active=True)
    )
    await session.commit()

    valued_count = sum(1 for r in rows if r["status"] == "valued")
    return {
        "valuation_version_id": vv.id,
        "dataset_version_id": dv.id,
        "ruleset": ruleset,
        "formula_version": FORMULA_VERSION,
        "selected_source": config["selected_source"],
        "valued_count": valued_count,
        "insufficient_data_count": len(rows) - valued_count,
    }
