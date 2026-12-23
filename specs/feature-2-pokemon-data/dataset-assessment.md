# Feature 2 — Dataset Assessment (`pokemon-data` v1.3.2)

**Dataset Inspected:** `data/source/pokemon-data/` (v1.3.2, retrieved `2026-12-23`)  
**Files Inspected:** `README.md`, `handoff/DATA_SCHEMA.md`, `handoff/KNOWN_ISSUES.md`, `handoff/PROGRESS_REPORT.md`, `metadata/validation_report.json`, `metadata/mega_ability_review.json`

---

## 1. Record Counts & Ingestion Disposition

| File | Record Count | Feature 2 Disposition | Notes |
|---|---:|---|---|
| `reference/pokemon.json` | 1,579 | **Imported** (`pokemon_forms`, `pokemon_types`, `pokemon_abilities`) | 1,025 `species_default`, 97 `mega`, 34 `gigantamax`, 187 `alternate_form`, 236 `cosmetic_form` |
| `reference/abilities.json` | 375 | **Imported** (`abilities`) | PokéAPI abilities |
| `reference/moves.json` | 938 | **Imported** (`moves`) | Mainline move values |
| `reference/types.json` | 19 | **Imported** (`types`) | Type effectiveness multipliers (`damage_multipliers`) |
| `reference/mega_evolutions.json` | 97 | **Imported** (`mega_evolutions`) | Mega Evolution links (`pokemon_id` -> `base_pokemon_id`) |
| `reference/learnsets.json` | 1,317 | **Deferred** (immutable source) | All-games mainline learnsets (1.8 MB); not needed for Champions M-D |
| `competitive/eligibility.json` | 382 | **Imported** (`pokemon_eligibility`) | 254 species, 88 Megas (Champions Regulation M-D) |
| `competitive/champions_learnsets.json` | 382 | **Imported** (`pokemon_champions_moves`) | Champions-specific move lists for eligible forms |
| `competitive/champions_move_overrides.json` | 231 | **Imported** (`moves.champions_overrides`) | Champions overrides (`isNonstandard: "Past"` = not in Champions) |
| `competitive/eligible_items.json` | 178 | **Deferred** (immutable source) | Official M-D held items; deferred to future battle/team-builder features |
| `competitive/md_online_stats.json` | 63 | **Imported** (`competitive_stats`) | Third-party M-D online stats (partial) |
| `competitive/tournament_usage.json` | 29 | **Imported** (`competitive_stats`) | Regulation M-C in-person event usage |
| `competitive/win_rates.json` | 14 | **Imported** (`competitive_stats`) | Regulation M-C in-person event win rates |
| `competitive/championship_results.json` | 24 | **Imported** (`championship_results`) | Las Vegas Top 16 + Worlds 2026 Top 8 |

---

## 2. Eligibility Confidence Breakdown

Out of **382** eligible entries in `competitive/eligibility.json` (distinct from the **1,579** total reference forms):
- **Confirmed:** `241` (from official announcements / official list excerpts)
- **Inferred:** `139` (base forms inferred from fan transcription `pokemonchampionsmd.online`; Megas inferred from official Mega Stone item presence)
- **Unverified:** `2` (`squawkabilly-blue-plumage`, `squawkabilly-white-plumage` — official page lists two Squawkabilly rows without color names)

---

## 3. Data Quality Findings, Gaps & Conflicts

1. **Artwork Gaps (`49` forms)**: `validation_report.json` lists 49 forms with `official_artwork_url: null`.
2. **Mega Abilities Missing (`5` Megas)**: `darkrai-mega`, `zygarde-mega`, `magearna-mega`, `magearna-original-mega`, `zeraora-mega` have no PokéAPI abilities; Showdown `"Future"` placeholders are intentionally **not** applied.
3. **Unreconciled Eligibility Lists**: Fan site (`288`) vs. dataset (`294`) vs. Bulbapedia (`295`) discrepancies are documented in `KNOWN_ISSUES.md`.
4. **Greninja Modelling**: Base `greninja` and `greninja-battle-bond` are modeled as separate forms, matching the official M-D page.

---

## 4. Competitive Statistics Limitations

- **No Official M-D Tournament Stats**: `tournament_usage.json` and `win_rates.json` are **Regulation M-C**, not M-D.
- **Partial Online M-D Data**: `md_online_stats.json` comes from Pikalytics and MunchStats (different samples/methods; **never merge or average**).
- **Grouping Rule**: `species_including_mega` vs. `mega_separate` **must never be summed across groupings**.
- **Null vs. Zero**: Missing statistics are `null`, never `0`.
