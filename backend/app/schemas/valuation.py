from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator


class BaseBidOverrideContract(BaseModel):
    """Integration contract for Feature 4+ room-scoped host base-bid overrides."""

    room_id: str
    pokemon_id: str
    calculated_base_bid: int | None = None
    override_base_bid: int = Field(ge=10, le=150)
    host_player_id: str
    reason: str | None = None

    @field_validator("override_base_bid")
    @classmethod
    def validate_multiple_of_five(cls, v: int) -> int:
        if v % 5 != 0:
            raise ValueError("override_base_bid must be a multiple of 5")
        return v


class ValuationVersionOut(BaseModel):
    id: int
    dataset_version_id: int
    ruleset: str
    formula_version: str
    config: dict[str, Any]
    is_active: bool
    created_at: datetime
    valued_count: int
    insufficient_data_count: int


class PokemonValuationOut(BaseModel):
    pokemon_id: str
    display_name: str
    national_dex_number: int
    category: str
    types: list[str]
    official_artwork_url: str | None = None
    eligibility_confidence: str
    status: str
    score: Decimal | None = None
    percentile: Decimal | None = None
    base_bid: int | None = None
    raw_metrics: dict[str, Any]
    normalized_metrics: dict[str, Any]
    effective_weights: dict[str, Any]
    data_coverage: dict[str, Any]
    source_provenance: dict[str, Any]


class ValuationListResponse(BaseModel):
    items: list[PokemonValuationOut]
    total: int
    page: int
    page_size: int
