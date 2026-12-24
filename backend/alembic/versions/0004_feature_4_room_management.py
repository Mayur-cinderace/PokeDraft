"""Feature 4: Room and player management database foundation.

Revision ID: 0004_feature_4_room_management
Revises: 0003_feature_3_valuation
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004_feature_4_room_management"
down_revision: str | Sequence[str] | None = "0003_feature_3_valuation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rooms",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=6), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("host_player_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("room_revision", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("active_player_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column("initialized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "code ~ '^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$'",
            name="ck_rooms_code_alphabet",
        ),
        sa.CheckConstraint(
            "status IN ('lobby', 'initialized', 'closed')",
            name="ck_rooms_status",
        ),
        sa.CheckConstraint(
            "room_revision >= 0",
            name="ck_rooms_revision",
        ),
        sa.CheckConstraint(
            "active_player_count >= 0 AND active_player_count <= 8",
            name="ck_rooms_active_player_count",
        ),
        sa.CheckConstraint(
            "("
            "(status = 'lobby' AND initialized_at IS NULL AND closed_at IS NULL)"
            " OR (status = 'initialized' AND initialized_at IS NOT NULL AND closed_at IS NULL)"
            " OR (status = 'closed' AND closed_at IS NOT NULL)"
            ")",
            name="ck_rooms_timestamp_state",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_rooms_code"),
    )
    op.create_index("ix_rooms_status", "rooms", ["status"])
    op.create_index("ix_rooms_host_player_id", "rooms", ["host_player_id"])

    op.create_table(
        "room_players",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("display_name", sa.String(length=20), nullable=False),
        sa.Column("slot", sa.SmallInteger(), nullable=False),
        sa.Column("join_order", sa.BigInteger(), nullable=False),
        sa.Column("presence", sa.String(length=16), nullable=False),
        sa.Column("is_host", sa.Boolean(), nullable=False),
        sa.Column("reconnect_token_hash", postgresql.BYTEA(), nullable=True),
        sa.Column("reconnect_grace_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("roster_locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.CheckConstraint(
            "kind IN ('human', 'ai')",
            name="ck_room_players_kind",
        ),
        sa.CheckConstraint(
            "char_length(btrim(display_name)) >= 1 AND char_length(display_name) <= 20",
            name="ck_room_players_display_name",
        ),
        sa.CheckConstraint(
            "slot >= 1 AND slot <= 8",
            name="ck_room_players_slot",
        ),
        sa.CheckConstraint(
            "presence IN ('connected', 'reconnecting', 'left')",
            name="ck_room_players_presence",
        ),
        sa.CheckConstraint(
            "("
            "(kind = 'ai' AND reconnect_token_hash IS NULL)"
            " OR (kind = 'human' AND presence = 'left' AND reconnect_token_hash IS NULL)"
            " OR (kind = 'human' AND presence IN ('connected', 'reconnecting') "
            "AND reconnect_token_hash IS NOT NULL)"
            ")",
            name="ck_room_players_reconnect_hash",
        ),
        sa.CheckConstraint(
            "NOT (kind = 'ai' AND is_host)",
            name="ck_room_players_ai_not_host",
        ),
        sa.CheckConstraint(
            "(presence = 'reconnecting' AND reconnect_grace_expires_at IS NOT NULL)"
            " OR (presence <> 'reconnecting' AND reconnect_grace_expires_at IS NULL)",
            name="ck_room_players_reconnect_grace",
        ),
        sa.CheckConstraint(
            "(presence = 'left' AND left_at IS NOT NULL AND NOT is_host)"
            " OR (presence <> 'left' AND left_at IS NULL)",
            name="ck_room_players_left_state",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            ondelete="CASCADE",
            name="fk_room_players_room",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_id", "id", name="uq_room_players_room_id_id"),
        sa.UniqueConstraint(
            "room_id",
            "join_order",
            name="uq_room_players_room_join_order",
        ),
    )
    op.create_index(
        "ix_room_players_room_presence",
        "room_players",
        ["room_id", "presence"],
    )
    op.create_index(
        "ix_room_players_reconnect_expiry",
        "room_players",
        ["presence", "reconnect_grace_expires_at"],
    )
    op.create_index(
        "ix_room_players_room_kind_presence",
        "room_players",
        ["room_id", "kind", "presence"],
    )
    op.create_index(
        "uq_room_players_active_slot",
        "room_players",
        ["room_id", "slot"],
        unique=True,
        postgresql_where=sa.text("presence <> 'left'"),
    )
    op.create_index(
        "uq_room_players_one_host",
        "room_players",
        ["room_id"],
        unique=True,
        postgresql_where=sa.text("is_host = true"),
    )

    op.create_foreign_key(
        "fk_rooms_host_same_room",
        "rooms",
        "room_players",
        ["id", "host_player_id"],
        ["room_id", "id"],
        ondelete="SET NULL",
        deferrable=True,
        initially="DEFERRED",
    )

    op.create_table(
        "room_ws_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("connection_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticket_hash", postgresql.BYTEA(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name="ck_room_ws_tickets_used_after_create",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            ondelete="CASCADE",
            name="fk_room_ws_tickets_room",
        ),
        sa.ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            ondelete="CASCADE",
            name="fk_room_ws_tickets_room_player",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_hash", name="uq_room_ws_tickets_hash"),
        sa.UniqueConstraint(
            "room_id",
            "player_id",
            "connection_session_id",
            name="uq_room_ws_tickets_room_player_session",
        ),
    )
    op.create_index(
        "ix_room_ws_tickets_expiry",
        "room_ws_tickets",
        ["expires_at"],
    )
    op.create_index(
        "ix_room_ws_tickets_room_player",
        "room_ws_tickets",
        ["room_id", "player_id"],
    )

    op.create_table(
        "room_presence_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("connection_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "("
            "(disconnected_at IS NULL AND lease_expires_at IS NOT NULL)"
            " OR (disconnected_at IS NOT NULL AND lease_expires_at IS NULL)"
            ")",
            name="ck_room_presence_session_state",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            ondelete="CASCADE",
            name="fk_room_presence_sessions_room",
        ),
        sa.ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            ondelete="CASCADE",
            name="fk_room_presence_sessions_room_player",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "room_id",
            "player_id",
            "connection_session_id",
            name="uq_room_presence_room_player_session",
        ),
    )
    op.create_index(
        "ix_room_presence_room_player",
        "room_presence_sessions",
        ["room_id", "player_id", "disconnected_at"],
    )
    op.create_index(
        "ix_room_presence_lease_expiry",
        "room_presence_sessions",
        ["lease_expires_at"],
    )

    op.execute(
        """
        CREATE FUNCTION public.room_lifecycle_invariant()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.status = 'lobby'
                    AND (NEW.initialized_at IS NOT NULL OR NEW.closed_at IS NOT NULL)
                THEN
                    RAISE EXCEPTION 'lobby room requires null initialized_at and closed_at';
                END IF;
                IF NEW.status = 'initialized'
                    AND (NEW.initialized_at IS NULL OR NEW.closed_at IS NOT NULL)
                THEN
                    RAISE EXCEPTION 'initialized room requires initialized_at and null closed_at';
                END IF;
                IF NEW.status = 'closed' AND NEW.closed_at IS NULL
                THEN
                    RAISE EXCEPTION 'closed room requires closed_at';
                END IF;
                IF NEW.room_revision < 0 THEN
                    RAISE EXCEPTION 'room revision cannot be negative';
                END IF;
                RETURN NEW;
            END IF;

            IF OLD.status = 'closed' AND NEW.status <> 'closed' THEN
                RAISE EXCEPTION 'closed rooms cannot transition to another status';
            END IF;
            IF OLD.initialized_at IS NOT NULL
                AND NEW.initialized_at IS DISTINCT FROM OLD.initialized_at
            THEN
                RAISE EXCEPTION 'initialized_at cannot be changed';
            END IF;
            IF OLD.closed_at IS NOT NULL
                AND NEW.closed_at IS DISTINCT FROM OLD.closed_at
            THEN
                RAISE EXCEPTION 'closed_at cannot be changed';
            END IF;
            IF OLD.status = 'initialized' AND NEW.status = 'lobby' THEN
                RAISE EXCEPTION 'initialized rooms cannot return to lobby';
            END IF;
            IF NEW.status = 'lobby'
                AND (NEW.initialized_at IS NOT NULL OR NEW.closed_at IS NOT NULL)
            THEN
                RAISE EXCEPTION 'lobby room requires null initialized_at and closed_at';
            END IF;
            IF NEW.status = 'initialized'
                AND (NEW.initialized_at IS NULL OR NEW.closed_at IS NOT NULL)
            THEN
                RAISE EXCEPTION 'initialized room requires initialized_at and null closed_at';
            END IF;
            IF NEW.status = 'closed'
                AND NEW.closed_at IS NULL
            THEN
                RAISE EXCEPTION 'closed room requires closed_at';
            END IF;
            IF NEW.room_revision < OLD.room_revision THEN
                RAISE EXCEPTION 'room revision cannot decrease';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_rooms_lifecycle_insert
        BEFORE INSERT ON public.rooms
        FOR EACH ROW EXECUTE FUNCTION public.room_lifecycle_invariant()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_rooms_lifecycle_update
        BEFORE UPDATE ON public.rooms
        FOR EACH ROW EXECUTE FUNCTION public.room_lifecycle_invariant()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.room_host_invariant()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_room_id uuid;
            v_host_id uuid;
            v_host_count integer;
            v_match_count integer;
        BEGIN
            IF TG_TABLE_NAME = 'rooms' THEN
                IF TG_OP = 'DELETE' THEN
                    RETURN NULL;
                END IF;
                v_room_id := NEW.id;
            ELSE
                IF TG_OP = 'DELETE' THEN
                    v_room_id := OLD.room_id;
                ELSE
                    v_room_id := NEW.room_id;
                END IF;
            END IF;

            IF NOT EXISTS (SELECT 1 FROM public.rooms r WHERE r.id = v_room_id) THEN
                RETURN NULL;
            END IF;

            SELECT r.host_player_id INTO v_host_id
            FROM public.rooms r
            WHERE r.id = v_room_id;

            SELECT COUNT(*) INTO v_host_count
            FROM public.room_players p
            WHERE p.room_id = v_room_id AND p.is_host = true;

            IF v_host_id IS NULL THEN
                IF v_host_count <> 0 THEN
                    RAISE EXCEPTION 'no-host room cannot contain an is_host player';
                END IF;
            ELSE
                SELECT COUNT(*) INTO v_match_count
                FROM public.room_players p
                WHERE p.room_id = v_room_id
                  AND p.id = v_host_id
                  AND p.kind = 'human'
                  AND p.presence IN ('connected', 'reconnecting')
                  AND p.is_host = true
                  AND (
                      p.presence = 'connected'
                      OR p.reconnect_grace_expires_at IS NOT NULL
                  );

                IF v_host_count <> 1 OR v_match_count <> 1 THEN
                    RAISE EXCEPTION 'room host and host player representation are inconsistent';
                END IF;
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_rooms_host_invariant
        AFTER INSERT OR UPDATE ON public.rooms
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.room_host_invariant()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_room_players_host_invariant
        AFTER INSERT OR UPDATE OR DELETE ON public.room_players
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION public.room_host_invariant()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.guard_room_active_player_count()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_maintenance_room_id text;
        BEGIN
            v_maintenance_room_id :=
                pg_catalog.current_setting(
                    'pokedraft.maintain_active_player_count',
                    true
                );
            IF pg_catalog.pg_trigger_depth() > 1
                AND v_maintenance_room_id = NEW.id::text
            THEN
                IF NEW.active_player_count < 0 OR NEW.active_player_count > 8 THEN
                    RAISE EXCEPTION 'active_player_count must be between 0 and 8';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'rooms.active_player_count is maintenance-only';
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.guard_room_active_player_count_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        BEGIN
            IF NEW.active_player_count <> 0 THEN
                RAISE EXCEPTION 'new rooms must start with active_player_count 0';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_rooms_active_player_count_insert
        BEFORE INSERT ON public.rooms
        FOR EACH ROW EXECUTE FUNCTION public.guard_room_active_player_count_insert()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_rooms_active_player_count_update
        BEFORE UPDATE OF active_player_count ON public.rooms
        FOR EACH ROW EXECUTE FUNCTION public.guard_room_active_player_count()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.adjust_room_active_player_count(
            p_room_id uuid,
            p_delta smallint
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_room public.rooms%ROWTYPE;
            v_new_count smallint;
        BEGIN
            SELECT r.* INTO v_room
            FROM public.rooms r
            WHERE r.id = p_room_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'room does not exist';
            END IF;

            PERFORM pg_catalog.set_config(
                'pokedraft.maintain_active_player_count',
                p_room_id::text,
                true
            );

            UPDATE public.rooms r
            SET active_player_count = r.active_player_count + p_delta
            WHERE r.id = p_room_id
            RETURNING r.active_player_count INTO v_new_count;

            PERFORM pg_catalog.set_config(
                'pokedraft.maintain_active_player_count',
                '',
                true
            );

            IF v_new_count < 0 OR v_new_count > 8 THEN
                RAISE EXCEPTION 'active_player_count must remain between 0 and 8';
            END IF;
        END;
        $function$
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.room_player_active_count_trigger()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_delta smallint;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                v_delta := CASE WHEN NEW.presence <> 'left' THEN 1 ELSE 0 END;
                PERFORM public.adjust_room_active_player_count(NEW.room_id, v_delta);
            ELSIF TG_OP = 'DELETE' THEN
                v_delta := CASE WHEN OLD.presence <> 'left' THEN -1 ELSE 0 END;
                PERFORM public.adjust_room_active_player_count(OLD.room_id, v_delta);
            ELSE
                IF OLD.presence <> 'left' AND NEW.presence = 'left' THEN
                    v_delta := -1;
                ELSIF OLD.presence = 'left' AND NEW.presence <> 'left' THEN
                    v_delta := 1;
                ELSE
                    v_delta := 0;
                END IF;
                IF v_delta <> 0 THEN
                    PERFORM public.adjust_room_active_player_count(NEW.room_id, v_delta);
                END IF;
            END IF;
            RETURN NULL;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_room_players_active_count
        AFTER INSERT OR UPDATE OR DELETE ON public.room_players
        FOR EACH ROW EXECUTE FUNCTION public.room_player_active_count_trigger()
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.room_player_roster_invariant()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $function$
        DECLARE
            v_status text;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT r.status INTO v_status FROM public.rooms r WHERE r.id = NEW.room_id;
                IF v_status <> 'lobby' THEN
                    RAISE EXCEPTION 'players cannot be inserted after initialization';
                END IF;
            ELSIF TG_OP = 'DELETE' THEN
                SELECT r.status INTO v_status FROM public.rooms r WHERE r.id = OLD.room_id;
                IF v_status = 'initialized' THEN
                    RAISE EXCEPTION 'players cannot be deleted after initialization';
                END IF;
                IF v_status = 'closed' THEN
                    RAISE EXCEPTION 'players cannot be deleted from closed rooms';
                END IF;
                IF OLD.kind = 'ai' AND v_status <> 'lobby' THEN
                    RAISE EXCEPTION 'AI players can only be removed from lobby';
                END IF;
            ELSE
                SELECT r.status INTO v_status FROM public.rooms r WHERE r.id = OLD.room_id;
                IF v_status = 'closed' THEN
                    RAISE EXCEPTION 'players cannot be changed in closed rooms';
                END IF;
                IF v_status = 'initialized' THEN
                    IF NEW.room_id IS DISTINCT FROM OLD.room_id
                        OR NEW.kind IS DISTINCT FROM OLD.kind
                        OR NEW.slot IS DISTINCT FROM OLD.slot
                        OR NEW.join_order IS DISTINCT FROM OLD.join_order
                        OR NEW.id IS DISTINCT FROM OLD.id
                        OR NEW.display_name IS DISTINCT FROM OLD.display_name
                    THEN
                        RAISE EXCEPTION 'initialized roster fields are immutable';
                    END IF;
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_room_players_roster_invariant
        BEFORE INSERT OR UPDATE OR DELETE ON public.room_players
        FOR EACH ROW EXECUTE FUNCTION public.room_player_roster_invariant()
        """
    )

    op.execute(
        "REVOKE TRUNCATE ON TABLE public.rooms, public.room_players FROM PUBLIC"
    )
    op.execute(
        "REVOKE INSERT (active_player_count), UPDATE (active_player_count) "
        "ON TABLE public.rooms FROM PUBLIC"
    )
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.adjust_room_active_player_count(uuid, smallint) "
        "FROM PUBLIC"
    )
    op.execute(
        """
        DO $do$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'pokedraft') THEN
                EXECUTE 'REVOKE TRUNCATE ON TABLE public.rooms, public.room_players FROM pokedraft';
                EXECUTE 'REVOKE INSERT (active_player_count), UPDATE (active_player_count) '
                        'ON TABLE public.rooms FROM pokedraft';
            END IF;
        END;
        $do$
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_room_players_roster_invariant ON public.room_players")
    op.execute("DROP FUNCTION IF EXISTS public.room_player_roster_invariant()")
    op.execute("DROP TRIGGER IF EXISTS trg_room_players_active_count ON public.room_players")
    op.execute("DROP FUNCTION IF EXISTS public.room_player_active_count_trigger()")
    op.execute("DROP FUNCTION IF EXISTS public.adjust_room_active_player_count(uuid, smallint)")
    op.execute("DROP TRIGGER IF EXISTS trg_rooms_active_player_count_update ON public.rooms")
    op.execute("DROP TRIGGER IF EXISTS trg_rooms_active_player_count_insert ON public.rooms")
    op.execute("DROP FUNCTION IF EXISTS public.guard_room_active_player_count()")
    op.execute("DROP FUNCTION IF EXISTS public.guard_room_active_player_count_insert()")
    op.execute("DROP TRIGGER IF EXISTS trg_room_players_host_invariant ON public.room_players")
    op.execute("DROP TRIGGER IF EXISTS trg_rooms_host_invariant ON public.rooms")
    op.execute("DROP FUNCTION IF EXISTS public.room_host_invariant()")
    op.execute("DROP TRIGGER IF EXISTS trg_rooms_lifecycle_update ON public.rooms")
    op.execute("DROP TRIGGER IF EXISTS trg_rooms_lifecycle_insert ON public.rooms")
    op.execute("DROP FUNCTION IF EXISTS public.room_lifecycle_invariant()")

    op.drop_constraint(
        "fk_rooms_host_same_room",
        "rooms",
        type_="foreignkey",
    )
    op.drop_table("room_presence_sessions")
    op.drop_table("room_ws_tickets")
    op.drop_table("room_players")
    op.drop_table("rooms")
