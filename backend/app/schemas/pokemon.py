from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DatasetVersionSummary(BaseModel):
    id: int
    version: str
    retrieved_at: date
    source_checksum: str
    pokemon_forms_count: int
    eligible_forms_count: int
    mega_evolutions_count: int


class EligibilityOut(BaseModel):
    ruleset: str
    status: str
    confidence: str
    verification: str
    source_id: str | None = None
    source_url: str | None = None
    showdown_id: str | None = None
    showdown_tier: str | None = None
    restrictions: str | None = None


class PokemonSummaryOut(BaseModel):
    id: str
    national_dex_number: int
    species_id: str
    species_name: str
    display_name: str
    form_name: str | None = None
    category: str
    types: list[str]
    official_artwork_url: str | None = None
    eligibility: EligibilityOut | None = None


class PokemonListResponse(BaseModel):
    items: list[PokemonSummaryOut]
    total: int
    page: int
    page_size: int


class AbilityOut(BaseModel):
    id: str
    name: str | None = None
    slot: int
    is_hidden: bool
    short_effect: str | None = None


class MoveOut(BaseModel):
    id: str
    name: str
    type_id: str | None = None
    damage_class: str
    power: int | None = None
    pp: int | None = None
    accuracy: int | None = None
    priority: int


class MegaLinkOut(BaseModel):
    pokemon_id: str
    display_name: str
    required_item: str | None = None
    required_move: str | None = None


class CompetitiveStatOut(BaseModel):
    ruleset: str
    source_id: str
    source_url: str | None = None
    grouping: str
    period_label: str
    usage_pct: Decimal | None = None
    win_rate_pct: Decimal | None = None
    top_cut_pct: Decimal | None = None
    championship_pct: Decimal | None = None
    sample_size: int | None = None


class BaseStatsOut(BaseModel):
    hp: int
    attack: int
    defense: int
    sp_attack: int
    sp_defense: int
    speed: int


class PokemonDetailOut(PokemonSummaryOut):
    generation: int
    is_battle_only: bool
    is_legendary: bool
    is_mythical: bool
    abilities_status: str
    base_stats: BaseStatsOut
    abilities: list[AbilityOut]
    champions_moves: list[MoveOut]
    base_pokemon: MegaLinkOut | None = None
    mega_forms: list[MegaLinkOut]
    competitive_stats: list[CompetitiveStatOut]
