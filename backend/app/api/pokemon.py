from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.pokemon_data import (
    Ability,
    CompetitiveStat,
    DatasetVersion,
    MegaEvolution,
    Move,
    PokemonAbility,
    PokemonChampionsMove,
    PokemonEligibility,
    PokemonForm,
    PokemonType,
)
from app.schemas.pokemon import (
    AbilityOut,
    BaseStatsOut,
    CompetitiveStatOut,
    DatasetVersionSummary,
    EligibilityOut,
    MegaLinkOut,
    MoveOut,
    PokemonDetailOut,
    PokemonListResponse,
    PokemonSummaryOut,
)

router = APIRouter(tags=["pokemon"])


async def _get_active_version(db: AsyncSession) -> DatasetVersion:
    dv = await db.scalar(select(DatasetVersion).where(DatasetVersion.is_active.is_(True)))
    if dv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset version found.",
        )
    return dv


@router.get("/datasets/current", response_model=DatasetVersionSummary)
async def get_current_dataset(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DatasetVersionSummary:
    dv = await _get_active_version(db)
    forms_count = await db.scalar(
        select(func.count()).select_from(PokemonForm).where(PokemonForm.dataset_version_id == dv.id)
    )
    elig_count = await db.scalar(
        select(func.count())
        .select_from(PokemonEligibility)
        .where(PokemonEligibility.dataset_version_id == dv.id)
    )
    mega_count = await db.scalar(
        select(func.count())
        .select_from(MegaEvolution)
        .where(MegaEvolution.dataset_version_id == dv.id)
    )
    return DatasetVersionSummary(
        id=dv.id,
        version=dv.version,
        retrieved_at=dv.retrieved_at,
        source_checksum=dv.source_checksum,
        pokemon_forms_count=forms_count or 0,
        eligible_forms_count=elig_count or 0,
        mega_evolutions_count=mega_count or 0,
    )


@router.get("/pokemon", response_model=PokemonListResponse)
async def list_pokemon(
    db: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = Query(default=None, max_length=64),
    type_name: str | None = Query(default=None, alias="type", max_length=32),
    category: str | None = Query(default=None, max_length=32),
    eligible_only: bool = Query(default=False),
    confidence: str | None = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=50),
) -> PokemonListResponse:
    dv = await _get_active_version(db)

    base_stmt = select(PokemonForm).where(PokemonForm.dataset_version_id == dv.id)

    if search:
        pattern = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            PokemonForm.display_name.ilike(pattern) | PokemonForm.id.ilike(pattern)
        )
    if category:
        base_stmt = base_stmt.where(PokemonForm.category == category)
    if type_name:
        type_subq = select(PokemonType.pokemon_id).where(
            PokemonType.dataset_version_id == dv.id,
            PokemonType.type_id == type_name.lower(),
        )
        base_stmt = base_stmt.where(PokemonForm.id.in_(type_subq))
    if eligible_only or confidence:
        elig_subq = select(PokemonEligibility.pokemon_id).where(
            PokemonEligibility.dataset_version_id == dv.id
        )
        if confidence:
            elig_subq = elig_subq.where(PokemonEligibility.confidence == confidence)
        base_stmt = base_stmt.where(PokemonForm.id.in_(elig_subq))

    total = await db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    rows = (
        await db.scalars(
            base_stmt.order_by(PokemonForm.national_dex_number, PokemonForm.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    if not rows:
        return PokemonListResponse(items=[], total=total, page=page, page_size=page_size)

    row_ids = [r.id for r in rows]
    type_rows = (
        await db.execute(
            select(PokemonType.pokemon_id, PokemonType.type_id)
            .where(
                PokemonType.dataset_version_id == dv.id,
                PokemonType.pokemon_id.in_(row_ids),
            )
            .order_by(PokemonType.slot)
        )
    ).all()
    types_by_pid: dict[str, list[str]] = {}
    for pid, tid in type_rows:
        types_by_pid.setdefault(pid, []).append(tid)

    elig_rows = (
        await db.scalars(
            select(PokemonEligibility).where(
                PokemonEligibility.dataset_version_id == dv.id,
                PokemonEligibility.pokemon_id.in_(row_ids),
            )
        )
    ).all()
    elig_by_pid = {
        e.pokemon_id: EligibilityOut(
            ruleset=e.ruleset,
            status=e.status,
            confidence=e.confidence,
            verification=e.verification,
            source_id=e.source_id,
            source_url=e.source_url,
            showdown_id=e.showdown_id,
            showdown_tier=e.showdown_tier,
            restrictions=e.restrictions,
        )
        for e in elig_rows
    }

    items = [
        PokemonSummaryOut(
            id=r.id,
            national_dex_number=r.national_dex_number,
            species_id=r.species_id,
            species_name=r.species_name,
            display_name=r.display_name,
            form_name=r.form_name,
            category=r.category,
            types=types_by_pid.get(r.id, []),
            official_artwork_url=r.official_artwork_url,
            eligibility=elig_by_pid.get(r.id),
        )
        for r in rows
    ]
    return PokemonListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/pokemon/{pokemon_id}", response_model=PokemonDetailOut)
async def get_pokemon_detail(
    pokemon_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PokemonDetailOut:
    dv = await _get_active_version(db)
    form = await db.scalar(
        select(PokemonForm).where(
            PokemonForm.dataset_version_id == dv.id,
            PokemonForm.id == pokemon_id,
        )
    )
    if form is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pokemon not found.")

    type_rows = (
        await db.scalars(
            select(PokemonType.type_id)
            .where(
                PokemonType.dataset_version_id == dv.id,
                PokemonType.pokemon_id == form.id,
            )
            .order_by(PokemonType.slot)
        )
    ).all()

    elig = await db.scalar(
        select(PokemonEligibility).where(
            PokemonEligibility.dataset_version_id == dv.id,
            PokemonEligibility.pokemon_id == form.id,
        )
    )

    ab_rows = (
        await db.execute(
            select(Ability, PokemonAbility.slot, PokemonAbility.is_hidden)
            .join(
                PokemonAbility,
                (Ability.dataset_version_id == PokemonAbility.dataset_version_id)
                & (Ability.id == PokemonAbility.ability_id),
            )
            .where(
                PokemonAbility.dataset_version_id == dv.id,
                PokemonAbility.pokemon_id == form.id,
            )
            .order_by(PokemonAbility.slot)
        )
    ).all()

    move_rows = (
        await db.scalars(
            select(Move)
            .join(
                PokemonChampionsMove,
                (Move.dataset_version_id == PokemonChampionsMove.dataset_version_id)
                & (Move.id == PokemonChampionsMove.move_id),
            )
            .where(
                PokemonChampionsMove.dataset_version_id == dv.id,
                PokemonChampionsMove.pokemon_id == form.id,
            )
            .order_by(Move.name)
        )
    ).all()

    base_link = await db.execute(
        select(MegaEvolution, PokemonForm.display_name)
        .join(
            PokemonForm,
            (MegaEvolution.dataset_version_id == PokemonForm.dataset_version_id)
            & (MegaEvolution.base_pokemon_id == PokemonForm.id),
        )
        .where(
            MegaEvolution.dataset_version_id == dv.id,
            MegaEvolution.pokemon_id == form.id,
        )
    )
    base_row = base_link.first()
    base_pokemon = (
        MegaLinkOut(
            pokemon_id=base_row[0].base_pokemon_id,
            display_name=base_row[1],
            required_item=base_row[0].required_item,
            required_move=base_row[0].required_move,
        )
        if base_row
        else None
    )

    mega_rows = (
        await db.execute(
            select(MegaEvolution, PokemonForm.display_name)
            .join(
                PokemonForm,
                (MegaEvolution.dataset_version_id == PokemonForm.dataset_version_id)
                & (MegaEvolution.pokemon_id == PokemonForm.id),
            )
            .where(
                MegaEvolution.dataset_version_id == dv.id,
                MegaEvolution.base_pokemon_id == form.id,
            )
            .order_by(PokemonForm.display_name)
        )
    ).all()

    stat_rows = (
        await db.scalars(
            select(CompetitiveStat)
            .where(
                CompetitiveStat.dataset_version_id == dv.id,
                CompetitiveStat.pokemon_id == form.id,
            )
            .order_by(
                CompetitiveStat.ruleset, CompetitiveStat.source_id, CompetitiveStat.period_label
            )
        )
    ).all()

    return PokemonDetailOut(
        id=form.id,
        national_dex_number=form.national_dex_number,
        species_id=form.species_id,
        species_name=form.species_name,
        display_name=form.display_name,
        form_name=form.form_name,
        category=form.category,
        types=list(type_rows),
        official_artwork_url=form.official_artwork_url,
        eligibility=(
            EligibilityOut(
                ruleset=elig.ruleset,
                status=elig.status,
                confidence=elig.confidence,
                verification=elig.verification,
                source_id=elig.source_id,
                source_url=elig.source_url,
                showdown_id=elig.showdown_id,
                showdown_tier=elig.showdown_tier,
                restrictions=elig.restrictions,
            )
            if elig
            else None
        ),
        generation=form.generation,
        is_battle_only=form.is_battle_only,
        is_legendary=form.is_legendary,
        is_mythical=form.is_mythical,
        abilities_status=form.abilities_status,
        base_stats=BaseStatsOut(
            hp=form.hp,
            attack=form.attack,
            defense=form.defense,
            sp_attack=form.sp_attack,
            sp_defense=form.sp_defense,
            speed=form.speed,
        ),
        abilities=[
            AbilityOut(
                id=ab.id,
                name=ab.name,
                slot=slot,
                is_hidden=is_hidden,
                short_effect=ab.short_effect,
            )
            for ab, slot, is_hidden in ab_rows
        ],
        champions_moves=[
            MoveOut(
                id=m.id,
                name=m.name,
                type_id=m.type_id,
                damage_class=m.damage_class,
                power=m.power,
                pp=m.pp,
                accuracy=m.accuracy,
                priority=m.priority,
            )
            for m in move_rows
        ],
        base_pokemon=base_pokemon,
        mega_forms=[
            MegaLinkOut(
                pokemon_id=mg.pokemon_id,
                display_name=disp,
                required_item=mg.required_item,
                required_move=mg.required_move,
            )
            for mg, disp in mega_rows
        ],
        competitive_stats=[
            CompetitiveStatOut(
                ruleset=s.ruleset,
                source_id=s.source_id,
                source_url=s.source_url,
                grouping=s.grouping,
                period_label=s.period_label,
                usage_pct=s.usage_pct,
                win_rate_pct=s.win_rate_pct,
                top_cut_pct=s.top_cut_pct,
                championship_pct=s.championship_pct,
                sample_size=s.sample_size,
            )
            for s in stat_rows
        ],
    )
