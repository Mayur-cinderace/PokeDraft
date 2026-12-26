"""Doubles battles for drafted teams. Auction data is read through the auction service only."""

import asyncio
import json
import secrets
import urllib.error
import urllib.request
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auction import _credential
from app.core.config import settings
from app.core.database import get_db
from app.models.auction import AuctionSession
from app.models.battle import BattleMatch, BattleTeam
from app.models.pokemon_data import PokemonForm
from app.services.auction import AuctionService
from app.services.room import hash_secret

router = APIRouter(prefix="/rooms/{room_code}/battle", tags=["battle"])
TEAM_SIZE = 6


class TeamIn(BaseModel):
    pokemon_ids: list[str] = Field(min_length=TEAM_SIZE, max_length=TEAM_SIZE)


class SetIn(BaseModel):
    pokemon_id: str = Field(max_length=64)
    moves: list[str] = Field(min_length=1, max_length=4)
    ability: str = Field(max_length=64)
    item: str = Field(default="", max_length=64)
    nature: str = Field(max_length=32)
    evs: dict[str, int]


class SetsIn(BaseModel):
    sets: list[SetIn] = Field(min_length=TEAM_SIZE, max_length=TEAM_SIZE)


class ChoiceIn(BaseModel):
    choice: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9 ,+\-]+$")
    # How many choices the screen had seen, so a repeated or stale request is not applied twice.
    step: int = Field(ge=0)


class TestBattleIn(BaseModel):
    opponent_player_id: UUID


def pick_default_team(roster: list, dex_numbers: dict[str, int]) -> list[str]:
    """The six most expensive picks, one per species."""
    chosen: dict[int, str] = {}
    for entry in sorted(roster, key=lambda e: (-e.amount, e.pokemon_id)):
        chosen.setdefault(dex_numbers[entry.pokemon_id], entry.pokemon_id)
    return list(chosen.values())[:TEAM_SIZE]


def check_selection(ids: list[str], dex_numbers: dict[str, int]) -> None:
    if any(i not in dex_numbers for i in ids):
        raise HTTPException(422, "You can only pick Pokémon from your own roster.")
    if len({dex_numbers[i] for i in ids}) != TEAM_SIZE:
        raise HTTPException(422, "Pick six different species.")


def _selected(saved: dict, player_id: UUID, roster: list, dex_numbers: dict) -> list[str]:
    return saved[player_id][0] if player_id in saved else pick_default_team(roster, dex_numbers)


def _check_own(snapshot, me: UUID, ids: list[str], dex_numbers: dict[str, int]) -> None:
    mine = next((p for p in snapshot.participants if UUID(str(p.player_id)) == me), None)
    owned = {e.pokemon_id for e in mine.roster} if mine else set()
    check_selection(ids, {k: v for k, v in dex_numbers.items() if k in owned})


async def _context(db: AsyncSession, room_code: str, token: str):
    service = AuctionService(db)
    snapshot = await service.get_snapshot(room_code, token)  # also authenticates
    async with db.begin():
        room = await service.rooms._lock_room_by_code(service._normalize_code(room_code))
        me = (await service._authenticate(room, hash_secret(token))).id
        auction = await db.scalar(select(AuctionSession).where(AuctionSession.room_id == room.id))
        auction_id, dataset_id = auction.id, auction.dataset_version_id
    if snapshot.status not in ("completed", "incomplete"):
        raise HTTPException(409, "Battle teams open when the auction finishes.")
    ids = {e.pokemon_id for p in snapshot.participants for e in p.roster}
    async with db.begin():
        rows = await db.execute(
            select(PokemonForm.id, PokemonForm.national_dex_number).where(
                PokemonForm.dataset_version_id == dataset_id, PokemonForm.id.in_(ids)
            )
        )
        dex_numbers = dict(rows.all())
        teams = await db.scalars(select(BattleTeam).where(BattleTeam.auction_id == auction_id))
        saved = {t.player_id: (list(t.pokemon_ids), t.sets) for t in teams}
    return snapshot, UUID(str(me)), auction_id, dex_numbers, saved


def _match_out(match: BattleMatch) -> dict:
    return {
        "id": str(match.id),
        # Sets stay private, so only names and Pokémon are returned.
        "sides": [{"name": s["name"], "pokemon_ids": s["pokemon_ids"]} for s in match.sides],
        "winner": match.winner,
        "turns": match.turns,
        "log": match.log,
        "status": match.status,
        "mine": False,
    }


