import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.auction import AuctionAction
from app.services.room_notifications import RoomConnectionHub


class RecordingSocket:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def send_json(self, event: dict) -> None:
        self.events.append(event)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.close_args = (code, reason)


def test_bid_action_emits_bid_and_extension_without_private_details() -> None:
    action_id = uuid4()
    action = AuctionAction(
        event_id=action_id,
        auction_id=uuid4(),
        action_sequence=8,
        auction_revision=4,
        action_type="bid_accepted",
        actor_player_id=uuid4(),
        lot_id=uuid4(),
        amount=75,
        details={
            "deadline_at": "2026-12-23T12:00:00+00:00",
            "reconnect_token_hash": "private",
        },
    )

    changes = RoomConnectionHub._action_changes(action)

    assert [change["type"] for change in changes] == [
        "auction.bid_accepted",
        "auction.lot_extended",
    ]
    assert changes[0]["event_id"] != changes[1]["event_id"]
    assert all("reconnect_token_hash" not in change for change in changes)
    assert all(change["action_sequence"] == 8 for change in changes)


@pytest.mark.parametrize(
    ("status", "event_type"),
    [
        ("awaiting_players", "auction.suspended"),
        ("awaiting_ai", "auction.awaiting_ai"),
        ("completed", "auction.completed"),
        ("incomplete", "auction.incomplete"),
        ("running", "auction.resumed"),
    ],
)
def test_status_change_actions_map_to_client_event_types(
    status: str,
    event_type: str,
) -> None:
    action = AuctionAction(
        event_id=uuid4(),
        auction_id=uuid4(),
        action_sequence=1,
        auction_revision=1,
        action_type="status_changed",
        details={"status": status},
    )

    assert RoomConnectionHub._action_changes(action)[0]["type"] == event_type


@pytest.mark.asyncio
async def test_committed_auction_update_is_room_scoped_and_duplicate_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    room_id = uuid4()
    auction_id = uuid4()
    player_id = uuid4()
    session_id = uuid4()
    socket = RecordingSocket()
    unrelated_socket = RecordingSocket()
    hub = RoomConnectionHub()
    await hub.register(
        room_id,
        socket,
        player_id=player_id,
        connection_session_id=session_id,
    )
    await hub.register(uuid4(), unrelated_socket)

    action = AuctionAction(
        event_id=uuid4(),
        auction_id=auction_id,
        action_sequence=1,
        auction_revision=1,
        action_type="lot_opened",
        lot_id=uuid4(),
        details={
            "pokemon_id": "form-1",
            "attempt_no": 1,
            "opening_bid": 10,
            "deadline_at": "2026-12-23T12:00:00+00:00",
            "credential": "must-not-be-broadcast",
        },
    )
    room_snapshot = SimpleNamespace(room_revision=12)
    snapshot = SimpleNamespace(
        auction_id=auction_id,
        auction_revision=1,
        last_action_sequence=1,
        server_time=datetime(2026, 12, 23, tzinfo=UTC),
        model_dump=lambda mode: _snapshot_dump(mode, auction_id),
    )
    async def load_state(_room_id, _auction_id, after_sequence):
        assert _room_id == room_id
        assert _auction_id == auction_id
        assert after_sequence in {0, 1}
        actions = [action] if after_sequence == 0 else []
        return room_snapshot, snapshot, actions, {(player_id, session_id)}

    monkeypatch.setattr(hub, "_load_auction_state", load_state)
    notification = json.dumps(
        {
            "room_id": str(room_id),
            "auction_id": str(auction_id),
            "auction_revision": 1,
            "first_action_sequence": 1,
            "last_action_sequence": 1,
            "namespace": "auction",
        }
    )

    await hub.forward_notification(notification)
    await hub.forward_notification(notification)

    assert len(socket.events) == 1
    event = socket.events[0]
    assert event["event_type"] == "auction.update"
    assert event["timestamp"].endswith("Z")
    assert event["room_revision"] == 12
    assert event["auction_revision"] == 1
    assert event["payload"]["changes"][0]["type"] == "auction.lot_opened"
    assert "must-not-be-broadcast" not in json.dumps(event)
    assert unrelated_socket.events == []


def _snapshot_dump(mode: str, auction_id) -> dict:
    assert mode == "json"
    return {
        "auction_id": str(auction_id),
        "auction_revision": 1,
        "last_action_sequence": 1,
    }
