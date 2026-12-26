"""Random Battle: two generated teams, no room or auction. The AI's sets never leave the server."""

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.battle import ChoiceIn, _engine, _play, _record
from app.core.database import get_db
from app.models.battle import RandomBattle
from app.models.pokemon_data import DatasetVersion, PokemonForm
from app.services.room import hash_secret

router = APIRouter(prefix="/random-battles", tags=["random battle"])


def _owner(authorization: Annotated[str, Header()] = "") -> str:
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(key) <= 128:
        raise HTTPException(401, "Missing random battle key.")
    return hash_secret(key).hex()


Owner = Annotated[str, Depends(_owner)]
Db = Annotated[AsyncSession, Depends(get_db)]


async def _new_teams(match: RandomBattle) -> dict:
    """Give the match fresh teams and return the opening view."""
    match.seed = secrets.randbelow(60000)
    teams = (await _engine("/random", {"seed": secrets.randbelow(2**31)}))["teams"]
    match.sides = [
        {"name": name, "pokemon_ids": [s["pokemon_id"] for s in sets], "sets": sets}
        for name, sets in zip(("You (1)", "AI (2)"), teams, strict=True)
    ]
    match.inputs = []
    result = await _play(match)
    _record(match, result)
    return result["view"]


async def _out(db: AsyncSession, match: RandomBattle, view: dict) -> dict:
    ids = {i for side in match.sides for i in side["pokemon_ids"]}
    async with db.begin():
        rows = await db.execute(
            select(PokemonForm.id, PokemonForm.official_artwork_url)
            .join(DatasetVersion, DatasetVersion.id == PokemonForm.dataset_version_id)
            .where(DatasetVersion.is_active.is_(True), PokemonForm.id.in_(ids))
        )
        art = dict(rows.all())
    return {
        "id": str(match.id),
        "status": match.status,
        "step": len(match.inputs),
        "rerolls": match.rerolls,
        "winner": match.winner,
        "art": [[art.get(i) for i in side["pokemon_ids"]] for side in match.sides],
        # Only the player's own sets.
        "team": match.sides[0]["sets"],
        "view": view,
    }


async def _own(db: AsyncSession, owner: str, match_id: UUID) -> RandomBattle:
    """Lock the caller's own battle. Use inside a transaction."""
    match = await db.get(RandomBattle, match_id, with_for_update=True, populate_existing=True)
    if not match or match.owner_hash != owner:
        raise HTTPException(404, "Battle not found.")
    return match


@router.get("")
async def list_random_battles(owner: Owner, db: Db) -> dict:
    async with db.begin():
        rows = await db.scalars(
            select(RandomBattle)
            .where(RandomBattle.owner_hash == owner)
            .order_by((RandomBattle.status == "live").desc(), RandomBattle.created_at.desc())
            .limit(10)
        )
        matches = list(rows)
        ids = {i for m in matches for s in m.sides for i in s["pokemon_ids"]}
        found = await db.execute(
            select(PokemonForm.id, PokemonForm.official_artwork_url).where(PokemonForm.id.in_(ids))
        )
        art = dict(found.all())
        battles = [
            {
                "names": [s["name"] for s in m.sides],
                "art": art,
                "id": str(m.id),
                "status": m.status,
                "winner": m.winner,
                "turns": m.turns,
                "log": m.log,
            }
            for m in matches
        ]
    return {"battles": battles}


@router.post("")
async def start_random_battle(owner: Owner, db: Db) -> dict:
    match = RandomBattle(owner_hash=owner, status="live", rerolls=0)
    view = await _new_teams(match)
    try:
        async with db.begin():
            db.add(match)
    except IntegrityError as exc:
        raise HTTPException(409, "Finish or forfeit your current battle first.") from exc
    return await _out(db, match, view)


@router.get("/{match_id}")
async def get_random_battle(match_id: UUID, owner: Owner, db: Db) -> dict:
    async with db.begin():
        match = await _own(db, owner, match_id)
    return await _out(db, match, (await _play(match))["view"])


@router.post("/{match_id}/reroll")
async def reroll_random_battle(match_id: UUID, owner: Owner, db: Db) -> dict:
    async with db.begin():
        match = await _own(db, owner, match_id)
        if match.status != "live" or match.inputs:
            raise HTTPException(409, "Teams can only be rerolled before the battle starts.")
        view = await _new_teams(match)
        match.rerolls += 1
    return await _out(db, match, view)


@router.post("/{match_id}/choose")
async def choose_in_random_battle(match_id: UUID, body: ChoiceIn, owner: Owner, db: Db) -> dict:
    async with db.begin():
        match = await _own(db, owner, match_id)
        if match.status != "live" or body.step != len(match.inputs):
            raise HTTPException(409, "The battle has moved on. It has been refreshed.")
        result = await _play(match, body.choice)
        _record(match, result)
    return await _out(db, match, result["view"])


@router.post("/{match_id}/forfeit")
async def forfeit_random_battle(match_id: UUID, owner: Owner, db: Db) -> dict:
    async with db.begin():
        match = await _own(db, owner, match_id)
        if match.status == "live":
            match.status, match.winner = "finished", match.sides[1]["name"]
            match.log = [*match.log, f"|forfeit|{match.sides[0]['name']}", f"|win|{match.winner}"]
    return {"id": str(match.id), "status": match.status, "winner": match.winner}
