# Progress report 1.3.0 (2026-12-23)
| Task | Status |
|---|---|
| 1 Eligibility | Much improved, still not complete: 241 confirmed, 139 inferred, 2 unverified |
| 2 M-D statistics | Searched again: no official-event data found. Online third-party data unchanged (still partial) |
| 3 Mega abilities, artwork | Rechecked against latest upstream: 5 and 49 gaps remain |
| 4 Greninja | Resolved (official page lists Greninja and Greninja (Battle Bond) separately) |
| 5 Reproducibility | scripts/reproduce.sh run on 1.2.0 and 1.3.0 |
| 6 Attribution, history | Preserved |
| 7 Handoff | Updated |

The earlier report follows.

# Progress report 1.2.0 (2026-12-23)
| Task | Status |
|---|---|
| 1 Eligibility | Partial: classified and cross-checked; official list still not retrieved |
| 2 M-D statistics | Partial: online third-party only; no official-event data |
| 3 Mega abilities, artwork | Checked and documented; gaps remain upstream |
| 4 Greninja | Resolved |
| 5 Reproducibility | Fixed; see scripts/reproduce.sh |
| 6 Attribution, history | Preserved (handoff/history/1.1.0) |
| 7 Handoff | Updated |

The 1.1.0 report follows.

# Progress report (2026-12-23)
## Completed
- Reference data built from PokéAPI: 1579 forms of 1025 species ({'species_default': 1025, 'mega': 97, 'gigantamax': 34, 'alternate_form': 187, 'cosmetic_form': 236}).
- Champions M-D eligibility list: 382 forms, 254 species, 88 Megas (partly verified, see issues).
- Champions learnsets and move overrides.
- Scripts, documentation, metadata. Cross-reference validation passed: True.

| File | Records |
|---|---|
| reference/abilities.json | 375 |
| reference/learnsets.json | 1317 |
| reference/mega_evolutions.json | 97 |
| reference/moves.json | 938 |
| reference/pokemon.json | 1579 |
| reference/types.json | 19 |
| competitive/champions_learnsets.json | 382 |
| competitive/champions_move_overrides.json | 231 |
| competitive/championship_results.json | 24 |
| competitive/eligibility.json | 382 |
| competitive/tournament_usage.json | 29 |
| competitive/win_rates.json | 14 |

Other files: README.md, metadata/(sources, dataset_versions, validation_report).json, handoff/*.md, scripts/(build.py, validate.py, load_showdown.js, package.json, manual/tournament_data.py).

## Partial
- Eligibility verification (only partly checked against official pages).
- Usage and win rates (one M-C event, top species only).
- Championship results (Las Vegas top 16; Worlds 2026 top 8, teams for top 3 only).

## Not started
- M-D tournament statistics, online ladder/tournament data, other 2027 regionals, Juniors/Seniors.
