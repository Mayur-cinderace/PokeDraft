from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

AuctionStatus = Literal[
    "ready",
    "running",
    "awaiting_players",
    "awaiting_ai",
    "completed",
    "incomplete",
]
ParticipationStatus = Literal["eligible", "departed", "complete"]
PlayerPresence = Literal["connected", "reconnecting", "left"]


class AuctionRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateAuctionRequest(AuctionRequestModel):
    pass


class StartAuctionRequest(AuctionRequestModel):
    expected_auction_revision: StrictInt = Field(ge=1)


class BidRequest(AuctionRequestModel):
    lot_id: UUID
    amount: StrictInt
    expected_auction_revision: StrictInt = Field(ge=1)


class PassRequest(AuctionRequestModel):
    lot_id: UUID
    expected_auction_revision: StrictInt = Field(ge=1)
    full: bool = False


class ValuationSnapshotOut(BaseModel):
    dataset_version_id: int
    valuation_version_id: int
    ruleset: str
    formula_version: str


class RosterEntryOut(BaseModel):
    pokemon_id: str
    display_name: str
    lot_id: UUID
    amount: int
    awarded_at: datetime


class AuctionParticipantOut(BaseModel):
    player_id: UUID
    kind: Literal["human", "ai"]
    display_name: str
    presence: PlayerPresence
    participation_status: ParticipationStatus
    starting_credits: int
    spent_credits: int
    reserved_credits: int
    available_credits: int
    max_bid: int = Field(ge=0, le=1000)
    roster_count: int
    roster: list[RosterEntryOut]
    ai_strategy: str | None = None


class CurrentLotOut(BaseModel):
    lot_id: UUID
    pokemon_id: str
    display_name: str
    attempt_no: int
    opening_bid: int
    current_high_bid: int | None
    leader_player_id: UUID | None
    minimum_next_bid: int
    deadline_at: datetime | None
    paused_remaining_ms: int | None
    accepted_bid_count: int


class PoolSummaryOut(BaseModel):
    total_count: int
    available_count: int
    sold_count: int
    exhausted_count: int
    retry_round: int


class AuctionSnapshotOut(BaseModel):
    auction_id: UUID
    room_id: UUID
    room_code: str
    status: AuctionStatus
    execution_phase: Literal["human", "ai"] = "human"
    auction_revision: int
    last_action_sequence: int
    valuation: ValuationSnapshotOut
    server_time: datetime
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    completion_reason: str | None
    participants: list[AuctionParticipantOut]
    current_lot: CurrentLotOut | None
    pool_summary: PoolSummaryOut


class AuctionActionReferenceOut(BaseModel):
    event_id: UUID
    action_sequence: int
    auction_revision: int


class BidResponseOut(BaseModel):
    accepted: Literal[True]
    action: AuctionActionReferenceOut
    snapshot: AuctionSnapshotOut


class PassResponseOut(BaseModel):
    accepted: Literal[True]
    action: AuctionActionReferenceOut
    snapshot: AuctionSnapshotOut


class AuctionErrorOut(BaseModel):
    code: str
    message: str
    current_auction_revision: int | None = None
    minimum_next_bid: int | None = None
    snapshot: AuctionSnapshotOut | None = None

    def to_body(self) -> dict:
        """Omit unset error fields, but never strip nulls inside the snapshot.

        Clients rely on keys such as ``current_high_bid`` being present and null.
        """
        body = self.model_dump(mode="json", exclude_none=True, exclude={"snapshot"})
        if self.snapshot is not None:
            body["snapshot"] = self.snapshot.model_dump(mode="json")
        return body


class AuctionHistoryItemOut(BaseModel):
    event_id: UUID
    action_sequence: int
    auction_revision: int
    type: str
    created_at: datetime
    actor_player_id: UUID | None = None
    lot_id: UUID | None = None
    amount: int | None = None
    details: dict


class AuctionHistoryOut(BaseModel):
    auction_id: UUID
    auction_revision: int
    last_action_sequence: int
    items: list[AuctionHistoryItemOut]
    next_after_sequence: int | None
