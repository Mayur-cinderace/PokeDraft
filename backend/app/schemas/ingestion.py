from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class TypeIn(BaseModel):
    id: str
    pokeapi_id: int
    damage_multipliers: dict[str, float]


class AbilityIn(BaseModel):
    id: str
    pokeapi_id: int
    name: str | None = None
    generation: int
    is_main_series: bool
    short_effect: str | None = None


class MoveIn(BaseModel):
    id: str
    pokeapi_id: int
    name: str
    type: str | None = None
    damage_class: str
    power: int | None = None
    pp: int | None = None
    accuracy: int | None = None
    priority: int


class PokemonAbilitySlotIn(BaseModel):
    id: str
    slot: int
    is_hidden: bool


class BaseStatsIn(BaseModel):
    hp: int
    attack: int
    defense: int
    special_attack: int = Field(alias="special-attack")
    special_defense: int = Field(alias="special-defense")
    speed: int


class PokemonFormIn(BaseModel):
    id: str
    pokeapi_pokemon_id: int
    pokeapi_form_id: int
    species_id: str
    national_dex_number: int
    generation: int
    species_name: str
    display_name: str
    form_name: str | None = None
    category: str
    is_battle_only: bool
    is_legendary: bool
    is_mythical: bool
    types: list[str]
    abilities: list[PokemonAbilitySlotIn]
    abilities_status: str
    base_stats: BaseStatsIn
    official_artwork_url: str | None = None


class MegaEvolutionIn(BaseModel):
    pokemon_id: str
    base_pokemon_id: str
    base_link_source: str
    required_item: str | None = None
    required_move: str | None = None


class ChampionsLearnsetIn(BaseModel):
    pokemon_id: str
    showdown_move_ids: list[str] | None = None


class ChampionsMoveOverrideIn(BaseModel):
    showdown_move_id: str
    overrides: dict[str, Any]


class EligibilityIn(BaseModel):
    pokemon_id: str
    showdown_id: str | None = None
    status: str
    confidence: str
    verification: str
    source_id: str | None = None
    source_url: str | None = None
    showdown_tier: str | None = None
    restrictions: str | None = None


class ChampionshipResultIn(BaseModel):
    event_id: str
    placement: int
    player: str
    record: str | None = None
    team: list[str] | None = None
    team_status: str | None = None
    source_url: str | None = None
    country: str | None = None


class DatasetManifest(BaseModel):
    version: str
    retrieved_at: date
    source_checksum: str
    files: dict[str, str]
