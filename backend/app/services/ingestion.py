import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pokemon_data import (
    Ability,
    ChampionshipResult,
    CompetitiveStat,
    DatasetVersion,
    MegaEvolution,
    Move,
    PokemonAbility,
    PokemonChampionsMove,
    PokemonEligibility,
    PokemonForm,
    PokemonType,
    Type,
    TypeMatchup,
)
from app.schemas.ingestion import (
    AbilityIn,
    ChampionshipResultIn,
    ChampionsLearnsetIn,
    ChampionsMoveOverrideIn,
    EligibilityIn,
    MegaEvolutionIn,
    MoveIn,
    PokemonFormIn,
    TypeIn,
)


class IngestionValidationError(ValueError):
    """Raised when dataset preflight validation or version immutability fails."""


SOURCE_FILES = [
    "reference/types.json",
    "reference/abilities.json",
    "reference/moves.json",
    "reference/pokemon.json",
    "reference/mega_evolutions.json",
    "competitive/champions_move_overrides.json",
    "competitive/champions_learnsets.json",
    "competitive/eligibility.json",
    "competitive/championship_results.json",
    "competitive/tournament_usage.json",
    "competitive/win_rates.json",
    "competitive/md_online_stats.json",
]


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise IngestionValidationError(f"Missing required dataset file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def compute_manifest(source_dir: Path) -> tuple[str, date, str, dict[str, str]]:
    """Compute per-file SHA-256 manifest and combined source_checksum."""
    file_hashes: dict[str, str] = {}
    combined = hashlib.sha256()
    for rel in sorted(SOURCE_FILES):
        fp = source_dir / rel
        if not fp.exists():
            raise IngestionValidationError(f"Missing required dataset file: {rel}")
        digest = hashlib.sha256(fp.read_bytes()).hexdigest()
        file_hashes[rel] = digest
        combined.update(f"{rel}:{digest}\n".encode())

    elig_meta = _load_json(source_dir / "competitive/eligibility.json").get("meta", {})
    version = str(elig_meta.get("dataset_version") or "unknown")
    retrieved_raw = str(elig_meta.get("retrieved") or "2026-12-23")
    retrieved_at = date.fromisoformat(retrieved_raw)
    return version, retrieved_at, combined.hexdigest(), file_hashes


async def ingest_dataset(session: AsyncSession, source_dir: Path) -> dict[str, Any]:
    """Validate and transactionally ingest a pokemon-data release."""
    version, retrieved_at, source_checksum, manifest = compute_manifest(source_dir)

    # Load and validate all source files in memory before any DB write
    types_raw = [
        TypeIn.model_validate(r) for r in _load_json(source_dir / "reference/types.json")["records"]
    ]
    abilities_raw = [
        AbilityIn.model_validate(r)
        for r in _load_json(source_dir / "reference/abilities.json")["records"]
    ]
    moves_raw = [
        MoveIn.model_validate(r) for r in _load_json(source_dir / "reference/moves.json")["records"]
    ]
    pokemon_raw = [
        PokemonFormIn.model_validate(r)
        for r in _load_json(source_dir / "reference/pokemon.json")["records"]
    ]
    megas_raw = [
        MegaEvolutionIn.model_validate(r)
        for r in _load_json(source_dir / "reference/mega_evolutions.json")["records"]
    ]
    overrides_raw = [
        ChampionsMoveOverrideIn.model_validate(r)
        for r in _load_json(source_dir / "competitive/champions_move_overrides.json")["records"]
    ]
    learnsets_raw = [
        ChampionsLearnsetIn.model_validate(r)
        for r in _load_json(source_dir / "competitive/champions_learnsets.json")["records"]
    ]
    elig_json = _load_json(source_dir / "competitive/eligibility.json")
    raw_reg = (
        str(elig_json.get("meta", {}).get("ruleset", {}).get("regulation_set") or "champions-md")
        .lower()
        .replace(" ", "-")
    )
    if raw_reg == "m-d":
        raw_reg = "md"
    elig_ruleset = raw_reg if raw_reg.startswith("champions-") else f"champions-{raw_reg}"
    elig_raw = [EligibilityIn.model_validate(r) for r in elig_json["records"]]

    champ_json = _load_json(source_dir / "competitive/championship_results.json")
    events_meta = {e["id"]: e for e in champ_json.get("meta", {}).get("events", [])}
    champ_raw = [ChampionshipResultIn.model_validate(r) for r in champ_json["records"]]

    usage_json = _load_json(source_dir / "competitive/tournament_usage.json")
    win_json = _load_json(source_dir / "competitive/win_rates.json")
    online_json = _load_json(source_dir / "competitive/md_online_stats.json")

    # Preflight referential integrity & duplicate checks
    type_ids = {t.id for t in types_raw}
    ability_ids = {a.id for a in abilities_raw}
    showdown_to_move_id = {m.id.replace("-", ""): m.id for m in moves_raw}
    pokemon_ids = {p.id for p in pokemon_raw}

    # arceus-unknown in PokéAPI uses type "unknown" which is not in types.json
    extra_types: list[dict[str, Any]] = []
    if any("unknown" in p.types for p in pokemon_raw) and "unknown" not in type_ids:
        type_ids.add("unknown")
        extra_types.append({"dataset_version_id": None, "id": "unknown", "pokeapi_id": 10001})

    if len(pokemon_ids) != len(pokemon_raw):
        raise IngestionValidationError("Duplicate pokemon_id detected in pokemon.json")

    for t in types_raw:
        for def_type in t.damage_multipliers:
            if def_type not in type_ids:
                raise IngestionValidationError(f"Unknown defending type '{def_type}' in types.json")

    for m in moves_raw:
        if m.type is not None and m.type not in type_ids:
            raise IngestionValidationError(f"Unknown move type '{m.type}' on move '{m.id}'")

    for p in pokemon_raw:
        for pt in p.types:
            if pt not in type_ids:
                raise IngestionValidationError(f"Unknown type '{pt}' on pokemon '{p.id}'")
        for ab in p.abilities:
            if ab.id not in ability_ids:
                raise IngestionValidationError(f"Unknown ability '{ab.id}' on pokemon '{p.id}'")

    for mg in megas_raw:
        if mg.pokemon_id not in pokemon_ids or mg.base_pokemon_id not in pokemon_ids:
            raise IngestionValidationError(
                f"Invalid Mega link: {mg.pokemon_id} -> {mg.base_pokemon_id}"
            )

    for ls in learnsets_raw:
        if ls.pokemon_id not in pokemon_ids:
            raise IngestionValidationError(
                f"Unknown pokemon_id '{ls.pokemon_id}' in champions_learnsets"
            )
        for sm in ls.showdown_move_ids or []:
            if sm not in showdown_to_move_id:
                raise IngestionValidationError(
                    f"Unknown Champions move '{sm}' on '{ls.pokemon_id}'"
                )

    for el in elig_raw:
        if el.pokemon_id not in pokemon_ids:
            raise IngestionValidationError(
                f"Unknown pokemon_id '{el.pokemon_id}' in eligibility.json"
            )
        if not el.source_id and not el.source_url and not el.verification:
            raise IngestionValidationError(f"Eligibility '{el.pokemon_id}' lacks source provenance")

    for cr in champ_raw:
        for tid in cr.team or []:
            if tid not in pokemon_ids:
                raise IngestionValidationError(
                    f"Unknown team pokemon '{tid}' in championship_results"
                )

    # Build normalized competitive_stats rows & validate pokemon_id references
    stats_map: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for row in usage_json.get("records", []):
        pid = row["pokemon_id"]
        if pid not in pokemon_ids:
            raise IngestionValidationError(f"Unknown pokemon_id '{pid}' in tournament_usage.json")
        key = (pid, "champions-mc", str(row["event_id"]), str(row["grouping"]), "")
        entry = stats_map.setdefault(
            key,
            {
                "pokemon_id": pid,
                "ruleset": "champions-mc",
                "source_id": str(row["event_id"]),
                "source_url": row.get("source_url"),
                "grouping": str(row["grouping"]),
                "period_label": "",
                "usage_pct": None,
                "win_rate_pct": None,
                "top_cut_pct": None,
                "championship_pct": None,
                "sample_size": None,
            },
        )
        entry["usage_pct"] = (
            Decimal(str(row["usage_pct"])) if row.get("usage_pct") is not None else None
        )
        entry["top_cut_pct"] = (
            Decimal(str(row["top_cut_pct"])) if row.get("top_cut_pct") is not None else None
        )
        entry["sample_size"] = row.get("team_count")

    for row in win_json.get("records", []):
        pid = row["pokemon_id"]
        if pid not in pokemon_ids:
            raise IngestionValidationError(f"Unknown pokemon_id '{pid}' in win_rates.json")
        key = (pid, "champions-mc", str(row["event_id"]), str(row["grouping"]), "")
        entry = stats_map.setdefault(
            key,
            {
                "pokemon_id": pid,
                "ruleset": "champions-mc",
                "source_id": str(row["event_id"]),
                "source_url": row.get("source_url"),
                "grouping": str(row["grouping"]),
                "period_label": "",
                "usage_pct": None,
                "win_rate_pct": None,
                "top_cut_pct": None,
                "championship_pct": None,
                "sample_size": None,
            },
        )
        entry["win_rate_pct"] = (
            Decimal(str(row["win_rate_pct"])) if row.get("win_rate_pct") is not None else None
        )

    for row in online_json.get("records", []):
        pid = row["pokemon_id"]
        if pid not in pokemon_ids:
            raise IngestionValidationError(f"Unknown pokemon_id '{pid}' in md_online_stats.json")
        key = (pid, "champions-md", str(row["source_id"]), "online_mega_separate", "2026-12")
        stats_map[key] = {
            "pokemon_id": pid,
            "ruleset": "champions-md",
            "source_id": str(row["source_id"]),
            "source_url": row.get("source_url"),
            "grouping": "online_mega_separate",
            "period_label": "2026-12",
            "usage_pct": Decimal(str(row["usage_pct"]))
            if row.get("usage_pct") is not None
            else None,
            "win_rate_pct": (
                Decimal(str(row["win_rate_pct"])) if row.get("win_rate_pct") is not None else None
            ),
            "top_cut_pct": (
                Decimal(str(row["top16_usage_pct"]))
                if row.get("top16_usage_pct") is not None
                else None
            ),
            "championship_pct": None,
            "sample_size": row.get("win_rate_games"),
        }

    overrides_by_showdown = {o.showdown_move_id: o.overrides for o in overrides_raw}

    # Transactional DB write
    existing = await session.scalar(select(DatasetVersion).where(DatasetVersion.version == version))
    if existing is not None:
        if existing.source_checksum != source_checksum:
            raise IngestionValidationError(
                f"Dataset version '{version}' already exists with a different checksum"
            )
        dv_id = existing.id
    else:
        dv = DatasetVersion(
            version=version,
            retrieved_at=retrieved_at,
            source_checksum=source_checksum,
            manifest=manifest,
            is_active=False,
        )
        session.add(dv)
        await session.flush()
        dv_id = dv.id

    async def _upsert(model: Any, rows: list[dict[str, Any]], conflict_cols: list[str]) -> None:
        if not rows:
            return
        chunk_size = 500
        for i in range(0, len(rows), chunk_size):
            stmt = pg_insert(model).values(rows[i : i + chunk_size])
            stmt = stmt.on_conflict_do_nothing(index_elements=conflict_cols)
            await session.execute(stmt)

    await _upsert(
        Type,
        [{"dataset_version_id": dv_id, "id": t.id, "pokeapi_id": t.pokeapi_id} for t in types_raw]
        + [{**et, "dataset_version_id": dv_id} for et in extra_types],
        ["dataset_version_id", "id"],
    )
    await _upsert(
        TypeMatchup,
        [
            {
                "dataset_version_id": dv_id,
                "attacking_type_id": t.id,
                "defending_type_id": def_t,
                "damage_multiplier": Decimal(str(mult)),
            }
            for t in types_raw
            for def_t, mult in t.damage_multipliers.items()
        ],
        ["dataset_version_id", "attacking_type_id", "defending_type_id"],
    )
    await _upsert(
        Ability,
        [
            {
                "dataset_version_id": dv_id,
                "id": a.id,
                "pokeapi_id": a.pokeapi_id,
                "name": a.name,
                "generation": a.generation,
                "is_main_series": a.is_main_series,
                "short_effect": a.short_effect,
            }
            for a in abilities_raw
        ],
        ["dataset_version_id", "id"],
    )
    await _upsert(
        Move,
        [
            {
                "dataset_version_id": dv_id,
                "id": m.id,
                "pokeapi_id": m.pokeapi_id,
                "name": m.name,
                "type_id": m.type,
                "damage_class": m.damage_class,
                "power": m.power,
                "pp": m.pp,
                "accuracy": m.accuracy,
                "priority": m.priority,
                "champions_overrides": overrides_by_showdown.get(m.id.replace("-", "")),
            }
            for m in moves_raw
        ],
        ["dataset_version_id", "id"],
    )
    await _upsert(
        PokemonForm,
        [
            {
                "dataset_version_id": dv_id,
                "id": p.id,
                "pokeapi_pokemon_id": p.pokeapi_pokemon_id,
                "pokeapi_form_id": p.pokeapi_form_id,
                "species_id": p.species_id,
                "national_dex_number": p.national_dex_number,
                "generation": p.generation,
                "species_name": p.species_name,
                "display_name": p.display_name,
                "form_name": p.form_name,
                "category": p.category,
                "is_battle_only": p.is_battle_only,
                "is_legendary": p.is_legendary,
                "is_mythical": p.is_mythical,
                "abilities_status": p.abilities_status,
                "hp": p.base_stats.hp,
                "attack": p.base_stats.attack,
                "defense": p.base_stats.defense,
                "sp_attack": p.base_stats.special_attack,
                "sp_defense": p.base_stats.special_defense,
                "speed": p.base_stats.speed,
                "official_artwork_url": p.official_artwork_url,
            }
            for p in pokemon_raw
        ],
        ["dataset_version_id", "id"],
    )
    await _upsert(
        PokemonType,
        [
            {
                "dataset_version_id": dv_id,
                "pokemon_id": p.id,
                "slot": idx + 1,
                "type_id": pt,
            }
            for p in pokemon_raw
            for idx, pt in enumerate(p.types)
        ],
        ["dataset_version_id", "pokemon_id", "slot"],
    )
    await _upsert(
        PokemonAbility,
        [
            {
                "dataset_version_id": dv_id,
                "pokemon_id": p.id,
                "slot": ab.slot,
                "ability_id": ab.id,
                "is_hidden": ab.is_hidden,
            }
            for p in pokemon_raw
            for ab in p.abilities
        ],
        ["dataset_version_id", "pokemon_id", "slot"],
    )
    await _upsert(
        MegaEvolution,
        [
            {
                "dataset_version_id": dv_id,
                "pokemon_id": mg.pokemon_id,
                "base_pokemon_id": mg.base_pokemon_id,
                "required_item": mg.required_item,
                "required_move": mg.required_move,
                "base_link_source": mg.base_link_source,
            }
            for mg in megas_raw
        ],
        ["dataset_version_id", "pokemon_id"],
    )
    await _upsert(
        PokemonChampionsMove,
        [
            {
                "dataset_version_id": dv_id,
                "pokemon_id": ls.pokemon_id,
                "move_id": showdown_to_move_id[sm],
            }
            for ls in learnsets_raw
            for sm in dict.fromkeys(ls.showdown_move_ids or [])
        ],
        ["dataset_version_id", "pokemon_id", "move_id"],
    )
    await _upsert(
        PokemonEligibility,
        [
            {
                "dataset_version_id": dv_id,
                "pokemon_id": el.pokemon_id,
                "ruleset": elig_ruleset,
                "status": el.status,
                "confidence": el.confidence,
                "verification": el.verification,
                "source_id": el.source_id or el.verification,
                "source_url": el.source_url,
                "showdown_id": el.showdown_id,
                "showdown_tier": el.showdown_tier,
                "restrictions": el.restrictions,
            }
            for el in elig_raw
        ],
        ["dataset_version_id", "pokemon_id", "ruleset"],
    )
    await _upsert(
        ChampionshipResult,
        [
            {
                "dataset_version_id": dv_id,
                "event_id": cr.event_id,
                "event_name": str(events_meta.get(cr.event_id, {}).get("name") or cr.event_id),
                "event_dates": events_meta.get(cr.event_id, {}).get("dates"),
                "ruleset": str(
                    events_meta.get(cr.event_id, {}).get("regulation_set") or "champions-mc"
                )
                .lower()
                .replace(" ", "-"),
                "division": str(events_meta.get(cr.event_id, {}).get("division") or ""),
                "placement": cr.placement,
                "player": cr.player,
                "record": cr.record,
                "team_pokemon_ids": cr.team,
                "team_status": cr.team_status,
                "source_url": cr.source_url,
                "country": cr.country,
            }
            for cr in champ_raw
        ],
        ["dataset_version_id", "event_id", "division", "placement", "player"],
    )
    await _upsert(
        CompetitiveStat,
        [{"dataset_version_id": dv_id, **row} for row in stats_map.values()],
        ["dataset_version_id", "pokemon_id", "ruleset", "source_id", "grouping", "period_label"],
    )

    # Activate this version only after all inserts succeed
    await session.execute(update(DatasetVersion).values(is_active=False))
    await session.execute(
        update(DatasetVersion).where(DatasetVersion.id == dv_id).values(is_active=True)
    )
    await session.commit()

    return {
        "dataset_version_id": dv_id,
        "version": version,
        "pokemon_forms": len(pokemon_raw),
        "mega_evolutions": len(megas_raw),
        "eligibility": len(elig_raw),
        "championship_results": len(champ_raw),
        "competitive_stats": len(stats_map),
    }
