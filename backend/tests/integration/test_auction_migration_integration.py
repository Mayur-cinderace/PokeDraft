import subprocess
import sys
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR
from tests.integration.conftest import get_verified_test_database_url


async def run_alembic(database_url: str, *args: str) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            f"db_url={database_url}",
            *args,
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Alembic {' '.join(args)} failed: {result.stderr}"


async def prepare_auction_schema(
    session: AsyncSession,
) -> dict[str, uuid.UUID | int]:
    database_url = get_verified_test_database_url()
    await session.rollback()
    await run_alembic(database_url, "upgrade", "head")
    await session.execute(text("TRUNCATE public.rooms CASCADE"))
    await session.execute(text("TRUNCATE public.dataset_versions CASCADE"))
    await session.commit()

    dataset_version_id = await session.scalar(
        text(
            """
            INSERT INTO public.dataset_versions
                (version, retrieved_at, source_checksum, manifest, is_active)
            VALUES
                ('auction-test-data', DATE '2026-12-23', 'test-checksum', '{}'::jsonb, true)
            RETURNING id
            """
        )
    )
    assert dataset_version_id is not None

    pokemon_ids = ("pikachu", "raichu", "charizard")
    for dex_number, pokemon_id in enumerate(pokemon_ids, start=25):
        await session.execute(
            text(
                """
                INSERT INTO public.pokemon_forms
                    (dataset_version_id, id, pokeapi_pokemon_id, pokeapi_form_id,
                     species_id, national_dex_number, generation, species_name,
                     display_name, form_name, category, is_battle_only, is_legendary,
                     is_mythical, abilities_status, hp, attack, defense, sp_attack,
                     sp_defense, speed)
                VALUES
                    (:dataset_version_id, :pokemon_id, :dex_number, 0,
                     :pokemon_id, :dex_number, 1, :pokemon_id, :pokemon_id, NULL,
                     'standard', false, false, false, 'available', 50, 50, 50, 50,
                     50, 50)
                """
            ),
            {
                "dataset_version_id": dataset_version_id,
                "pokemon_id": pokemon_id,
                "dex_number": dex_number,
            },
        )

    valuation_version_id = await session.scalar(
        text(
            """
            INSERT INTO public.valuation_versions
                (dataset_version_id, ruleset, formula_version, config, is_active)
            VALUES
                (:dataset_version_id, 'champions-md', 'test-v1', '{}'::jsonb, true)
            RETURNING id
            """
        ),
        {"dataset_version_id": dataset_version_id},
    )
    assert valuation_version_id is not None
    for pokemon_id in pokemon_ids:
        await session.execute(
            text(
                """
                INSERT INTO public.pokemon_valuations
                    (valuation_version_id, dataset_version_id, pokemon_id, status,
                     base_bid, raw_metrics, normalized_metrics, effective_weights,
                     data_coverage, source_provenance)
                VALUES
                    (:valuation_version_id, :dataset_version_id, :pokemon_id, 'valued',
                     10, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb)
                """
            ),
            {
                "valuation_version_id": valuation_version_id,
                "dataset_version_id": dataset_version_id,
                "pokemon_id": pokemon_id,
            },
        )

    room_id = uuid.uuid4()
    player_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.rooms (id, code, status, room_revision)
            VALUES (:room_id, 'ABC234', 'lobby', 0)
            """
        ),
        {"room_id": room_id},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.room_players
                (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                 reconnect_token_hash)
            VALUES
                (:player_id, :room_id, 'human', 'Host', 1, 1, 'connected', false,
                 decode('01', 'hex'))
            """
        ),
        {"player_id": player_id, "room_id": room_id},
    )
    await session.execute(
        text(
            """
            UPDATE public.room_players
            SET is_host = true, roster_locked_at = clock_timestamp()
            WHERE room_id = :room_id AND id = :player_id
            """
        ),
        {"room_id": room_id, "player_id": player_id},
    )
    await session.execute(
        text(
            """
            UPDATE public.rooms
            SET host_player_id = :player_id, status = 'initialized',
                initialized_at = clock_timestamp()
            WHERE id = :room_id
            """
        ),
        {"room_id": room_id, "player_id": player_id},
    )

    auction_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.auction_sessions
                (id, room_id, valuation_version_id, dataset_version_id,
                 creator_player_id, status, auction_revision, last_action_sequence)
            VALUES
                (:auction_id, :room_id, :valuation_version_id, :dataset_version_id,
                 :player_id, 'ready', 1, 0)
            """
        ),
        {
            "auction_id": auction_id,
            "room_id": room_id,
            "valuation_version_id": valuation_version_id,
            "dataset_version_id": dataset_version_id,
            "player_id": player_id,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_participants
                (auction_id, room_id, player_id, kind_snapshot, display_name_snapshot)
            VALUES
                (:auction_id, :room_id, :player_id, 'human', 'Host')
            """
        ),
        {"auction_id": auction_id, "room_id": room_id, "player_id": player_id},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_credit_ledger
                (id, auction_id, player_id, entry_type, amount)
            VALUES
                (:id, :auction_id, :player_id, 'grant', 1000)
            """
        ),
        {"id": uuid.uuid4(), "auction_id": auction_id, "player_id": player_id},
    )
    for queue_order, pokemon_id in enumerate(pokemon_ids, start=1):
        await session.execute(
            text(
                """
                INSERT INTO public.auction_pool_items
                    (auction_id, valuation_version_id, pokemon_id, source_status,
                     source_base_bid, opening_bid, initial_queue_order)
                VALUES
                    (:auction_id, :valuation_version_id, :pokemon_id, 'valued',
                     10, 10, :queue_order)
                """
            ),
            {
                "auction_id": auction_id,
                "valuation_version_id": valuation_version_id,
                "pokemon_id": pokemon_id,
                "queue_order": queue_order,
            },
        )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_actions
                (event_id, auction_id, action_sequence, auction_revision, action_type,
                 actor_player_id)
            VALUES
                (:event_id, :auction_id, 1, 1, 'created', :player_id)
            """
        ),
        {
            "event_id": uuid.uuid4(),
            "auction_id": auction_id,
            "player_id": player_id,
        },
    )
    await session.execute(
        text(
            """
            UPDATE public.auction_sessions
            SET status = 'running', auction_revision = 2, started_at = clock_timestamp()
            WHERE id = :auction_id
            """
        ),
        {"auction_id": auction_id},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_actions
                (event_id, auction_id, action_sequence, auction_revision, action_type,
                 actor_player_id)
            VALUES
                (:event_id, :auction_id, 2, 2, 'started', :player_id)
            """
        ),
        {
            "event_id": uuid.uuid4(),
            "auction_id": auction_id,
            "player_id": player_id,
        },
    )
    await session.commit()
    return {
        "auction_id": auction_id,
        "dataset_version_id": dataset_version_id,
        "player_id": player_id,
        "pokemon_id": pokemon_ids[0],
        "room_id": room_id,
        "valuation_version_id": valuation_version_id,
    }


async def insert_open_lot(
    session: AsyncSession,
    context: dict[str, uuid.UUID | int],
    pokemon_id: str | None = None,
) -> uuid.UUID:
    auction_id = context["auction_id"]
    player_id = context["player_id"]
    assert isinstance(auction_id, uuid.UUID)
    assert isinstance(player_id, uuid.UUID)
    selected_pokemon = pokemon_id or str(context["pokemon_id"])
    revision, last_sequence = (
        await session.execute(
            text(
                """
                UPDATE public.auction_sessions
                SET auction_revision = auction_revision + 1
                WHERE id = :auction_id
                RETURNING auction_revision, last_action_sequence
                """
            ),
            {"auction_id": auction_id},
        )
    ).one()
    lot_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.auction_lots
                (id, auction_id, pokemon_id, attempt_no, state, opening_bid, deadline_at)
            VALUES
                (:lot_id, :auction_id, :pokemon_id, 1, 'open', 10,
                 clock_timestamp() + interval '60 seconds')
            """
        ),
        {"lot_id": lot_id, "auction_id": auction_id, "pokemon_id": selected_pokemon},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_actions
                (event_id, auction_id, action_sequence, auction_revision, action_type,
                 actor_player_id, lot_id)
            VALUES
                (:event_id, :auction_id, :action_sequence, :revision,
                 'lot_opened', :player_id, :lot_id)
            """
        ),
        {
            "event_id": uuid.uuid4(),
            "auction_id": auction_id,
            "action_sequence": last_sequence + 1,
            "revision": revision,
            "player_id": player_id,
            "lot_id": lot_id,
        },
    )
    await session.commit()
    return lot_id


async def insert_awarded_lot(
    session: AsyncSession,
    context: dict[str, uuid.UUID | int],
) -> tuple[uuid.UUID, int]:
    auction_id = context["auction_id"]
    player_id = context["player_id"]
    pokemon_id = str(context["pokemon_id"])
    assert isinstance(auction_id, uuid.UUID)
    assert isinstance(player_id, uuid.UUID)
    lot_id = await insert_open_lot(session, context, pokemon_id)

    revision, last_sequence = (
        await session.execute(
            text(
                """
                UPDATE public.auction_sessions
                SET auction_revision = auction_revision + 1
                WHERE id = :auction_id
                RETURNING auction_revision, last_action_sequence
                """
            ),
            {"auction_id": auction_id},
        )
    ).one()
    bid_action_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO public.auction_actions
                (event_id, auction_id, action_sequence, auction_revision, action_type,
                 actor_player_id, lot_id, amount)
            VALUES
                (:event_id, :auction_id, :action_sequence, :revision, 'bid_accepted',
                 :player_id, :lot_id, 10)
            """
        ),
        {
            "event_id": bid_action_id,
            "auction_id": auction_id,
            "action_sequence": last_sequence + 1,
            "revision": revision,
            "player_id": player_id,
            "lot_id": lot_id,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_bids
                (id, auction_id, lot_id, player_id, amount, bid_sequence, action_id)
            VALUES
                (:id, :auction_id, :lot_id, :player_id, 10, 1, :action_id)
            """
        ),
        {
            "id": uuid.uuid4(),
            "auction_id": auction_id,
            "lot_id": lot_id,
            "player_id": player_id,
            "action_id": bid_action_id,
        },
    )
    await session.execute(
        text(
            """
            UPDATE public.auction_lots
            SET current_high_bid = 10, leader_player_id = :player_id,
                deadline_at = clock_timestamp() + interval '60 seconds'
            WHERE id = :lot_id
            """
        ),
        {"player_id": player_id, "lot_id": lot_id},
    )

    revision, last_sequence = (
        await session.execute(
            text(
                """
                UPDATE public.auction_sessions
                SET auction_revision = auction_revision + 1
                WHERE id = :auction_id
                RETURNING auction_revision, last_action_sequence
                """
            ),
            {"auction_id": auction_id},
        )
    ).one()
    await session.execute(
        text(
            """
            INSERT INTO public.auction_actions
                (event_id, auction_id, action_sequence, auction_revision, action_type,
                 actor_player_id, lot_id, amount)
            VALUES
                (:event_id, :auction_id, :action_sequence, :revision, 'lot_awarded',
                 :player_id, :lot_id, 10)
            """
        ),
        {
            "event_id": uuid.uuid4(),
            "auction_id": auction_id,
            "action_sequence": last_sequence + 1,
            "revision": revision,
            "player_id": player_id,
            "lot_id": lot_id,
        },
    )
    await session.execute(
        text(
            """
            UPDATE public.auction_lots
            SET state = 'awarded', winner_player_id = :player_id,
                deadline_at = NULL, closed_at = clock_timestamp()
            WHERE id = :lot_id
            """
        ),
        {"player_id": player_id, "lot_id": lot_id},
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_roster
                (auction_id, pokemon_id, room_id, player_id, lot_id, amount)
            VALUES
                (:auction_id, :pokemon_id, :room_id, :player_id, :lot_id, 10)
            """
        ),
        {
            "auction_id": auction_id,
            "pokemon_id": pokemon_id,
            "room_id": context["room_id"],
            "player_id": player_id,
            "lot_id": lot_id,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO public.auction_credit_ledger
                (id, auction_id, player_id, lot_id, entry_type, amount)
            VALUES
                (:id, :auction_id, :player_id, :lot_id, 'purchase', -10)
            """
        ),
        {
            "id": uuid.uuid4(),
            "auction_id": auction_id,
            "player_id": player_id,
            "lot_id": lot_id,
        },
    )
    await session.commit()
    return lot_id, 10


async def test_feature5_migration_downgrade_and_reupgrade_preserve_features_1_to_4(
    test_db_session: AsyncSession,
) -> None:
    context = await prepare_auction_schema(test_db_session)
    database_url = get_verified_test_database_url()
    room_id = context["room_id"]
    assert isinstance(room_id, uuid.UUID)

    await run_alembic(database_url, "downgrade", "0004_feature_4_room_management")
    tables_after_downgrade = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename LIKE 'auction_%'"
        )
    )
    assert list(tables_after_downgrade.scalars()) == []
    room_count = await test_db_session.scalar(
        text("SELECT count(*) FROM public.rooms WHERE id = :room_id"),
        {"room_id": room_id},
    )
    valuation_count = await test_db_session.scalar(
        text("SELECT count(*) FROM public.valuation_versions WHERE id = :valuation_version_id"),
        {"valuation_version_id": context["valuation_version_id"]},
    )
    assert room_count == 1
    assert valuation_count == 1

    await run_alembic(database_url, "upgrade", "0005_feature_5_auction_core")
    auction_count = await test_db_session.scalar(
        text("SELECT count(*) FROM public.auction_sessions")
    )
    room_count = await test_db_session.scalar(
        text("SELECT count(*) FROM public.rooms WHERE id = :room_id"),
        {"room_id": room_id},
    )
    assert auction_count == 0
    assert room_count == 1


async def test_auction_migration_tables_indexes_and_core_constraints(
    test_db_session: AsyncSession,
) -> None:
    await prepare_auction_schema(test_db_session)

    tables = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
            "AND tablename LIKE 'auction_%'"
        )
    )
    assert {
        "auction_sessions",
        "auction_participants",
        "auction_pool_items",
        "auction_lots",
        "auction_actions",
        "auction_bids",
        "auction_roster",
        "auction_credit_ledger",
        "auction_requests",
    }.issubset(set(tables.scalars()))

    indexes = await test_db_session.execute(
        text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
    )
    assert {
        "uq_auction_sessions_room",
        "ix_auction_sessions_active_status",
        "uq_auction_lots_one_open_per_auction",
        "ix_auction_lots_open_deadline",
        "uq_auction_bids_lot_sequence",
        "uq_auction_requests_idempotency_scope",
        "ix_auction_credit_ledger_participant_history",
    }.issubset(set(indexes.scalars()))

    constraints = await test_db_session.execute(
        text("SELECT conname FROM pg_constraint WHERE connamespace = 'public'::regnamespace")
    )
    assert {
        "ck_auction_participants_roster_count",
        "ck_auction_pool_items_order_attempts",
        "ck_auction_lots_attempt",
        "fk_auction_sessions_valuation_snapshot",
        "fk_auction_pool_items_valuation",
    }.issubset(set(constraints.scalars()))


async def test_auction_migration_rejects_duplicate_ownership_open_lots_and_invalid_values(
    test_db_session: AsyncSession,
) -> None:
    context = await prepare_auction_schema(test_db_session)
    auction_id = context["auction_id"]
    player_id = context["player_id"]
    assert isinstance(auction_id, uuid.UUID)
    assert isinstance(player_id, uuid.UUID)

    first_lot_id = await insert_open_lot(test_db_session, context)
    await test_db_session.rollback()

    second_lot_id = uuid.uuid4()
    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.auction_lots
                    (id, auction_id, pokemon_id, attempt_no, state, opening_bid, deadline_at)
                VALUES
                    (:lot_id, :auction_id, 'raichu', 1, 'open', 10,
                     clock_timestamp() + interval '60 seconds')
                """
            ),
            {"lot_id": second_lot_id, "auction_id": auction_id},
        )
    await test_db_session.rollback()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.auction_lots
                    (id, auction_id, pokemon_id, attempt_no, state, opening_bid, deadline_at)
                VALUES
                    (:lot_id, :auction_id, 'raichu', 4, 'open', 10,
                     clock_timestamp() + interval '60 seconds')
                """
            ),
            {"lot_id": uuid.uuid4(), "auction_id": auction_id},
        )
    await test_db_session.rollback()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                UPDATE public.auction_participants
                SET roster_count = 11
                WHERE auction_id = :auction_id AND player_id = :player_id
                """
            ),
            {"auction_id": auction_id, "player_id": player_id},
        )
    await test_db_session.rollback()
    assert first_lot_id != second_lot_id