@router.get("")
async def get_battle_room(
    room_code: str,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    snapshot, me, auction_id, dex_numbers, saved = await _context(db, room_code, token)
    async with db.begin():
        matches = await db.scalars(
            select(BattleMatch)
            .where(BattleMatch.auction_id == auction_id)
            # A running battle stays listed however many finish after it.
            .order_by((BattleMatch.status == "live").desc(), BattleMatch.created_at.desc())
            .limit(10)
        )
        matches = list(matches)
        art = await _art(db, {i for m in matches for s in m.sides for i in s["pokemon_ids"]})
        history = [_match_out(m) | {"mine": m.player_id == me, "art": art} for m in matches]
    teams = []
    for p in snapshot.participants:
        player_id = UUID(str(p.player_id))
        teams.append(
            {
                "player_id": str(player_id),
                "display_name": p.display_name,
                "is_you": player_id == me,
                "is_ai": p.kind == "ai",
                "drafted": [
                    {"pokemon_id": e.pokemon_id, "display_name": e.display_name, "amount": e.amount}
                    for e in sorted(p.roster, key=lambda e: -e.amount)
                ],
                "selected": _selected(saved, player_id, p.roster, dex_numbers),
                "saved": player_id in saved,
                # Sets are private: nobody sees an opponent's moves or items.
                "sets": saved[player_id][1] if player_id == me and player_id in saved else None,
            }
        )
    return {"teams": teams, "matches": history}


async def _art(db: AsyncSession, ids: set[str]) -> dict:
    rows = await db.execute(
        select(PokemonForm.id, PokemonForm.official_artwork_url).where(PokemonForm.id.in_(ids))
    )
    return dict(rows.all())


def _call_engine(path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        f"{settings.battle_engine_url}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise HTTPException(422, json.load(exc).get("error", "The team was rejected.")) from exc
    except OSError as exc:
        raise HTTPException(503, "The battle engine is not running.") from exc


async def _engine(path: str, payload: dict) -> dict:
    return await asyncio.to_thread(_call_engine, path, payload)


@router.post("/team/{action}")
async def prepare_team(
    room_code: str,
    action: Literal["options", "autofill"],
    body: TeamIn,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    snapshot, me, _, dex_numbers, _ = await _context(db, room_code, token)
    _check_own(snapshot, me, body.pokemon_ids, dex_numbers)
    return await _engine(f"/{action}", {"pokemon_ids": body.pokemon_ids})


@router.put("/team")
async def save_team(
    room_code: str,
    body: SetsIn,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    snapshot, me, auction_id, dex_numbers, _ = await _context(db, room_code, token)
    ids = [s.pokemon_id for s in body.sets]
    _check_own(snapshot, me, ids, dex_numbers)
    sets = [s.model_dump() for s in body.sets]
    await _engine("/validate", {"sets": sets})
    async with db.begin():
        await db.merge(
            BattleTeam(auction_id=auction_id, player_id=me, pokemon_ids=ids, sets=sets)
        )
    return {"selected": ids, "sets": sets}


@router.post("/test")
async def run_test_battle(
    room_code: str,
    body: TestBattleIn,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    snapshot, me, auction_id, dex_numbers, saved = await _context(db, room_code, token)
    players = {UUID(str(p.player_id)): p for p in snapshot.participants}
    if body.opponent_player_id == me or body.opponent_player_id not in players or me not in players:
        raise HTTPException(422, "Choose another drafter as your opponent.")
    sides = []
    for index, player_id in enumerate((me, body.opponent_player_id)):
        player = players[player_id]
        team = _selected(saved, player_id, player.roster, dex_numbers)
        if len(team) != TEAM_SIZE:
            raise HTTPException(422, f"{player.display_name} has fewer than six species.")
        # The suffix keeps names unique, so the winner is never ambiguous.
        name = f"{player.display_name[:14]} ({index + 1})"
        sets = saved[player_id][1] if player_id in saved else None
        if sets is None:
            # AI players, and anyone who has not saved sets, get the auto-filled ones.
            sets = (await _engine("/autofill", {"pokemon_ids": team}))["sets"]
            if player.kind == "ai":
                async with db.begin():
                    await db.merge(
                        BattleTeam(
                            auction_id=auction_id, player_id=player_id, pokemon_ids=team, sets=sets
                        )
                    )
        sides.append({"name": name, "pokemon_ids": team, "sets": sets})
    seed = secrets.randbelow(60000)
    result = await _engine("/simulate", {"sides": sides, "seed": seed})
    match = BattleMatch(
        auction_id=auction_id,
        format="gen9championsvgc2026regmd",
        seed=seed,
        sides=sides,
        winner=result["winner"],
        turns=result["turns"],
        log=result["log"],
    )
    async with db.begin():
        db.add(match)
    return _match_out(match)


async def _side(db, auction_id, player, index: int, saved: dict, dex_numbers: dict) -> dict:
    player_id = UUID(str(player.player_id))
    team = _selected(saved, player_id, player.roster, dex_numbers)
    if len(team) != TEAM_SIZE:
        raise HTTPException(422, f"{player.display_name} has fewer than six species.")
    sets = saved[player_id][1] if player_id in saved else None
    if sets is None:
        sets = (await _engine("/autofill", {"pokemon_ids": team}))["sets"]
        if player.kind == "ai":
            async with db.begin():
                await db.merge(
                    BattleTeam(
                        auction_id=auction_id, player_id=player_id, pokemon_ids=team, sets=sets
                    )
                )
    # The suffix keeps names unique, so the winner is never ambiguous.
    return {
        "name": f"{player.display_name[:14]} ({index + 1})",
        "pokemon_ids": team,
        "sets": sets,
    }


async def _play(match: BattleMatch, choice: str | None = None) -> dict:
    return await _engine(
        "/play",
        {"sides": match.sides, "seed": match.seed, "inputs": match.inputs, "choice": choice},
    )


def _record(match: BattleMatch, result: dict) -> None:
    view = result["view"]
    match.inputs = result["inputs"]
    match.log = view["log"]
    match.turns = view["turn"]
    if view["winner"]:
        match.winner, match.status = view["winner"], "finished"


async def _live_out(db, match: BattleMatch, view: dict) -> dict:
    ids = {i for side in match.sides for i in side["pokemon_ids"]}
    async with db.begin():
        rows = await db.execute(
            select(PokemonForm.id, PokemonForm.official_artwork_url)
            .join(
                AuctionSession,
                AuctionSession.dataset_version_id == PokemonForm.dataset_version_id,
            )
            .where(AuctionSession.id == match.auction_id, PokemonForm.id.in_(ids))
        )
        art = dict(rows.all())
    return {
        "id": str(match.id),
        "status": match.status,
        "step": len(match.inputs),
        "winner": match.winner,
        "art": [[art.get(i) for i in side["pokemon_ids"]] for side in match.sides],
        "view": view,
    }


async def _own_match(db, auction_id, me: UUID, match_id: UUID) -> BattleMatch:
    """Lock the caller's own live battle. Use inside a transaction."""
    match = await db.get(BattleMatch, match_id, with_for_update=True, populate_existing=True)
    if not match or match.auction_id != auction_id or match.player_id != me:
        raise HTTPException(404, "Battle not found.")
    return match


@router.post("/live")
async def start_live_battle(
    room_code: str,
    body: TestBattleIn,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    snapshot, me, auction_id, dex_numbers, saved = await _context(db, room_code, token)
    players = {UUID(str(p.player_id)): p for p in snapshot.participants}
    opponent = players.get(body.opponent_player_id)
    if me not in players or not opponent or opponent.kind != "ai":
        raise HTTPException(422, "Choose an AI drafter as your opponent.")
    if me not in saved or saved[me][1] is None:
        raise HTTPException(422, "Save your team first.")
    sides = [
        await _side(db, auction_id, players[me], 0, saved, dex_numbers),
        await _side(db, auction_id, opponent, 1, saved, dex_numbers),
    ]
    match = BattleMatch(
        auction_id=auction_id,
        player_id=me,
        status="live",
        format="gen9championsvgc2026regmd",
        seed=secrets.randbelow(60000),
        sides=sides,
        inputs=[],
        turns=0,
        log=[],
    )
    result = await _play(match)
    _record(match, result)
    try:
        async with db.begin():
            db.add(match)
    except IntegrityError as exc:
        raise HTTPException(409, "Finish or forfeit your current battle first.") from exc
    return await _live_out(db, match, result["view"])


@router.get("/live/{match_id}")
async def get_live_battle(
    room_code: str,
    match_id: UUID,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    _, me, auction_id, _, _ = await _context(db, room_code, token)
    async with db.begin():
        match = await _own_match(db, auction_id, me, match_id)
    if match.inputs is None:
        raise HTTPException(404, "Battle not found.")
    result = await _play(match)
    return await _live_out(db, match, result["view"])


@router.post("/live/{match_id}/choose")
async def choose_in_live_battle(
    room_code: str,
    match_id: UUID,
    body: ChoiceIn,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    _, me, auction_id, _, _ = await _context(db, room_code, token)
    async with db.begin():
        match = await _own_match(db, auction_id, me, match_id)
        if match.status != "live" or body.step != len(match.inputs):
            raise HTTPException(409, "The battle has moved on. It has been refreshed.")
        result = await _play(match, body.choice)
        _record(match, result)
    return await _live_out(db, match, result["view"])


@router.post("/live/{match_id}/forfeit")
async def forfeit_live_battle(
    room_code: str,
    match_id: UUID,
    token: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    _, me, auction_id, _, _ = await _context(db, room_code, token)
    async with db.begin():
        match = await _own_match(db, auction_id, me, match_id)
        if match.status == "live":
            match.status, match.winner = "finished", match.sides[1]["name"]
            match.log = [*match.log, f"|forfeit|{match.sides[0]['name']}", f"|win|{match.winner}"]
    return _match_out(match)
