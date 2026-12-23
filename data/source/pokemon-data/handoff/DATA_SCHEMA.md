# Data schema

## Added in 1.3.0
- eligibility records: `verification` may be `official_roster_excerpt` or `third_party_roster_transcription`; `third_party_roster_listed` (bool, null for Megas); `form_note` (optional).
- competitive/eligible_items.json: records `{name}`, official M-D held items.
Most files are `{"meta":{dataset_version, retrieved, ...},"records":[...]}`. `validation_report.json` is a plain object.
The join key is `pokemon_id` (= `reference/pokemon.json` `id`, the PokéAPI form identifier, e.g. `charizard-mega-y`, `basculegion-male`). `null` means unavailable, never zero.

## reference
- **pokemon.json** (one per form): `id` str PK; `pokeapi_pokemon_id`, `pokeapi_form_id` int; `species_id` str (species slug); `national_dex_number`, `generation` int; `species_name`, `display_name` str; `form_name` str|null; `category` = species_default|alternate_form|cosmetic_form|mega|gigantamax; `is_battle_only`, `is_legendary`, `is_mythical` bool; `types` str[]; `abilities` [{id, slot int, is_hidden bool}]; `abilities_status` available|unavailable; `base_stats` {hp, attack, defense, special-attack, special-defense, speed}; `official_artwork_url` str|null. Cosmetic forms share a `pokeapi_pokemon_id`.
- **abilities.json**: id, pokeapi_id, name|null, generation, is_main_series, short_effect|null
- **moves.json**: id, pokeapi_id, name, type, damage_class, power|null, pp|null, accuracy|null, priority, generation (mainline values)
- **types.json**: id, pokeapi_id, damage_multipliers {defending type: 0, 0.5, 1 or 2}
- **mega_evolutions.json**: pokemon_id, base_pokemon_id, base_link_source, required_item|null, required_move|null, types, abilities, base_stats, champions_eligible_md
- **learnsets.json**: pokeapi_pokemon_id (join to pokemon.json), move_ids[]

## competitive
- **eligibility.json**: meta.ruleset {regulation_set, starts_utc, ends_utc, official_url}; records: pokemon_id, showdown_id, national_dex_number, status "eligible", verification = officially_announced|official_list_excerpt|official_item_list_inferred|third_party_list|simulator_only, restrictions str (optional), showdown_tier
- **champions_learnsets.json**: pokemon_id, showdown_move_ids[]|null, learnset_from_showdown_id. Showdown ids drop hyphens: match `moves.id` with hyphens removed.
- **champions_move_overrides.json**: showdown_move_id, overrides {basePower, pp, accuracy, type, category, priority, isNonstandard} (changed keys only; isNonstandard "Past" = not in Champions)
- **tournament_usage.json**: event_id, source_url, grouping (species_including_mega | mega_separate), pokemon_id, team_count, usage_pct, day2_pct, day2_count, top_cut_pct, top_cut_count. Never sum across groupings.
- **win_rates.json**: event_id, source_url, grouping, pokemon_id, win_rate_pct, sample_teams, match_count|null
- **championship_results.json**: meta.events [{id, name, dates, regulation_set, division, players}], derived_vegas_top8_representation; records: event_id, placement, player, record|null, team str[]|null, team_status, source_url, country (Worlds only)

## metadata
sources.json: id, name, url, used_for, reliability, retrieved, commit|null. dataset_versions.json: file, version, records. validation_report.json: passed, reference_errors, unmatched_showdown_eligible, record_counts, coverage, source_conflicts.

## Example
```json
{"pokemon_id":"heatran","showdown_id":"heatran","national_dex_number":485,"status":"eligible","verification":"officially_announced","showdown_tier":"DOU"}
```

## Added in 1.2.0
- eligibility.json records: `confidence` confirmed|inferred|unverified; `bulbapedia_listed` true|false|null (null = not checked).
- competitive/md_online_stats.json: source_id, source_url, pokemon_id, usage_pct, win_rate_pct|null, win_rate_games|null, top16_usage_pct|null (share of Top-16 teams containing it, not a conversion rate). One row per source and Pokemon; filter by source_id. Mega forms separate.