async def test_auction_migration_rejects_invalid_foreign_keys_and_retention_deletes(
    test_db_session: AsyncSession,
) -> None:
    context = await prepare_auction_schema(test_db_session)
    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.auction_requests
                    (id, room_id, player_id, operation, idempotency_key, request_hash,
                     auction_id)
                VALUES
                    (:id, :room_id, :player_id, 'bid', :key, decode(repeat('01', 32), 'hex'),
                     :invalid_auction_id)
                """
            ),
            {
                "id": uuid.uuid4(),
                "room_id": context["room_id"],
                "player_id": context["player_id"],
                "key": uuid.uuid4(),
                "invalid_auction_id": uuid.uuid4(),
            },
        )
    await test_db_session.rollback()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text("DELETE FROM public.valuation_versions WHERE id = :valuation_version_id"),
            {"valuation_version_id": context["valuation_version_id"]},
        )
    await test_db_session.rollback()


async def test_auction_migration_prevents_duplicate_roster_and_purchase_settlement(
    test_db_session: AsyncSession,
) -> None:
    context = await prepare_auction_schema(test_db_session)
    lot_id, amount = await insert_awarded_lot(test_db_session, context)

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.auction_roster
                    (auction_id, pokemon_id, room_id, player_id, lot_id, amount)
                VALUES
                    (:auction_id, :pokemon_id, :room_id, :player_id, :lot_id, :amount)
                """
            ),
            {
                "auction_id": context["auction_id"],
                "pokemon_id": context["pokemon_id"],
                "room_id": context["room_id"],
                "player_id": context["player_id"],
                "lot_id": lot_id,
                "amount": amount,
            },
        )
    await test_db_session.rollback()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.auction_credit_ledger
                    (id, auction_id, player_id, lot_id, entry_type, amount)
                VALUES
                    (:id, :auction_id, :player_id, :lot_id, 'purchase', :amount)
                """
            ),
            {
                "id": uuid.uuid4(),
                "auction_id": context["auction_id"],
                "player_id": context["player_id"],
                "lot_id": lot_id,
                "amount": -amount,
            },
        )
    await test_db_session.rollback()
