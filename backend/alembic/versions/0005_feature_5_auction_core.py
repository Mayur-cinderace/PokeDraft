"""Feature 5: persistent auction core.

Revision ID: 0005_feature_5_auction_core
Revises: 0004_feature_4_room_management
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_feature_5_auction_core"
down_revision: str | Sequence[str] | None = "0004_feature_4_room_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auction_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("valuation_version_id", sa.Integer(), nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("creator_player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ready", nullable=False),
        sa.Column("auction_revision", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("last_action_sequence", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_reason", sa.String(length=32), nullable=True),
        sa.CheckConstraint(
            "status IN ('ready', 'running', 'awaiting_players', 'awaiting_ai', "
            "'completed', 'incomplete')",
            name="ck_auction_sessions_status",
        ),
        sa.CheckConstraint(
            "auction_revision >= 0 AND last_action_sequence >= 0",
            name="ck_auction_sessions_revision_sequence",
        ),
        sa.CheckConstraint(
            "("
            "(status = 'ready' AND started_at IS NULL AND completed_at IS NULL "
            "AND completion_reason IS NULL)"
            " OR (status IN ('running', 'awaiting_players', 'awaiting_ai') "
            "AND started_at IS NOT NULL AND completed_at IS NULL "
            "AND completion_reason IS NULL)"
            " OR (status = 'completed' AND started_at IS NOT NULL "
            "AND completed_at IS NOT NULL AND completion_reason = 'rosters_complete')"
            " OR (status = 'incomplete' AND completed_at IS NOT NULL "
            "AND completion_reason IN ('pool_exhausted', 'no_eligible_humans', 'room_closed'))"
            ")",
            name="ck_auction_sessions_timestamp_state",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            name="fk_auction_sessions_room",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["valuation_version_id", "dataset_version_id"],
            ["valuation_versions.id", "valuation_versions.dataset_version_id"],
            name="fk_auction_sessions_valuation_snapshot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["room_id", "creator_player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_sessions_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_id", name="uq_auction_sessions_room"),
        sa.UniqueConstraint("id", "room_id", name="uq_auction_sessions_id_room"),
        sa.UniqueConstraint(
            "id",
            "valuation_version_id",
            name="uq_auction_sessions_id_valuation_version",
        ),
    )
    op.create_index(
        "ix_auction_sessions_active_status",
        "auction_sessions",
        ["status"],
        postgresql_where=sa.text(
            "status IN ('ready', 'running', 'awaiting_players', 'awaiting_ai')"
        ),
    )

    op.create_table(
        "auction_participants",
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind_snapshot", sa.String(length=8), nullable=False),
        sa.Column("display_name_snapshot", sa.String(length=20), nullable=False),
        sa.Column("starting_credits", sa.Integer(), server_default="1000", nullable=False),
        sa.Column("spent_credits", sa.Integer(), server_default="0", nullable=False),
        sa.Column("roster_count", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column(
            "participation_status",
            sa.String(length=16),
            server_default="eligible",
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind_snapshot IN ('human', 'ai')",
            name="ck_auction_participants_kind",
        ),
        sa.CheckConstraint(
            "starting_credits = 1000 AND spent_credits >= 0 AND spent_credits <= starting_credits",
            name="ck_auction_participants_budget",
        ),
        sa.CheckConstraint(
            "roster_count >= 0 AND roster_count <= 10",
            name="ck_auction_participants_roster_count",
        ),
        sa.CheckConstraint(
            "participation_status IN ('eligible', 'departed', 'complete')",
            name="ck_auction_participants_status",
        ),
        sa.CheckConstraint(
            "(participation_status = 'complete') = (roster_count = 10)",
            name="ck_auction_participants_complete_status",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "room_id"],
            ["auction_sessions.id", "auction_sessions.room_id"],
            name="fk_auction_participants_session_room",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_participants_room_player",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("auction_id", "player_id"),
        sa.UniqueConstraint(
            "auction_id",
            "room_id",
            "player_id",
            name="uq_auction_participants_session_room_player",
        ),
    )
    op.create_index(
        "ix_auction_participants_room_player",
        "auction_participants",
        ["room_id", "player_id"],
    )
    op.create_index(
        "ix_auction_participants_status",
        "auction_participants",
        ["auction_id", "participation_status"],
    )

    op.create_table(
        "auction_pool_items",
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("valuation_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("source_status", sa.String(length=32), nullable=False),
        sa.Column("source_base_bid", sa.Integer(), nullable=True),
        sa.Column("opening_bid", sa.Integer(), nullable=False),
        sa.Column("initial_queue_order", sa.Integer(), nullable=False),
        sa.Column("retry_round", sa.SmallInteger(), nullable=True),
        sa.Column("retry_order", sa.Integer(), nullable=True),
        sa.Column("attempt_count", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("pool_state", sa.String(length=16), server_default="available", nullable=False),
        sa.CheckConstraint(
            "source_status IN ('valued', 'insufficient_data')",
            name="ck_auction_pool_items_source_status",
        ),
        sa.CheckConstraint(
            "(source_status = 'valued' AND source_base_bid IS NOT NULL "
            "AND source_base_bid = opening_bid)"
            " OR (source_status = 'insufficient_data' AND source_base_bid IS NULL "
            "AND opening_bid = 10)",
            name="ck_auction_pool_items_opening_bid_source",
        ),
        sa.CheckConstraint(
            "opening_bid >= 10 AND opening_bid <= 150 AND opening_bid % 5 = 0",
            name="ck_auction_pool_items_opening_bid",
        ),
        sa.CheckConstraint(
            "initial_queue_order >= 1 AND attempt_count >= 0 AND attempt_count <= 3",
            name="ck_auction_pool_items_order_attempts",
        ),
        sa.CheckConstraint(
            "pool_state IN ('available', 'in_progress', 'sold', 'exhausted')",
            name="ck_auction_pool_items_state",
        ),
        sa.CheckConstraint(
            "(retry_round IS NULL AND retry_order IS NULL)"
            " OR (retry_round IN (1, 2) AND retry_order >= 1)",
            name="ck_auction_pool_items_retry_position",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "valuation_version_id"],
            ["auction_sessions.id", "auction_sessions.valuation_version_id"],
            name="fk_auction_pool_items_session_valuation",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["valuation_version_id", "pokemon_id"],
            ["pokemon_valuations.valuation_version_id", "pokemon_valuations.pokemon_id"],
            name="fk_auction_pool_items_valuation",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("auction_id", "pokemon_id"),
        sa.UniqueConstraint(
            "auction_id",
            "initial_queue_order",
            name="uq_auction_pool_items_initial_order",
        ),
    )
    op.create_index(
        "uq_auction_pool_items_retry_position",
        "auction_pool_items",
        ["auction_id", "retry_round", "retry_order"],
        unique=True,
        postgresql_where=sa.text("retry_round IS NOT NULL"),
    )
    op.create_index(
        "ix_auction_pool_items_state_queue",
        "auction_pool_items",
        ["auction_id", "pool_state", "initial_queue_order"],
    )

    op.create_table(
        "auction_lots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("attempt_no", sa.SmallInteger(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("opening_bid", sa.Integer(), nullable=False),
        sa.Column("current_high_bid", sa.Integer(), nullable=True),
        sa.Column("leader_player_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("winner_player_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_remaining_ms", sa.BigInteger(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "attempt_no >= 1 AND attempt_no <= 3",
            name="ck_auction_lots_attempt",
        ),
        sa.CheckConstraint(
            "opening_bid >= 10 AND opening_bid <= 150 AND opening_bid % 5 = 0",
            name="ck_auction_lots_opening_bid",
        ),
        sa.CheckConstraint(
            "current_high_bid IS NULL OR (current_high_bid >= opening_bid "
            "AND current_high_bid <= 1000 AND current_high_bid % 5 = 0)",
            name="ck_auction_lots_current_bid",
        ),
        sa.CheckConstraint(
            "(current_high_bid IS NULL) = (leader_player_id IS NULL)",
            name="ck_auction_lots_leader_bid_pair",
        ),
        sa.CheckConstraint(
            "state IN ('open', 'awarded', 'unsold', 'voided')",
            name="ck_auction_lots_state",
        ),
        sa.CheckConstraint(
            "("
            "(state = 'open' AND closed_at IS NULL "
            "AND ((deadline_at IS NOT NULL AND paused_remaining_ms IS NULL) "
            "OR (deadline_at IS NULL AND paused_remaining_ms >= 0)))"
            " OR (state <> 'open' AND closed_at IS NOT NULL "
            "AND deadline_at IS NULL AND paused_remaining_ms IS NULL)"
            ")",
            name="ck_auction_lots_timestamp_state",
        ),
        sa.CheckConstraint(
            "(state = 'awarded' AND winner_player_id IS NOT NULL)"
            " OR (state <> 'awarded' AND winner_player_id IS NULL)",
            name="ck_auction_lots_winner_state",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "pokemon_id"],
            ["auction_pool_items.auction_id", "auction_pool_items.pokemon_id"],
            name="fk_auction_lots_pool_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "leader_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_lots_leader",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "winner_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_lots_winner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("auction_id", "id", name="uq_auction_lots_session_id"),
        sa.UniqueConstraint(
            "auction_id",
            "pokemon_id",
            "attempt_no",
            name="uq_auction_lots_pokemon_attempt",
        ),
        sa.UniqueConstraint(
            "auction_id",
            "id",
            "pokemon_id",
            name="uq_auction_lots_session_id_pokemon",
        ),
    )
    op.create_index(
        "uq_auction_lots_one_open_per_auction",
        "auction_lots",
        ["auction_id"],
        unique=True,
        postgresql_where=sa.text("state = 'open'"),
    )
    op.create_index(
        "ix_auction_lots_open_deadline",
        "auction_lots",
        ["deadline_at"],
        postgresql_where=sa.text("state = 'open' AND deadline_at IS NOT NULL"),
    )

    op.create_table(
        "auction_actions",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action_sequence", sa.BigInteger(), nullable=False),
        sa.Column("auction_revision", sa.BigInteger(), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("actor_player_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("lot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action_sequence >= 1 AND auction_revision >= 1",
            name="ck_auction_actions_sequence_revision",
        ),
        sa.CheckConstraint(
            "action_type IN ('created', 'started', 'lot_opened', 'bid_accepted', "
            "'pass_recorded', 'lot_awarded', 'lot_unsold', 'lot_voided', "
            "'participant_changed', 'status_changed')",
            name="ck_auction_actions_type",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id"],
            ["auction_sessions.id"],
            name="fk_auction_actions_session",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "actor_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_actions_actor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_actions_lot",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "auction_id",
            "event_id",
            name="uq_auction_actions_session_event",
        ),
        sa.UniqueConstraint(
            "auction_id",
            "action_sequence",
            name="uq_auction_actions_sequence",
        ),
    )

    op.create_table(
        "auction_bids",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("bid_sequence", sa.Integer(), nullable=False),
        sa.Column("action_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount % 5 = 0",
            name="ck_auction_bids_amount",
        ),
        sa.CheckConstraint(
            "bid_sequence >= 1",
            name="ck_auction_bids_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_bids_lot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_bids_participant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "action_id"],
            ["auction_actions.auction_id", "auction_actions.event_id"],
            name="fk_auction_bids_action",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "lot_id",
            "bid_sequence",
            name="uq_auction_bids_lot_sequence",
        ),
        sa.UniqueConstraint(
            "auction_id",
            "action_id",
            name="uq_auction_bids_action",
        ),
    )

    op.create_table(
        "auction_roster",
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column(
            "awarded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount <= 1000 AND amount % 5 = 0",
            name="ck_auction_roster_amount",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "room_id", "player_id"],
            [
                "auction_participants.auction_id",
                "auction_participants.room_id",
                "auction_participants.player_id",
            ],
            name="fk_auction_roster_participant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "pokemon_id"],
            ["auction_pool_items.auction_id", "auction_pool_items.pokemon_id"],
            name="fk_auction_roster_pool_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "lot_id", "pokemon_id"],
            ["auction_lots.auction_id", "auction_lots.id", "auction_lots.pokemon_id"],
            name="fk_auction_roster_lot",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("auction_id", "pokemon_id"),
        sa.UniqueConstraint("auction_id", "lot_id", name="uq_auction_roster_lot"),
    )
    op.create_index(
        "ix_auction_roster_participant",
        "auction_roster",
        ["auction_id", "player_id"],
    )

    op.create_table(
        "auction_credit_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entry_type", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(entry_type = 'grant' AND amount = 1000 AND lot_id IS NULL)"
            " OR (entry_type = 'purchase' AND amount < 0 AND amount % 5 = 0 "
            "AND lot_id IS NOT NULL)",
            name="ck_auction_credit_ledger_entry",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_credit_ledger_participant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_credit_ledger_lot",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_auction_credit_ledger_grant",
        "auction_credit_ledger",
        ["auction_id", "player_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'grant'"),
    )
    op.create_index(
        "uq_auction_credit_ledger_purchase_lot",
        "auction_credit_ledger",
        ["auction_id", "lot_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'purchase'"),
    )
    op.create_index(
        "ix_auction_credit_ledger_participant_history",
        "auction_credit_ledger",
        ["auction_id", "player_id", "created_at"],
    )

    op.create_table(
        "auction_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_hash", postgresql.BYTEA(), nullable=False),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("response_status", sa.SmallInteger(), nullable=True),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(operation) BETWEEN 1 AND 32",
            name="ck_auction_requests_operation",
        ),
        sa.CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_auction_requests_hash",
        ),
        sa.CheckConstraint(
            "("
            "response_status IS NULL AND response_body IS NULL AND completed_at IS NULL"
            " OR (response_status IS NOT NULL AND response_status BETWEEN 100 AND 599 "
            "AND response_body IS NOT NULL AND completed_at IS NOT NULL)"
            ")",
            name="ck_auction_requests_response_state",
        ),
        sa.ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_requests_room_player",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["auction_id", "room_id"],
            ["auction_sessions.id", "auction_sessions.room_id"],
            name="fk_auction_requests_session_room",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "room_id",
            "player_id",
            "operation",
            "idempotency_key",
            name="uq_auction_requests_idempotency_scope",
        ),
    )
    op.create_index(
        "ix_auction_requests_auction",
        "auction_requests",
        ["auction_id"],
    )

    _create_auction_functions_and_triggers()


def _create_auction_functions_and_triggers() -> None:
    op.execute(
        """
        CREATE FUNCTION public.auction_session_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_room_status text;
            v_host_id uuid;
            v_creator_kind text;
            v_creator_presence text;
            v_creator_host boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT r.status, r.host_player_id, p.kind, p.presence, p.is_host
                  INTO v_room_status, v_host_id, v_creator_kind, v_creator_presence,
                       v_creator_host
                FROM public.rooms r
                JOIN public.room_players p
                  ON p.room_id = r.id AND p.id = NEW.creator_player_id
                WHERE r.id = NEW.room_id;

                IF NOT FOUND OR v_room_status <> 'initialized'
                    OR v_host_id IS DISTINCT FROM NEW.creator_player_id
                    OR v_creator_kind <> 'human'
                    OR v_creator_presence <> 'connected'
                    OR v_creator_host IS DISTINCT FROM true
                THEN
                    RAISE EXCEPTION 'auction creation requires the connected room host';
                END IF;
                IF NEW.status NOT IN ('ready', 'incomplete') THEN
                    RAISE EXCEPTION 'new auction must be ready or incomplete';
                END IF;
                RETURN NEW;
            END IF;

            IF NEW.room_id IS DISTINCT FROM OLD.room_id
                OR NEW.valuation_version_id IS DISTINCT FROM OLD.valuation_version_id
                OR NEW.dataset_version_id IS DISTINCT FROM OLD.dataset_version_id
                OR NEW.creator_player_id IS DISTINCT FROM OLD.creator_player_id
                OR NEW.created_at IS DISTINCT FROM OLD.created_at
            THEN
                RAISE EXCEPTION 'auction identity and valuation snapshot are immutable';
            END IF;
            IF NEW.auction_revision < OLD.auction_revision
                OR NEW.last_action_sequence < OLD.last_action_sequence
            THEN
                RAISE EXCEPTION 'auction revisions and action sequence cannot decrease';
            END IF;
            IF NEW.status IS DISTINCT FROM OLD.status THEN
                IF NOT (
                    (OLD.status = 'ready' AND NEW.status IN ('running', 'incomplete'))
                    OR (OLD.status = 'running' AND NEW.status IN
                        ('awaiting_players', 'awaiting_ai', 'completed', 'incomplete'))
                    OR (OLD.status = 'awaiting_players' AND NEW.status IN
                        ('running', 'incomplete'))
                    OR (OLD.status = 'awaiting_ai' AND NEW.status = 'incomplete')
                ) THEN
                    RAISE EXCEPTION 'invalid auction state transition: % -> %',
                        OLD.status, NEW.status;
                END IF;
            END IF;
            IF OLD.completed_at IS NOT NULL
                AND NEW.completed_at IS DISTINCT FROM OLD.completed_at
            THEN
                RAISE EXCEPTION 'auction completion timestamp is immutable';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_sessions_guard
        BEFORE INSERT OR UPDATE ON public.auction_sessions
        FOR EACH ROW EXECUTE FUNCTION public.auction_session_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_participant_snapshot_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_kind text;
            v_name text;
            v_presence text;
            v_locked_at timestamptz;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT kind, display_name, presence, roster_locked_at
                  INTO v_kind, v_name, v_presence, v_locked_at
                FROM public.room_players
                WHERE room_id = NEW.room_id AND id = NEW.player_id;
                IF NOT FOUND OR v_locked_at IS NULL
                    OR NEW.kind_snapshot IS DISTINCT FROM v_kind
                    OR NEW.display_name_snapshot IS DISTINCT FROM v_name
                THEN
                    RAISE EXCEPTION 'auction participant must match the locked room roster';
                END IF;
                IF NEW.participation_status IS DISTINCT FROM (
                    CASE WHEN NEW.roster_count = 10 THEN 'complete'
                         WHEN v_presence = 'left' THEN 'departed'
                         ELSE 'eligible' END
                )
                THEN
                    RAISE EXCEPTION 'auction participant status does not match room state';
                END IF;
                RETURN NEW;
            END IF;

            IF NEW.auction_id IS DISTINCT FROM OLD.auction_id
                OR NEW.room_id IS DISTINCT FROM OLD.room_id
                OR NEW.player_id IS DISTINCT FROM OLD.player_id
                OR NEW.kind_snapshot IS DISTINCT FROM OLD.kind_snapshot
                OR NEW.display_name_snapshot IS DISTINCT FROM OLD.display_name_snapshot
                OR NEW.starting_credits IS DISTINCT FROM OLD.starting_credits
            THEN
                RAISE EXCEPTION 'auction participant snapshot fields are immutable';
            END IF;

            SELECT presence INTO v_presence
            FROM public.room_players
            WHERE room_id = NEW.room_id AND id = NEW.player_id;
            IF NEW.participation_status IS DISTINCT FROM (
                CASE WHEN NEW.roster_count = 10 THEN 'complete'
                     WHEN v_presence = 'left' THEN 'departed'
                     ELSE 'eligible' END
            )
            THEN
                RAISE EXCEPTION 'auction participant status does not match roster and room state';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_participants_snapshot_guard
        BEFORE INSERT OR UPDATE ON public.auction_participants
        FOR EACH ROW EXECUTE FUNCTION public.auction_participant_snapshot_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_session_snapshot_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_expected bigint;
            v_actual bigint;
            v_bad_count bigint;
            v_missing_count bigint;
        BEGIN
            SELECT count(*) INTO v_expected
            FROM public.room_players
            WHERE room_id = NEW.room_id AND roster_locked_at IS NOT NULL;
            SELECT count(*) INTO v_actual
            FROM public.auction_participants
            WHERE auction_id = NEW.id;
            SELECT count(*) INTO v_bad_count
            FROM public.auction_participants ap
            JOIN public.room_players rp
              ON rp.room_id = ap.room_id AND rp.id = ap.player_id
            WHERE ap.auction_id = NEW.id
              AND (rp.roster_locked_at IS NULL OR rp.kind <> ap.kind_snapshot
                   OR rp.display_name <> ap.display_name_snapshot);
            SELECT count(*) INTO v_missing_count
            FROM public.room_players rp
            WHERE rp.room_id = NEW.room_id
              AND rp.roster_locked_at IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM public.auction_participants ap
                  WHERE ap.auction_id = NEW.id AND ap.player_id = rp.id
              );
            IF v_expected <> v_actual OR v_bad_count <> 0 OR v_missing_count <> 0 THEN
                RAISE EXCEPTION 'auction participant snapshot does not match locked room roster';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_auction_session_roster_snapshot
        AFTER INSERT ON public.auction_sessions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.auction_session_snapshot_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_pool_item_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_status text;
            v_base_bid integer;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT status, base_bid INTO v_status, v_base_bid
                FROM public.pokemon_valuations
                WHERE valuation_version_id = NEW.valuation_version_id
                  AND pokemon_id = NEW.pokemon_id;
                IF NOT FOUND OR NEW.source_status IS DISTINCT FROM v_status
                    OR NEW.source_base_bid IS DISTINCT FROM v_base_bid
                    OR NEW.attempt_count <> 0 OR NEW.pool_state <> 'available'
                THEN
                    RAISE EXCEPTION 'auction pool item must copy the pinned valuation';
                END IF;
                RETURN NEW;
            END IF;

            IF NEW.auction_id IS DISTINCT FROM OLD.auction_id
                OR NEW.valuation_version_id IS DISTINCT FROM OLD.valuation_version_id
                OR NEW.pokemon_id IS DISTINCT FROM OLD.pokemon_id
                OR NEW.source_status IS DISTINCT FROM OLD.source_status
                OR NEW.source_base_bid IS DISTINCT FROM OLD.source_base_bid
                OR NEW.opening_bid IS DISTINCT FROM OLD.opening_bid
                OR NEW.initial_queue_order IS DISTINCT FROM OLD.initial_queue_order
            THEN
                RAISE EXCEPTION 'auction pool valuation and initial order are immutable';
            END IF;
            IF (NEW.attempt_count IS DISTINCT FROM OLD.attempt_count
                OR NEW.pool_state IS DISTINCT FROM OLD.pool_state)
                AND NOT (
                    pg_catalog.pg_trigger_depth() > 1
                    AND pg_catalog.current_setting(
                        'pokedraft.auction_pool_maintenance', true
                    ) = NEW.auction_id::text || ':' || NEW.pokemon_id
                )
            THEN
                RAISE EXCEPTION 'auction pool progress is maintained by lot transitions';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_pool_items_guard
        BEFORE INSERT OR UPDATE ON public.auction_pool_items
        FOR EACH ROW EXECUTE FUNCTION public.auction_pool_item_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_lot_transition_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_attempt_count smallint;
            v_pool_state text;
            v_opening_bid integer;
            v_auction_status text;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'open' THEN
                    RAISE EXCEPTION 'auction lot rows must be created open';
                END IF;
                SELECT status INTO v_auction_status
                FROM public.auction_sessions
                WHERE id = NEW.auction_id
                FOR UPDATE;
                IF NOT FOUND OR v_auction_status <> 'running' THEN
                    RAISE EXCEPTION 'a lot can open only while the auction is running';
                END IF;
                SELECT attempt_count, pool_state, opening_bid
                  INTO v_attempt_count, v_pool_state, v_opening_bid
                FROM public.auction_pool_items
                WHERE auction_id = NEW.auction_id AND pokemon_id = NEW.pokemon_id
                FOR UPDATE;
                IF NOT FOUND OR v_pool_state <> 'available'
                    OR NEW.attempt_no <> v_attempt_count + 1
                    OR NEW.opening_bid <> v_opening_bid
                THEN
                    RAISE EXCEPTION 'lot attempt does not match available pool item';
                END IF;
                PERFORM pg_catalog.set_config(
                    'pokedraft.auction_pool_maintenance',
                    NEW.auction_id::text || ':' || NEW.pokemon_id,
                    true
                );
                UPDATE public.auction_pool_items
                SET attempt_count = attempt_count + 1,
                    pool_state = 'in_progress'
                WHERE auction_id = NEW.auction_id AND pokemon_id = NEW.pokemon_id;
                PERFORM pg_catalog.set_config('pokedraft.auction_pool_maintenance', '', true);
                RETURN NEW;
            END IF;

            IF NEW.auction_id IS DISTINCT FROM OLD.auction_id
                OR NEW.pokemon_id IS DISTINCT FROM OLD.pokemon_id
                OR NEW.attempt_no IS DISTINCT FROM OLD.attempt_no
                OR NEW.opening_bid IS DISTINCT FROM OLD.opening_bid
                OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
            THEN
                RAISE EXCEPTION 'auction lot identity is immutable';
            END IF;
            IF OLD.state <> 'open' THEN
                RAISE EXCEPTION 'terminal auction lots are immutable';
            END IF;
            IF NEW.state IS DISTINCT FROM OLD.state THEN
                IF NEW.state NOT IN ('awarded', 'unsold', 'voided')
                THEN
                    RAISE EXCEPTION 'invalid auction lot state transition';
                END IF;
                IF NEW.current_high_bid IS DISTINCT FROM OLD.current_high_bid
                    OR NEW.leader_player_id IS DISTINCT FROM OLD.leader_player_id
                THEN
                    RAISE EXCEPTION 'lot leader and bid cannot change while closing';
                END IF;
                PERFORM pg_catalog.set_config(
                    'pokedraft.auction_pool_maintenance',
                    NEW.auction_id::text || ':' || NEW.pokemon_id,
                    true
                );
                UPDATE public.auction_pool_items
                SET pool_state = CASE
                    WHEN NEW.state = 'awarded' THEN 'sold'
                    WHEN attempt_count >= 3 THEN 'exhausted'
                    ELSE 'available'
                END
                WHERE auction_id = NEW.auction_id AND pokemon_id = NEW.pokemon_id;
                PERFORM pg_catalog.set_config('pokedraft.auction_pool_maintenance', '', true);
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_lots_transition
        BEFORE INSERT OR UPDATE ON public.auction_lots
        FOR EACH ROW EXECUTE FUNCTION public.auction_lot_transition_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_session_action_append()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_revision bigint;
            v_last_sequence bigint;
        BEGIN
            SELECT auction_revision, last_action_sequence
              INTO v_revision, v_last_sequence
            FROM public.auction_sessions
            WHERE id = NEW.auction_id
            FOR UPDATE;
            IF NOT FOUND OR NEW.auction_revision <> v_revision
                OR NEW.action_sequence <> v_last_sequence + 1
            THEN
                RAISE EXCEPTION 'auction action revision or sequence is not current';
            END IF;
            UPDATE public.auction_sessions
            SET last_action_sequence = NEW.action_sequence
            WHERE id = NEW.auction_id;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_actions_sequence
        BEFORE INSERT ON public.auction_actions
        FOR EACH ROW EXECUTE FUNCTION public.auction_session_action_append()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_bid_action_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM public.auction_actions a
                WHERE a.auction_id = NEW.auction_id
                  AND a.event_id = NEW.action_id
                  AND a.action_type = 'bid_accepted'
                  AND a.actor_player_id = NEW.player_id
                  AND a.lot_id = NEW.lot_id
                  AND a.amount = NEW.amount
            ) THEN
                RAISE EXCEPTION 'accepted bid must match its auction action';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_bids_action_guard
        BEFORE INSERT ON public.auction_bids
        FOR EACH ROW EXECUTE FUNCTION public.auction_bid_action_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_participant_status_sync()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            UPDATE public.auction_participants ap
            SET participation_status = CASE
                WHEN ap.roster_count = 10 THEN 'complete'
                WHEN NEW.presence = 'left' THEN 'departed'
                ELSE 'eligible'
            END
            WHERE ap.room_id = NEW.room_id AND ap.player_id = NEW.id
              AND ap.participation_status IS DISTINCT FROM CASE
                  WHEN ap.roster_count = 10 THEN 'complete'
                  WHEN NEW.presence = 'left' THEN 'departed'
                  ELSE 'eligible'
              END;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_participant_room_presence
        AFTER UPDATE OF presence ON public.room_players
        FOR EACH ROW
        WHEN (OLD.presence IS DISTINCT FROM NEW.presence)
        EXECUTE FUNCTION public.auction_participant_status_sync()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_roster_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            UPDATE public.auction_participants
            SET roster_count = roster_count + 1,
                participation_status = CASE
                    WHEN roster_count + 1 = 10 THEN 'complete'
                    WHEN EXISTS (
                        SELECT 1 FROM public.room_players rp
                        WHERE rp.room_id = NEW.room_id
                          AND rp.id = NEW.player_id
                          AND rp.presence = 'left'
                    ) THEN 'departed'
                    ELSE 'eligible'
                END
            WHERE auction_id = NEW.auction_id AND player_id = NEW.player_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'auction roster participant does not exist';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_roster_count
        AFTER INSERT ON public.auction_roster
        FOR EACH ROW EXECUTE FUNCTION public.auction_roster_insert()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_ledger_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF NEW.entry_type = 'purchase' THEN
                UPDATE public.auction_participants
                SET spent_credits = spent_credits - NEW.amount
                WHERE auction_id = NEW.auction_id AND player_id = NEW.player_id;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'auction credit participant does not exist';
                END IF;
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_credit_ledger_spending
        AFTER INSERT ON public.auction_credit_ledger
        FOR EACH ROW EXECUTE FUNCTION public.auction_ledger_insert()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_participant_cache_check()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_auction_id uuid;
            v_player_id uuid;
            v_participant public.auction_participants%ROWTYPE;
            v_spent integer;
            v_roster_count integer;
            v_grant_count integer;
        BEGIN
            IF TG_TABLE_NAME = 'auction_roster' THEN
                v_auction_id := NEW.auction_id;
                v_player_id := NEW.player_id;
            ELSIF TG_TABLE_NAME = 'auction_credit_ledger' THEN
                v_auction_id := NEW.auction_id;
                v_player_id := NEW.player_id;
            ELSE
                v_auction_id := NEW.auction_id;
                v_player_id := NEW.player_id;
            END IF;

            SELECT * INTO v_participant
            FROM public.auction_participants
            WHERE auction_id = v_auction_id AND player_id = v_player_id;
            IF NOT FOUND THEN
                RETURN NULL;
            END IF;

            SELECT COALESCE(-sum(amount) FILTER (WHERE entry_type = 'purchase'), 0),
                   count(*) FILTER (WHERE entry_type = 'grant')
              INTO v_spent, v_grant_count
            FROM public.auction_credit_ledger
            WHERE auction_id = v_auction_id AND player_id = v_player_id;
            SELECT count(*) INTO v_roster_count
            FROM public.auction_roster
            WHERE auction_id = v_auction_id AND player_id = v_player_id;

            IF v_spent <> v_participant.spent_credits
                OR v_roster_count <> v_participant.roster_count
                OR v_grant_count <> 1
            THEN
                RAISE EXCEPTION 'auction participant caches or grant are inconsistent';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    for table_name, trigger_name in (
        ("auction_participants", "trg_auction_participant_cache_check"),
        ("auction_credit_ledger", "trg_auction_ledger_cache_check"),
        ("auction_roster", "trg_auction_roster_cache_check"),
    ):
        op.execute(
            f"""
            CREATE CONSTRAINT TRIGGER {trigger_name}
            AFTER INSERT OR UPDATE ON public.{table_name}
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.auction_participant_cache_check()
            """
        )

    op.execute(
        """
        CREATE FUNCTION public.auction_roster_settlement_check()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_state text;
            v_winner uuid;
            v_high_bid integer;
        BEGIN
            SELECT state, winner_player_id, current_high_bid
              INTO v_state, v_winner, v_high_bid
            FROM public.auction_lots
            WHERE auction_id = NEW.auction_id AND id = NEW.lot_id
              AND pokemon_id = NEW.pokemon_id;
            IF NOT FOUND OR v_state <> 'awarded'
                OR v_winner IS DISTINCT FROM NEW.player_id
                OR v_high_bid IS DISTINCT FROM NEW.amount
            THEN
                RAISE EXCEPTION 'auction roster entry does not match an awarded lot';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_auction_roster_settlement_check
        AFTER INSERT ON public.auction_roster
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.auction_roster_settlement_check()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_ledger_settlement_check()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_state text;
            v_winner uuid;
            v_high_bid integer;
            v_roster_amount integer;
        BEGIN
            IF NEW.entry_type <> 'purchase' THEN
                RETURN NULL;
            END IF;
            SELECT state, winner_player_id, current_high_bid
              INTO v_state, v_winner, v_high_bid
            FROM public.auction_lots
            WHERE auction_id = NEW.auction_id AND id = NEW.lot_id;
            SELECT amount INTO v_roster_amount
            FROM public.auction_roster
            WHERE auction_id = NEW.auction_id AND lot_id = NEW.lot_id
              AND player_id = NEW.player_id;
            IF v_state IS DISTINCT FROM 'awarded'
                OR v_winner IS DISTINCT FROM NEW.player_id
                OR v_high_bid IS DISTINCT FROM -NEW.amount
                OR v_roster_amount IS DISTINCT FROM -NEW.amount
            THEN
                RAISE EXCEPTION 'purchase ledger entry does not match an awarded roster lot';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_auction_ledger_settlement_check
        AFTER INSERT ON public.auction_credit_ledger
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.auction_ledger_settlement_check()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_award_settlement_check()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF NEW.state = 'awarded' AND NOT EXISTS (
                SELECT 1
                FROM public.auction_roster r
                JOIN public.auction_credit_ledger l
                  ON l.auction_id = r.auction_id
                 AND l.lot_id = r.lot_id
                 AND l.player_id = r.player_id
                 AND l.entry_type = 'purchase'
                WHERE r.auction_id = NEW.auction_id
                  AND r.lot_id = NEW.id
                  AND r.pokemon_id = NEW.pokemon_id
                  AND r.player_id = NEW.winner_player_id
                  AND r.amount = NEW.current_high_bid
                  AND l.amount = -NEW.current_high_bid
                  AND NEW.winner_player_id = NEW.leader_player_id
            ) THEN
                RAISE EXCEPTION 'awarded lot requires matching roster and purchase ledger entries';
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_auction_award_settlement_check
        AFTER INSERT OR UPDATE ON public.auction_lots
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.auction_award_settlement_check()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_request_update_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'auction idempotency records cannot be deleted';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id
                OR NEW.room_id IS DISTINCT FROM OLD.room_id
                OR NEW.player_id IS DISTINCT FROM OLD.player_id
                OR NEW.operation IS DISTINCT FROM OLD.operation
                OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
                OR NEW.request_hash IS DISTINCT FROM OLD.request_hash
            THEN
                RAISE EXCEPTION 'auction idempotency request identity is immutable';
            END IF;
            IF OLD.completed_at IS NOT NULL
                OR NEW.completed_at IS NULL
                OR NEW.response_status IS NULL
                OR NEW.response_body IS NULL
            THEN
                RAISE EXCEPTION 'auction idempotency response can be finalized only once';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_auction_requests_update_guard
        BEFORE UPDATE OR DELETE ON public.auction_requests
        FOR EACH ROW EXECUTE FUNCTION public.auction_request_update_guard()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.auction_append_only()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            RAISE EXCEPTION '% rows are append-only', TG_TABLE_NAME;
        END;
        $function$
        """
    )
    for table_name, trigger_name in (
        ("auction_actions", "trg_auction_actions_append_only"),
        ("auction_bids", "trg_auction_bids_append_only"),
        ("auction_roster", "trg_auction_roster_append_only"),
        ("auction_credit_ledger", "trg_auction_credit_ledger_append_only"),
    ):
        op.execute(
            f"""
            CREATE TRIGGER {trigger_name}
            BEFORE UPDATE OR DELETE ON public.{table_name}
            FOR EACH ROW EXECUTE FUNCTION public.auction_append_only()
            """
        )

    op.execute(
        """
        REVOKE TRUNCATE ON TABLE public.auction_sessions, public.auction_participants,
            public.auction_pool_items, public.auction_lots, public.auction_actions,
            public.auction_bids, public.auction_roster, public.auction_credit_ledger,
            public.auction_requests FROM PUBLIC
        """
    )
    op.execute(
        """
        DO $do$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'pokedraft') THEN
                EXECUTE 'REVOKE TRUNCATE ON TABLE public.auction_sessions, '
                    'public.auction_participants, public.auction_pool_items, '
                    'public.auction_lots, public.auction_actions, public.auction_bids, '
                    'public.auction_roster, public.auction_credit_ledger, '
                    'public.auction_requests FROM pokedraft';
            END IF;
        END;
        $do$;
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_requests_update_guard ON public.auction_requests"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_request_update_guard()")
    for table_name, trigger_name in (
        ("auction_credit_ledger", "trg_auction_credit_ledger_append_only"),
        ("auction_roster", "trg_auction_roster_append_only"),
        ("auction_bids", "trg_auction_bids_append_only"),
        ("auction_actions", "trg_auction_actions_append_only"),
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger_name} ON public.{table_name}")
    op.execute("DROP FUNCTION IF EXISTS public.auction_append_only()")

    op.execute("DROP TRIGGER IF EXISTS trg_auction_award_settlement_check ON public.auction_lots")
    op.execute("DROP FUNCTION IF EXISTS public.auction_award_settlement_check()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_ledger_settlement_check ON public.auction_credit_ledger"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_ledger_settlement_check()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_roster_settlement_check ON public.auction_roster"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_roster_settlement_check()")
    for table_name, trigger_name in (
        ("auction_roster", "trg_auction_roster_cache_check"),
        ("auction_credit_ledger", "trg_auction_ledger_cache_check"),
        ("auction_participants", "trg_auction_participant_cache_check"),
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger_name} ON public.{table_name}")
    op.execute("DROP FUNCTION IF EXISTS public.auction_participant_cache_check()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_credit_ledger_spending ON public.auction_credit_ledger"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_ledger_insert()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_roster_count ON public.auction_roster")
    op.execute("DROP FUNCTION IF EXISTS public.auction_roster_insert()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_participant_room_presence ON public.room_players"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_participant_status_sync()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_bids_action_guard ON public.auction_bids")
    op.execute("DROP FUNCTION IF EXISTS public.auction_bid_action_guard()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_actions_sequence ON public.auction_actions")
    op.execute("DROP FUNCTION IF EXISTS public.auction_session_action_append()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_lots_transition ON public.auction_lots")
    op.execute("DROP FUNCTION IF EXISTS public.auction_lot_transition_guard()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_pool_items_guard ON public.auction_pool_items")
    op.execute("DROP FUNCTION IF EXISTS public.auction_pool_item_guard()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_session_roster_snapshot ON public.auction_sessions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_session_snapshot_guard()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_auction_participants_snapshot_guard "
        "ON public.auction_participants"
    )
    op.execute("DROP FUNCTION IF EXISTS public.auction_participant_snapshot_guard()")
    op.execute("DROP TRIGGER IF EXISTS trg_auction_sessions_guard ON public.auction_sessions")
    op.execute("DROP FUNCTION IF EXISTS public.auction_session_guard()")

    op.drop_table("auction_requests")
    op.drop_table("auction_credit_ledger")
    op.drop_table("auction_roster")
    op.drop_table("auction_bids")
    op.drop_table("auction_actions")
    op.drop_table("auction_lots")
    op.drop_table("auction_pool_items")
    op.drop_table("auction_participants")
    op.drop_table("auction_sessions")
