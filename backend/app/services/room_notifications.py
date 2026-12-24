import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

import asyncpg
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.auction import AuctionAction, AuctionSession
from app.models.room import RoomPlayer, RoomPresenceSession
from app.schemas.auction import AuctionSnapshotOut
from app.schemas.room import RoomSnapshotOut
from app.services.auction import AUCTION_NOTIFICATION_CHANNEL
from app.services.room import RoomService, RoomServiceError

logger = logging.getLogger(__name__)


def _utc_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

ROOM_NOTIFICATION_CHANNEL = "pokedraft_room_events"
_EVENT_TYPES = {
    "room.snapshot",
    "room.player_joined",
    "room.player_left",
    "room.presence_changed",
    "room.host_changed",
    "room.initialized",
    "room.closed",
    "room.error",
}
_EVENT_TYPE_ALIASES = {
    "room.created": "room.snapshot",
    "room.ai_added": "room.player_joined",
    "room.ai_removed": "room.player_left",
    "room.player_updated": "room.snapshot",
    "room.grace_expired": "room.player_left",
}


class RoomSocket(Protocol):
    async def send_json(self, event: dict[str, Any]) -> None: ...

    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


class RoomConnectionHub:
    """Forward committed room snapshots to sockets connected to this instance."""

    def __init__(self) -> None:
        self._connections: dict[
            UUID,
            dict[RoomSocket, tuple[UUID | None, UUID | None]],
        ] = {}
        self._delivery_locks: dict[UUID, asyncio.Lock] = {}
        self._auction_cursors: dict[tuple[UUID, UUID], int] = {}
        self._lock = asyncio.Lock()

    async def register(
        self,
        room_id: UUID,
        websocket: RoomSocket,
        *,
        player_id: UUID | None = None,
        connection_session_id: UUID | None = None,
    ) -> None:
        async with self._lock:
            self._connections.setdefault(room_id, {})[websocket] = (
                player_id,
                connection_session_id,
            )
            self._delivery_locks.setdefault(room_id, asyncio.Lock())

    async def unregister(self, room_id: UUID, websocket: RoomSocket) -> None:
        async with self._lock:
            connections = self._connections.get(room_id)
            if connections is None:
                return
            connections.pop(websocket, None)
            if not connections:
                self._connections.pop(room_id, None)
                self._auction_cursors = {
                    key: sequence
                    for key, sequence in self._auction_cursors.items()
                    if key[0] != room_id
                }

    async def send_snapshot(
        self,
        room_id: UUID,
        websocket: RoomSocket,
    ) -> bool:
        async with self._lock:
            delivery_lock = self._delivery_locks.setdefault(room_id, asyncio.Lock())
        async with delivery_lock:
            snapshot = await self._load_snapshot(room_id)
            if snapshot is None:
                return False
            await websocket.send_json(
                self._event(
                    snapshot,
                    "room.closed" if snapshot.status == "closed" else "room.snapshot",
                    _utc_timestamp(datetime.now(UTC)),
                )
            )
            return await self._send_auction_snapshot_locked(room_id, websocket)

    async def forward_notification(self, payload: str) -> None:
        try:
            notification = json.loads(payload)
        except (TypeError, json.JSONDecodeError):
            logger.warning("Rejected malformed room notification payload")
            return

        if isinstance(notification, dict) and (
            notification.get("namespace") == "auction"
            or "auction_id" in notification
        ):
            await self.forward_auction_notification(notification)
            return

        try:
            if not isinstance(notification, dict):
                raise ValueError
            room_id = UUID(notification["room_id"])
            revision = notification["room_revision"]
            original_type = notification["event_type"]
            timestamp = notification["timestamp"]
            if (
                not isinstance(revision, int)
                or revision < 0
                or not isinstance(original_type, str)
                or not isinstance(timestamp, str)
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            logger.warning("Rejected malformed room notification payload")
            return

        async with self._lock:
            delivery_lock = self._delivery_locks.setdefault(room_id, asyncio.Lock())
        async with delivery_lock:
            async with self._lock:
                connections = tuple(self._connections.get(room_id, {}))
            if not connections:
                return

            snapshot = await self._load_snapshot(room_id)
            if snapshot is None or snapshot.room_revision < revision:
                return

            event_type = _EVENT_TYPE_ALIASES.get(original_type, original_type)
            if event_type not in _EVENT_TYPES:
                event_type = "room.snapshot"
            if snapshot.status == "closed":
                event_type = "room.closed"
            elif snapshot.room_revision > revision:
                event_type = "room.snapshot"

            event = self._event(snapshot, event_type, timestamp)
            await asyncio.gather(
                *(self._send_or_close(websocket, event) for websocket in connections)
            )

    async def send_auction_snapshot(
        self,
        room_id: UUID,
        websocket: RoomSocket,
    ) -> bool:
        async with self._lock:
            delivery_lock = self._delivery_locks.setdefault(room_id, asyncio.Lock())
        async with delivery_lock:
            return await self._send_auction_snapshot_locked(room_id, websocket)

    async def _send_auction_snapshot_locked(
        self,
        room_id: UUID,
        websocket: RoomSocket,
    ) -> bool:
        state = await self._load_auction_state(room_id)
        if state is None:
            return False
        room_snapshot, snapshot, _, authorized_sessions = state
        if snapshot is None:
            return True
        identity = await self._connection_identity(room_id, websocket)
        if identity not in authorized_sessions:
            return False
        event = self._auction_envelope(
            room_id=room_id,
            room_revision=room_snapshot.room_revision,
            auction_id=snapshot.auction_id,
            auction_revision=snapshot.auction_revision,
            event_id=f"{snapshot.auction_id}:snapshot:{snapshot.auction_revision}",
            event_type="auction.snapshot",
            timestamp=_utc_timestamp(snapshot.server_time),
            payload={"snapshot": snapshot.model_dump(mode="json")},
        )
        await self._send_or_close(websocket, event)
        async with self._lock:
            self._auction_cursors[(room_id, snapshot.auction_id)] = (
                snapshot.last_action_sequence
            )
        return True

    async def forward_auction_notification(self, notification: dict[str, Any]) -> None:
        try:
            room_id = UUID(notification["room_id"])
            auction_id = UUID(notification["auction_id"])
            notified_revision = notification["auction_revision"]
            if not isinstance(notified_revision, int) or notified_revision < 1:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            logger.warning("Rejected malformed auction notification payload")
            return

        async with self._lock:
            delivery_lock = self._delivery_locks.setdefault(room_id, asyncio.Lock())
        async with delivery_lock:
            async with self._lock:
                connections = dict(self._connections.get(room_id, {}))
                cursor = self._auction_cursors.get((room_id, auction_id))
            if not connections:
                return

            first_unseen_sequence = 0 if cursor is None else cursor
            state = await self._load_auction_state(
                room_id,
                auction_id,
                first_unseen_sequence,
            )
            if state is None:
                return
            room_snapshot, snapshot, actions, authorized_sessions = state
            if snapshot is None or snapshot.auction_revision < notified_revision:
                return
            if snapshot.last_action_sequence <= first_unseen_sequence:
                return
            recipients = [
                websocket
                for websocket, identity in connections.items()
                if identity in authorized_sessions
            ]
            if not recipients:
                return

            if (
                not actions
                or len(actions) > 200
                or (
                    actions[0].action_sequence != first_unseen_sequence + 1
                    or actions[-1].action_sequence != snapshot.last_action_sequence
                )
            ):
                event = self._auction_envelope(
                    room_id=room_id,
                    room_revision=room_snapshot.room_revision,
                    auction_id=snapshot.auction_id,
                    auction_revision=snapshot.auction_revision,
                    event_id=f"{snapshot.auction_id}:snapshot:{snapshot.auction_revision}",
                    event_type="auction.snapshot",
                    timestamp=_utc_timestamp(snapshot.server_time),
                    payload={"snapshot": snapshot.model_dump(mode="json")},
                )
            else:
                changes = [
                    change
                    for action in actions
                    for change in self._action_changes(action)
                ]
                event = self._auction_envelope(
                    room_id=room_id,
                    room_revision=room_snapshot.room_revision,
                    auction_id=snapshot.auction_id,
                    auction_revision=snapshot.auction_revision,
                    event_id=f"{snapshot.auction_id}:update:{snapshot.auction_revision}",
                    event_type="auction.update",
                    timestamp=_utc_timestamp(snapshot.server_time),
                    payload={
                        "snapshot": snapshot.model_dump(mode="json"),
                        "changes": changes,
                    },
                )
            await asyncio.gather(
                *(self._send_or_close(websocket, event) for websocket in recipients)
            )
            async with self._lock:
                self._auction_cursors[(room_id, snapshot.auction_id)] = (
                    snapshot.last_action_sequence
                )

    async def reconcile_all(self) -> None:
        async with self._lock:
            connections = {
                room_id: dict(websockets)
                for room_id, websockets in self._connections.items()
            }
        for room_id, websocket_identities in connections.items():
            async with self._lock:
                delivery_lock = self._delivery_locks.setdefault(
                    room_id,
                    asyncio.Lock(),
                )
            async with delivery_lock:
                snapshot = await self._load_snapshot(room_id)
                if snapshot is None:
                    continue
                room_event = self._event(
                    snapshot,
                    "room.closed" if snapshot.status == "closed" else "room.snapshot",
                    _utc_timestamp(datetime.now(UTC)),
                )
                await asyncio.gather(
                    *(
                        self._send_or_close(websocket, room_event)
                        for websocket in websocket_identities
                    )
                )
                auction_state = await self._load_auction_state(room_id)
                if auction_state is None:
                    continue
                room_snapshot, auction_snapshot, _, authorized_sessions = auction_state
                if auction_snapshot is None:
                    continue
                auction_event = self._auction_envelope(
                    room_id=room_id,
                    room_revision=room_snapshot.room_revision,
                    auction_id=auction_snapshot.auction_id,
                    auction_revision=auction_snapshot.auction_revision,
                    event_id=(
                        f"{auction_snapshot.auction_id}:snapshot:"
                        f"{auction_snapshot.auction_revision}"
                    ),
                    event_type="auction.snapshot",
                    timestamp=_utc_timestamp(auction_snapshot.server_time),
                    payload={
                        "snapshot": auction_snapshot.model_dump(mode="json")
                    },
                )
                await asyncio.gather(
                    *(
                        self._send_or_close(websocket, auction_event)
                        for websocket, identity in websocket_identities.items()
                        if identity in authorized_sessions
                    )
                )
                async with self._lock:
                    self._auction_cursors[(room_id, auction_snapshot.auction_id)] = (
                        auction_snapshot.last_action_sequence
                    )

    async def _load_snapshot(self, room_id: UUID) -> RoomSnapshotOut | None:
        async with AsyncSessionLocal() as db:
            return await RoomService(db).get_snapshot_by_id(room_id)

    async def _load_auction_state(
        self,
        room_id: UUID,
        auction_id: UUID | None = None,
        after_sequence: int | None = None,
    ) -> tuple[
        RoomSnapshotOut,
        AuctionSnapshotOut | None,
        list[AuctionAction],
        set[tuple[UUID, UUID]],
    ] | None:
        async with AsyncSessionLocal() as db:
            async with db.begin():
                rooms = RoomService(db)
                room = await rooms._lock_room_by_id(room_id)
                if room is None:
                    return None
                room_snapshot = await rooms._snapshot_locked(room)
                query = select(AuctionSession).where(
                    AuctionSession.room_id == room_id
                )
                if auction_id is not None:
                    query = query.where(AuctionSession.id == auction_id)
                auction = await db.scalar(query.with_for_update())
                if auction is None:
                    return room_snapshot, None, [], set()

                from app.services.auction import AuctionService

                auction_service = AuctionService(db)
                snapshot = await auction_service._snapshot_locked(room, auction)
                actions: list[AuctionAction] = []
                if after_sequence is not None:
                    actions = list(
                        (
                            await db.scalars(
                                select(AuctionAction)
                                .where(
                                    AuctionAction.auction_id == auction.id,
                                    AuctionAction.action_sequence > after_sequence,
                                    AuctionAction.action_sequence
                                    <= snapshot.last_action_sequence,
                                )
                                .order_by(AuctionAction.action_sequence)
                                .limit(201)
                            )
                        ).all()
                    )
                active_sessions = (
                    await db.execute(
                        select(
                            RoomPresenceSession.player_id,
                            RoomPresenceSession.connection_session_id,
                        )
                        .join(
                            RoomPlayer,
                            (RoomPlayer.room_id == RoomPresenceSession.room_id)
                            & (RoomPlayer.id == RoomPresenceSession.player_id),
                        )
                        .where(
                            RoomPresenceSession.room_id == room_id,
                            RoomPresenceSession.disconnected_at.is_(None),
                            RoomPresenceSession.lease_expires_at
                            > func.clock_timestamp(),
                            RoomPlayer.presence == "connected",
                        )
                    )
                ).all()
                return (
                    room_snapshot,
                    snapshot,
                    actions,
                    set(active_sessions),
                )

    async def _connection_identity(
        self,
        room_id: UUID,
        websocket: RoomSocket,
    ) -> tuple[UUID | None, UUID | None] | None:
        async with self._lock:
            connections = self._connections.get(room_id, {})
            return connections.get(websocket)

    @staticmethod
    async def _send_or_close(websocket: RoomSocket, event: dict[str, Any]) -> None:
        try:
            await websocket.send_json(event)
        except Exception as exc:
            logger.warning(
                "Room event delivery failed (%s)",
                type(exc).__name__,
            )
            try:
                await websocket.close(code=1011, reason="delivery_failed")
            except Exception:
                logger.debug("Room socket was already closed during delivery failure")

    async def send_error(
        self,
        room_id: UUID,
        websocket: RoomSocket,
        code: str,
        message: str,
    ) -> None:
        snapshot = await self._load_snapshot(room_id)
        if snapshot is None:
            return
        await websocket.send_json(
            {
                "room_id": str(snapshot.room_id),
                "room_revision": snapshot.room_revision,
                "event_id": f"{snapshot.room_id}:{snapshot.room_revision}",
                "event_type": "room.error",
                "timestamp": _utc_timestamp(datetime.now(UTC)),
                "payload": {"code": code, "message": message},
            }
        )

    @staticmethod
    def _event(
        snapshot: RoomSnapshotOut,
        event_type: str,
        timestamp: str,
    ) -> dict[str, Any]:
        return {
            "room_id": str(snapshot.room_id),
            "room_revision": snapshot.room_revision,
            "event_id": f"{snapshot.room_id}:{snapshot.room_revision}",
            "event_type": event_type,
            "timestamp": timestamp,
            "payload": snapshot.model_dump(mode="json"),
        }

    @staticmethod
    def _auction_envelope(
        *,
        room_id: UUID,
        room_revision: int,
        auction_id: UUID,
        auction_revision: int,
        event_id: str,
        event_type: str,
        timestamp: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "room_id": str(room_id),
            "room_revision": room_revision,
            "auction_id": str(auction_id),
            "auction_revision": auction_revision,
            "event_id": event_id,
            "event_type": event_type,
            "timestamp": timestamp,
            "payload": payload,
        }

    @staticmethod
    def _action_changes(action: AuctionAction) -> list[dict[str, Any]]:
        details = action.details or {}
        base: dict[str, Any] = {
            "event_id": str(action.event_id),
            "action_sequence": action.action_sequence,
        }
        if action.lot_id is not None:
            base["lot_id"] = str(action.lot_id)
        if action.actor_player_id is not None:
            base["player_id"] = str(action.actor_player_id)
        if action.amount is not None:
            base["amount"] = action.amount

        event_type = action.action_type
        if event_type in {"created", "started"}:
            base.update({"type": f"auction.{event_type}", "status": details.get("status")})
            if event_type == "created" and details.get("status") == "incomplete":
                terminal = dict(base)
                terminal["event_id"] = f"{action.event_id}:incomplete"
                terminal["type"] = "auction.incomplete"
                return [base, terminal]
        elif event_type == "lot_opened":
            base.update(
                {
                    "type": "auction.lot_opened",
                    "pokemon_id": details.get("pokemon_id"),
                    "attempt_no": details.get("attempt_no"),
                    "opening_bid": details.get("opening_bid"),
                    "deadline_at": details.get("deadline_at"),
                }
            )
        elif event_type == "bid_accepted":
            base.update(
                {
                    "type": "auction.bid_accepted",
                    "deadline_at": details.get("deadline_at"),
                }
            )
            extension = dict(base)
            extension["event_id"] = f"{action.event_id}:extension"
            extension["type"] = "auction.lot_extended"
            return [base, extension]
        elif event_type == "pass_recorded":
            base["type"] = "auction.participant_passed"
            base["bid_sequence"] = details.get("bid_sequence")
        elif event_type in {"lot_awarded", "lot_unsold", "lot_voided"}:
            base["type"] = f"auction.{event_type}"
            for key in ("pokemon_id", "attempt_no", "reason"):
                if key in details:
                    base[key] = details[key]
        elif event_type == "participant_changed":
            presence = details.get("presence")
            base["type"] = (
                "auction.participant_reconnected"
                if presence == "connected"
                else "auction.participant_disconnected"
            )
            base["presence"] = presence
            base["participation_status"] = details.get("participation_status")
        elif event_type == "status_changed":
            status = details.get("status")
            status_events = {
                "awaiting_players": "auction.suspended",
                "awaiting_ai": "auction.awaiting_ai",
                "completed": "auction.completed",
                "incomplete": "auction.incomplete",
                "running": "auction.resumed",
            }
            base["type"] = status_events.get(status, "auction.status_changed")
            base["status"] = status
            if "completion_reason" in details:
                base["completion_reason"] = details["completion_reason"]
        else:
            return []
        return [base]


class RoomNotificationListener:
    """Reconnectable PostgreSQL LISTEN consumer for one application instance."""

    def __init__(
        self,
        hub: RoomConnectionHub,
        database_url: str | None = None,
    ) -> None:
        self.hub = hub
        self.database_url = database_url or settings.database_url
        self.connected = asyncio.Event()
        self._dispatch_tasks: set[asyncio.Task[None]] = set()

    async def run(self, stop_event: asyncio.Event) -> None:
        retry_delay = 1
        while not stop_event.is_set():
            connection: asyncpg.Connection | None = None
            disconnected = asyncio.Event()
            try:
                database_url = make_url(self.database_url).set(
                    drivername="postgresql"
                ).render_as_string(hide_password=False)
                connection = await asyncio.wait_for(
                    asyncpg.connect(database_url, timeout=5),
                    timeout=6,
                )
                connection.add_termination_listener(
                    lambda _connection, event=disconnected: event.set()
                )
                await connection.add_listener(
                    ROOM_NOTIFICATION_CHANNEL,
                    self._on_notification,
                )
                await connection.add_listener(
                    AUCTION_NOTIFICATION_CHANNEL,
                    self._on_notification,
                )
                self.connected.set()
                retry_delay = 1
                await self.hub.reconcile_all()

                stop_wait = asyncio.create_task(stop_event.wait())
                disconnect_wait = asyncio.create_task(disconnected.wait())
                done, pending = await asyncio.wait(
                    (stop_wait, disconnect_wait),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                if disconnect_wait in done and disconnected.is_set():
                    logger.warning("Room notification listener disconnected")
            except Exception as exc:
                logger.warning(
                    "Room notification listener unavailable (%s)",
                    type(exc).__name__,
                )
            finally:
                self.connected.clear()
                if connection is not None and not connection.is_closed():
                    try:
                        await connection.close()
                    except Exception as exc:
                        logger.warning(
                            "Room notification listener close failed (%s)",
                            type(exc).__name__,
                        )

            if not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=retry_delay)
                except TimeoutError:
                    retry_delay = min(retry_delay * 2, 15)

        if self._dispatch_tasks:
            await asyncio.gather(*self._dispatch_tasks, return_exceptions=True)

    def _on_notification(
        self,
        _connection: asyncpg.Connection,
        _process_id: int,
        _channel: str,
        payload: str,
    ) -> None:
        task = asyncio.create_task(self.hub.forward_notification(payload))
        self._dispatch_tasks.add(task)
        task.add_done_callback(self._finish_dispatch)

    def _finish_dispatch(self, task: asyncio.Task[None]) -> None:
        self._dispatch_tasks.discard(task)
        try:
            task.result()
        except (SQLAlchemyError, RoomServiceError, OSError) as exc:
            logger.warning(
                "Room notification forwarding failed (%s)",
                type(exc).__name__,
            )
        except Exception as exc:
            logger.error(
                "Unexpected room notification forwarding failure (%s)",
                type(exc).__name__,
            )


room_connection_hub = RoomConnectionHub()
room_notification_listener = RoomNotificationListener(room_connection_hub)


async def run_room_notification_listener(stop_event: asyncio.Event) -> None:
    await room_notification_listener.run(stop_event)
