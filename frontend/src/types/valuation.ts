import type { PokemonType } from "../design-system/types";

export interface ValuationVersionInfo {
  id: number;
  dataset_version_id: number;
  ruleset: string;
  formula_version: string;
  config: {
    selected_source?: {
      source_id: string;
      grouping: string;
      period_label: string;
    } | null;
  };
  is_active: boolean;
  created_at: string;
  valued_count: number;
  insufficient_data_count: number;
}

export interface PokemonValuationItem {
  pokemon_id: string;
  display_name: string;
  national_dex_number: number;
  category: string;
  types: PokemonType[];
  official_artwork_url: string | null;
  eligibility_confidence: string;
  status: "valued" | "insufficient_data" | string;
  score: string | null;
  percentile: string | null;
  base_bid: number | null;
  data_coverage: {
    available_count: number;
    total_count: number;
    available_metrics: string[];
  };
}

export interface ValuationListResponse {
  items: PokemonValuationItem[];
  total: number;
  page: number;
  page_size: number;
}
