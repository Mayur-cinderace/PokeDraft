from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.pokemon_data import DatasetVersion, PokemonEligibility, PokemonForm, PokemonType
from app.models.valuation import PokemonValuation, ValuationVersion
from app.schemas.valuation import (
    PokemonValuationOut,
    ValuationListResponse,
    ValuationVersionOut,
)

router = APIRouter(tags=["valuation"])


async def _get_active_valuation_version(
    db: AsyncSession,
    ruleset: str = "champions-md",
) -> ValuationVersion:
    dv = await db.scalar(select(DatasetVersion).where(DatasetVersion.is_active.is_(True)))
    if dv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset version found.",
        )
    vv = await db.scalar(
        select(ValuationVersion).where(
            ValuationVersion.dataset_version_id == dv.id,
            ValuationVersion.ruleset == ruleset,
            ValuationVersion.is_active.is_(True),
        )
    )
    if vv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active valuation version found.",
        )
    return vv


@router.get("/valuations/current", response_model=ValuationVersionOut)
async def get_current_valuation(
    db: Annotated[AsyncSession, Depends(get_db)],
    ruleset: str = Query(default="champions-md", max_length=64),
) -> ValuationVersionOut:
    vv = await _get_active_valuation_version(db, ruleset=ruleset)
    valued_count = (
        await db.scalar(
            select(func.count())
            .select_from(PokemonValuation)
            .where(
                PokemonValuation.valuation_version_id == vv.id,
                PokemonValuation.status == "valued",
            )
        )
        or 0
    )
    insuff_count = (
        await db.scalar(
            select(func.count())
            .select_from(PokemonValuation)
            .where(
                PokemonValuation.valuation_version_id == vv.id,
                PokemonValuation.status == "insufficient_data",
            )
        )
        or 0
    )
    return ValuationVersionOut(
        id=vv.id,
        dataset_version_id=vv.dataset_version_id,
        ruleset=vv.ruleset,
        formula_version=vv.formula_version,
        config=vv.config,
        is_active=vv.is_active,
        created_at=vv.created_at,
        valued_count=valued_count,
        insufficient_data_count=insuff_count,
    )


@router.get("/valuations", response_model=ValuationListResponse)
async def list_valuations(
    db: Annotated[AsyncSession, Depends(get_db)],
    ruleset: str = Query(default="champions-md", max_length=64),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    search: str | None = Query(default=None, max_length=64),
    confidence: str | None = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=50),
) -> ValuationListResponse:
    vv = await _get_active_valuation_version(db, ruleset=ruleset)

    stmt = (
        select(PokemonValuation, PokemonForm, PokemonEligibility.confidence)
        .join(
            PokemonForm,
            (PokemonValuation.dataset_version_id == PokemonForm.dataset_version_id)
            & (PokemonValuation.pokemon_id == PokemonForm.id),
        )
        .join(
            PokemonEligibility,
            (PokemonValuation.dataset_version_id == PokemonEligibility.dataset_version_id)
            & (PokemonValuation.pokemon_id == PokemonEligibility.pokemon_id)
            & (PokemonEligibility.ruleset == vv.ruleset),
        )
        .where(PokemonValuation.valuation_version_id == vv.id)
    )

    if status_filter:
        stmt = stmt.where(PokemonValuation.status == status_filter)
    if confidence:
        stmt = stmt.where(PokemonEligibility.confidence == confidence)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            PokemonForm.display_name.ilike(pattern) | PokemonForm.id.ilike(pattern)
        )

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (
        await db.execute(
            stmt.order_by(
                PokemonValuation.base_bid.desc().nulls_last(),
                PokemonValuation.score.desc().nulls_last(),
                PokemonForm.national_dex_number,
                PokemonForm.id,
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    if not rows:
        return ValuationListResponse(items=[], total=total, page=page, page_size=page_size)

    pids = [r[0].pokemon_id for r in rows]
    type_rows = (
        await db.execute(
            select(PokemonType.pokemon_id, PokemonType.type_id)
            .where(
                PokemonType.dataset_version_id == vv.dataset_version_id,
                PokemonType.pokemon_id.in_(pids),
            )
            .order_by(PokemonType.slot)
        )
    ).all()
    types_by_pid: dict[str, list[str]] = {}
    for pid, tid in type_rows:
        types_by_pid.setdefault(pid, []).append(tid)

    items = [
        PokemonValuationOut(
            pokemon_id=val.pokemon_id,
            display_name=form.display_name,
            national_dex_number=form.national_dex_number,
            category=form.category,
            types=types_by_pid.get(val.pokemon_id, []),
            official_artwork_url=form.official_artwork_url,
            eligibility_confidence=conf,
            status=val.status,
            score=val.score,
            percentile=val.percentile,
            base_bid=val.base_bid,
            raw_metrics=val.raw_metrics,
            normalized_metrics=val.normalized_metrics,
            effective_weights=val.effective_weights,
            data_coverage=val.data_coverage,
            source_provenance=val.source_provenance,
        )
        for val, form, conf in rows
    ]
    return ValuationListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/valuations/{pokemon_id}", response_model=PokemonValuationOut)
async def get_pokemon_valuation(
    pokemon_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    ruleset: str = Query(default="champions-md", max_length=64),
) -> PokemonValuationOut:
    vv = await _get_active_valuation_version(db, ruleset=ruleset)
    row = (
        await db.execute(
            select(PokemonValuation, PokemonForm, PokemonEligibility.confidence)
            .join(
                PokemonForm,
                (PokemonValuation.dataset_version_id == PokemonForm.dataset_version_id)
                & (PokemonValuation.pokemon_id == PokemonForm.id),
            )
            .join(
                PokemonEligibility,
                (PokemonValuation.dataset_version_id == PokemonEligibility.dataset_version_id)
                & (PokemonValuation.pokemon_id == PokemonEligibility.pokemon_id)
                & (PokemonEligibility.ruleset == vv.ruleset),
            )
            .where(
                PokemonValuation.valuation_version_id == vv.id,
                PokemonValuation.pokemon_id == pokemon_id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pokemon valuation not found.",
        )

    val, form, conf = row
    type_rows = (
        await db.scalars(
            select(PokemonType.type_id)
            .where(
                PokemonType.dataset_version_id == vv.dataset_version_id,
                PokemonType.pokemon_id == pokemon_id,
            )
            .order_by(PokemonType.slot)
        )
    ).all()

    return PokemonValuationOut(
        pokemon_id=val.pokemon_id,
        display_name=form.display_name,
        national_dex_number=form.national_dex_number,
        category=form.category,
        types=list(type_rows),
        official_artwork_url=form.official_artwork_url,
        eligibility_confidence=conf,
        status=val.status,
        score=val.score,
        percentile=val.percentile,
        base_bid=val.base_bid,
        raw_metrics=val.raw_metrics,
        normalized_metrics=val.normalized_metrics,
        effective_weights=val.effective_weights,
        data_coverage=val.data_coverage,
        source_provenance=val.source_provenance,
    )
