import type { PokemonType } from "../design-system/types";

export interface DatasetVersionSummary {
  id: number;
  version: string;
  retrieved_at: string;
  source_checksum: string;
  pokemon_forms_count: number;
  eligible_forms_count: number;
  mega_evolutions_count: number;
}

export interface EligibilityInfo {
  ruleset: string;
  status: string;
  confidence: "confirmed" | "inferred" | "unverified" | string;
  verification: string;
  source_id: string | null;
  source_url: string | null;
  showdown_id: string | null;
  showdown_tier: string | null;
  restrictions: string | null;
}

export interface PokemonSummary {
  id: string;
  national_dex_number: number;
  species_id: string;
  species_name: string;
  display_name: string;
  form_name: string | null;
  category: string;
  types: PokemonType[];
  official_artwork_url: string | null;
  eligibility: EligibilityInfo | null;
}

export interface PokemonListResponse {
  items: PokemonSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface AbilityInfo {
  id: string;
  name: string | null;
  slot: number;
  is_hidden: boolean;
  short_effect: string | null;
}

export interface MoveInfo {
  id: string;
  name: string;
  type_id: PokemonType;
  damage_class: string;
  power: number | null;
  pp: number | null;
  accuracy: number | null;
  priority: number;
}

export interface MegaLinkInfo {
  pokemon_id: string;
  display_name: string;
  required_item: string | null;
  required_move: string | null;
}

export interface CompetitiveStatInfo {
  ruleset: string;
  source_id: string;
  source_url: string | null;
  grouping: string;
  period_label: string;
  usage_pct: string | null;
  win_rate_pct: string | null;
  top_cut_pct: string | null;
  championship_pct: string | null;
  sample_size: number | null;
}

export interface PokemonDetail extends PokemonSummary {
  generation: number;
  is_battle_only: boolean;
  is_legendary: boolean;
  is_mythical: boolean;
  abilities_status: string;
  base_stats: {
    hp: number;
    attack: number;
    defense: number;
    sp_attack: number;
    sp_defense: number;
    speed: number;
  };
  abilities: AbilityInfo[];
  champions_moves: MoveInfo[];
  base_pokemon: MegaLinkInfo | null;
  mega_forms: MegaLinkInfo[];
  competitive_stats: CompetitiveStatInfo[];
}

export interface PokemonQueryParams {
  search?: string;
  type?: string;
  category?: string;
  eligibleOnly?: boolean;
  confidence?: string;
  page?: number;
  pageSize?: number;
}
