from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

RoomStatus = Literal["lobby", "initialized", "closed"]
PlayerKind = Literal["human", "ai"]
PlayerPresence = Literal["connected", "reconnecting", "left"]


def normalize_display_name(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if "\x00" in normalized:
        return None
    return normalized or None


class CreateRoomRequest(BaseModel):
    display_name: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        normalized = normalize_display_name(value)
        if normalized is None or len(normalized) > 20:
            return None
        return normalized


class JoinRoomRequest(BaseModel):
    display_name: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        normalized = normalize_display_name(value)
        if normalized is None or len(normalized) > 20:
            return None
        return normalized


class ReconnectRoomRequest(BaseModel):
    pass


class RemoveAiPlayerRequest(BaseModel):
    player_id: UUID


class DisplayNameUpdateRequest(BaseModel):
    display_name: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        normalized = normalize_display_name(value)
        if normalized is None or len(normalized) > 20:
            return None
        return normalized


AiStrategyId = Literal["conservative", "aggressive", "balanced", "adaptive"]


class AddAiPlayerRequest(BaseModel):
    display_name: str | None = None
    strategy_id: AiStrategyId = "balanced"

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        normalized = normalize_display_name(value)
        if normalized is None or len(normalized) > 20:
            return None
        return normalized


class WsTicketRequest(BaseModel):
    connection_session_id: UUID


class RoomPlayerOut(BaseModel):
    player_id: UUID
    kind: PlayerKind
    display_name: str
    slot: int = Field(ge=1, le=8)
    join_order: int = Field(ge=1)
    presence: PlayerPresence
    is_host: bool
    ai_strategy: AiStrategyId | None = None


class RoomSnapshotOut(BaseModel):
    room_id: UUID
    code: str
    status: RoomStatus
    host_player_id: UUID | None
    room_revision: int = Field(ge=0)
    created_at: datetime
    initialized_at: datetime | None = None
    closed_at: datetime | None = None
    players: list[RoomPlayerOut]
    human_count: int = Field(ge=0, le=8)
    ai_count: int = Field(ge=0, le=8)


class LeaveRoomRequest(BaseModel):
    pass


class LeaveRoomResponse(RoomSnapshotOut):
    pass


class InitializeRoomRequest(BaseModel):
    pass


class InitializeRoomResponse(RoomSnapshotOut):
    pass


class CreateRoomResponse(BaseModel):
    room: RoomSnapshotOut
    player: RoomPlayerOut
    reconnect_token: str


class JoinRoomResponse(BaseModel):
    room: RoomSnapshotOut
    player: RoomPlayerOut
    reconnect_token: str


class ReconnectRoomResponse(BaseModel):
    room: RoomSnapshotOut
    player: RoomPlayerOut


class WsTicketResponse(BaseModel):
    ticket: str
    connection_session_id: UUID
    expires_at: datetime


class WebSocketAuthenticateMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["authenticate"] = "authenticate"
    ticket: str = Field(min_length=1, max_length=128)
    connection_session_id: UUID


class RoomErrorOut(BaseModel):
    code: str
    message: str
