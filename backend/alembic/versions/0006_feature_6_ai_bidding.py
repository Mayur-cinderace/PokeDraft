"""Feature 6: AI strategies, execution phase, and AI decision audit.

Revision ID: 0006_feature_6_ai_bidding
Revises: 0005_feature_5_auction_core
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006_feature_6_ai_bidding"
down_revision = "0005_feature_5_auction_core"
branch_labels = None
depends_on = None

STRATEGIES = "('conservative', 'aggressive', 'balanced', 'adaptive')"

NEW_SESSION_GUARD = """
        CREATE OR REPLACE FUNCTION public.auction_session_guard()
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
            IF OLD.execution_phase = 'ai' AND NEW.execution_phase <> 'ai' THEN
                RAISE EXCEPTION 'AI execution phase cannot be reverted';
            END IF;
            IF NEW.status IS DISTINCT FROM OLD.status THEN
                IF NOT (
                    (OLD.status = 'ready' AND NEW.status IN ('running', 'incomplete'))
                    OR (OLD.status = 'running' AND NEW.status IN
                        ('awaiting_players', 'awaiting_ai', 'completed', 'incomplete'))
                    OR (OLD.status = 'awaiting_players' AND NEW.status IN
                        ('running', 'incomplete'))
                    OR (OLD.status = 'awaiting_ai' AND NEW.status = 'incomplete')
                    OR (OLD.status = 'awaiting_ai' AND NEW.status = 'running'
                        AND NEW.execution_phase = 'ai')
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

OLD_SESSION_GUARD = """
        CREATE OR REPLACE FUNCTION public.auction_session_guard()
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


def upgrade() -> None:
    op.add_column("room_players", sa.Column("ai_strategy", sa.String(16), nullable=True))
    op.execute("UPDATE room_players SET ai_strategy = 'balanced' WHERE kind = 'ai'")
    op.create_check_constraint(
        "ck_room_players_ai_strategy",
        "room_players",
        f"ai_strategy IS NULL OR (kind = 'ai' AND ai_strategy IN {STRATEGIES})",
    )
    # Nullable, and left NULL for existing rows: snapshot rows are immutable and
    # the engine reads NULL on an AI seat as 'balanced'.
    op.add_column(
        "auction_participants", sa.Column("ai_strategy_snapshot", sa.String(16), nullable=True)
    )
    op.create_check_constraint(
        "ck_auction_participants_ai_strategy",
        "auction_participants",
        "ai_strategy_snapshot IS NULL OR "
        f"(kind_snapshot = 'ai' AND ai_strategy_snapshot IN {STRATEGIES})",
    )
    op.add_column(
        "auction_sessions",
        sa.Column("execution_phase", sa.String(8), server_default="human", nullable=False),
    )
    op.create_check_constraint(
        "ck_auction_sessions_execution_phase",
        "auction_sessions",
        "execution_phase IN ('human', 'ai')",
    )
    op.execute(NEW_SESSION_GUARD)

    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "ai_decisions",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("auction_id", uuid, nullable=False),
        sa.Column("participant_id", uuid, nullable=False),
        sa.Column("lot_id", uuid, nullable=False),
        sa.Column("pokemon_id", sa.String(96), nullable=False),
        sa.Column("input_auction_revision", sa.BigInteger(), nullable=False),
        sa.Column("strategy_id", sa.String(16), nullable=False),
        sa.Column("strategy_version", sa.String(16), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=True),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.Column("summary", postgresql.JSONB(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("result_code", sa.String(64), nullable=True),
        sa.Column("action_event_id", uuid, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["auction_id"], ["auction_sessions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "auction_id",
            "participant_id",
            "lot_id",
            "input_auction_revision",
            name="uq_ai_decisions_input",
        ),
        sa.CheckConstraint("action IN ('bid', 'pass', 'no_action')", name="ck_ai_decisions_action"),
        sa.CheckConstraint(
            "state IN ('executed', 'no_action', 'rejected')", name="ck_ai_decisions_state"
        ),
        sa.CheckConstraint(
            "(action = 'bid' AND amount > 0 AND amount % 5 = 0) "
            "OR (action <> 'bid' AND amount IS NULL)",
            name="ck_ai_decisions_amount",
        ),
    )
    op.create_index("ix_ai_decisions_lot", "ai_decisions", ["auction_id", "lot_id"])


def downgrade() -> None:
    # Fails on purpose if an AI phase left data the older guard cannot represent.
    op.drop_table("ai_decisions")
    op.execute(OLD_SESSION_GUARD)
    op.drop_constraint("ck_auction_sessions_execution_phase", "auction_sessions")
    op.drop_column("auction_sessions", "execution_phase")
    op.drop_constraint("ck_auction_participants_ai_strategy", "auction_participants")
    op.drop_column("auction_participants", "ai_strategy_snapshot")
    op.drop_constraint("ck_room_players_ai_strategy", "room_players")
    op.drop_column("room_players", "ai_strategy")
