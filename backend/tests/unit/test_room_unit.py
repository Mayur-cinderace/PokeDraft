from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.schemas.room import (
    AddAiPlayerRequest,
    CreateRoomRequest,
    DisplayNameUpdateRequest,
    JoinRoomRequest,
    WebSocketAuthenticateMessage,
    WsTicketRequest,
)
from app.services.room import (
    DEFAULT_RECONNECT_GRACE_SECONDS,
    DEFAULT_WS_TICKET_TTL_SECONDS,
    RoomDomainError,
    RoomPlayerState,
    active_roster,
    allocate_join_order,
    allocate_lowest_slot,
    can_initialize,
    elect_host,
    fallback_display_name,
    generate_reconnect_token,
    generate_room_code,
    generate_websocket_ticket,
    get_display_name,
    grace_deadline,
    grace_expired,
    hash_secret,
    normalize_room_code,
    ticket_expiry,
    validate_ai_addition,
    validate_ai_removal,
    validate_host_state,
    validate_human_credentials,
    validate_initialized_roster_mutation,
    validate_join,
    validate_lobby_only_operation,
    validate_reconnect_deadline,
    validate_room_state_transition,
    validate_websocket_ticket,
    verify_secret_hash,
)


def test_room_code_generation_and_normalization() -> None:
    for _ in range(100):
        code = generate_room_code()
        assert len(code) == 6
        assert set(code) <= set("ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
        assert normalize_room_code(code.lower()) == code

    with pytest.raises(RoomDomainError):
        normalize_room_code("ABC-12")
    with pytest.raises(RoomDomainError):
        normalize_room_code("IO01XY")


def test_slot_and_join_order_allocation() -> None:
    assert allocate_lowest_slot([]) == 1
    assert allocate_lowest_slot([1, 2, 4]) == 3

    with pytest.raises(RoomDomainError):
        allocate_lowest_slot([1, 2, 3, 4, 5, 6, 7, 8])

    players = (
        RoomPlayerState(uuid4(), "human", "A", 1, 4, "connected"),
        RoomPlayerState(uuid4(), "ai", "AI", 2, 9, "connected"),
    )
    assert allocate_join_order(players) == 10
    assert allocate_join_order([]) == 1


def test_host_election_and_transfer_rules() -> None:
    human_1 = uuid4()
    human_2 = uuid4()
    ai_id = uuid4()
    human_a = RoomPlayerState(human_1, "human", "A", 3, 2, "reconnecting")
    human_b = RoomPlayerState(human_2, "human", "B", 1, 3, "connected")
    ai = RoomPlayerState(ai_id, "ai", "AI", 2, 1, "connected")

    assert elect_host((human_a, ai, human_b)) == human_b
    assert elect_host((human_a, ai)) is None
    assert validate_host_state(human_a.player_id, (human_a, ai)) is False

    host = RoomPlayerState(human_b.player_id, "human", "B", 1, 3, "connected", True)
    assert validate_host_state(host.player_id, (host, ai)) is True
    assert validate_host_state(None, (ai,)) is True


def test_active_roster_and_initialization() -> None:
    human_connected = RoomPlayerState(uuid4(), "human", "A", 1, 1, "connected")
    human_reconnecting = RoomPlayerState(
        uuid4(),
        "human",
        "B",
        2,
        2,
        "reconnecting",
    )
    ai = RoomPlayerState(uuid4(), "ai", "AI", 3, 3, "connected")
    left_ai = RoomPlayerState(uuid4(), "ai", "Old AI", 4, 4, "left")

    players = (human_connected, human_reconnecting, ai, left_ai)
    assert len(active_roster(players)) == 3
    assert can_initialize("lobby", players) is True
    assert can_initialize("lobby", (human_reconnecting, ai)) is False
    assert can_initialize("initialized", (human_connected, ai)) is False

    over_limit = tuple(
        RoomPlayerState(uuid4(), "ai", f"AI-{slot}", slot, slot, "connected")
        for slot in range(1, 10)
    )
    assert can_initialize("lobby", over_limit) is False


def test_lobby_and_initialized_state_validation() -> None:
    assert validate_room_state_transition("lobby", "initialize", "initialized") is True
    assert validate_room_state_transition("lobby", "close_last_human_leave", "closed") is True
    assert validate_room_state_transition("initialized", "human_departure", "initialized") is True
    assert validate_room_state_transition("closed", "initialize", "initialized") is False

    validate_lobby_only_operation("lobby", "add_ai")
    with pytest.raises(RoomDomainError):
        validate_lobby_only_operation("initialized", "add_ai")

    validate_join("lobby", 7)
    with pytest.raises(RoomDomainError):
        validate_join("lobby", 8)
    with pytest.raises(RoomDomainError):
        validate_join("initialized", 2)

    validate_initialized_roster_mutation("lobby")
    with pytest.raises(RoomDomainError):
        validate_initialized_roster_mutation("initialized")
    with pytest.raises(RoomDomainError):
        validate_initialized_roster_mutation("closed")


def test_ai_host_permission_validation() -> None:
    host_id = uuid4()
    other_id = uuid4()
    ai = RoomPlayerState(uuid4(), "ai", "AI", 1, 1, "connected")

    validate_ai_addition("lobby", 7, host_id, host_id)
    with pytest.raises(RoomDomainError):
        validate_ai_addition("lobby", 8, host_id, host_id)
    with pytest.raises(RoomDomainError):
        validate_ai_addition("lobby", 2, host_id, other_id)
    with pytest.raises(RoomDomainError):
        validate_ai_addition("initialized", 2, host_id, host_id)

    validate_ai_removal("lobby", ai, host_id, host_id)
    with pytest.raises(RoomDomainError):
        validate_ai_removal("initialized", ai, host_id, host_id)
    human = RoomPlayerState(other_id, "human", "Human", 2, 2, "connected")
    with pytest.raises(RoomDomainError):
        validate_ai_removal("lobby", human, host_id, host_id)


def test_reconnect_grace_and_ticket_validation() -> None:
    now = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
    deadline = grace_deadline(now)
    assert deadline == now + timedelta(seconds=DEFAULT_RECONNECT_GRACE_SECONDS)
    assert grace_expired(deadline, now) is False
    assert grace_expired(now - timedelta(seconds=1), now) is True
    validate_reconnect_deadline(deadline, now)
    with pytest.raises(RoomDomainError):
        validate_reconnect_deadline(now - timedelta(seconds=1), now)

    expires = ticket_expiry(now)
    assert expires == now + timedelta(seconds=DEFAULT_WS_TICKET_TTL_SECONDS)
    room_id = uuid4()
    player_id = uuid4()
    session_id = uuid4()
    validate_websocket_ticket(
        expires,
        None,
        room_id,
        room_id,
        player_id,
        player_id,
        session_id,
        session_id,
        now,
    )
    with pytest.raises(RoomDomainError):
        validate_websocket_ticket(
            expires,
            now,
            room_id,
            room_id,
            player_id,
            player_id,
            session_id,
            session_id,
            now,
        )
    with pytest.raises(RoomDomainError):
        validate_websocket_ticket(
            expires,
            None,
            room_id,
            uuid4(),
            player_id,
            player_id,
            session_id,
            session_id,
            now,
        )
    with pytest.raises(RoomDomainError):
        validate_websocket_ticket(
            expires,
            None,
            room_id,
            room_id,
            player_id,
            uuid4(),
            session_id,
            session_id,
            now,
        )
    with pytest.raises(RoomDomainError):
        validate_websocket_ticket(
            expires,
            None,
            room_id,
            room_id,
            player_id,
            player_id,
            session_id,
            uuid4(),
            now,
        )


def test_credentials_and_ticket_hash_helpers() -> None:
    credential = generate_reconnect_token()
    ticket = generate_websocket_ticket()
    assert credential
    assert ticket
    credential_hash = hash_secret(credential)
    ticket_hash = hash_secret(ticket)
    assert verify_secret_hash(credential, credential_hash) is True
    assert verify_secret_hash("wrong", credential_hash) is False
    assert verify_secret_hash(ticket, ticket_hash) is True

    player_id = uuid4()
    ai = RoomPlayerState(player_id, "ai", "AI", 1, 1, "connected")
    validate_human_credentials("ai", "connected", None)
    with pytest.raises(RoomDomainError):
        validate_human_credentials("ai", "connected", b"secret")
    validate_human_credentials("human", "connected", b"secret")
    validate_human_credentials("human", "reconnecting", b"secret")
    validate_human_credentials("human", "left", None)
    with pytest.raises(RoomDomainError):
        validate_human_credentials("human", "left", b"secret")
    assert ai.kind == "ai"
    assert ai.is_host is False


def test_display_name_and_schema_validation() -> None:
    player_id = UUID("12345678-1234-5678-1234-567812345678")
    assert fallback_display_name(player_id).startswith("Player-")
    assert get_display_name("  Trainer  ", player_id) == "Trainer"
    assert get_display_name("x" * 21, player_id).startswith("Player-")
    assert get_display_name(None, player_id).startswith("Player-")

    assert CreateRoomRequest(display_name="  Trainer  ").display_name == "Trainer"
    assert CreateRoomRequest(display_name="x" * 21).display_name is None
    assert CreateRoomRequest(display_name="Trainer\x00").display_name is None
    assert JoinRoomRequest(display_name=" ").display_name is None
    assert DisplayNameUpdateRequest(display_name="").display_name is None
    assert AddAiPlayerRequest(display_name="  AI Buddy ").display_name == "AI Buddy"

    session_id = uuid4()
    ticket_request = WsTicketRequest(connection_session_id=session_id)
    assert ticket_request.connection_session_id == session_id
    auth = WebSocketAuthenticateMessage(
        ticket="opaque",
        connection_session_id=session_id,
    )
    assert auth.type == "authenticate"

    with pytest.raises(ValidationError):
        WsTicketRequest(connection_session_id="not-a-uuid")
