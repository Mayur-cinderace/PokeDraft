# Changelog
## 1.3.2 (2026-12-23)
- eligibility.json: user_roster_listed updated from the re-sent rows. No confidence changes.
## 1.3.1 (2026-12-23)
- eligibility.json: new field user_roster_listed (user-supplied names; source method unconfirmed). No confidence, verification or status changes.
- 1.3.0 documents kept in handoff/history/1.3.0/.
## 1.3.0 (2026-12-23)
- eligibility.json: new evidence from official-page search excerpts and the full official item list. Confidence: confirmed 138 -> 241, inferred 72 -> 139, unverified 172 -> 2. No entries added or removed. New fields third_party_roster_listed, form_note.
- floette-eternal is now inferred (the official excerpt names the species only).
- New: competitive/eligible_items.json (official, 178 items).
- Sources added; version_history.json records the 1.2.0 file versions. 1.2.0 documents kept in handoff/history/1.2.0/.
- Statistics, reference data and learnsets: values unchanged.
## 1.2.0 (2026-12-23)
- eligibility.json: added `confidence` and `bulbapedia_listed`; new Mega entries were checked against the official notice (no verification values changed); greninja-battle-bond showdown_tier null -> DOU. No entries added or removed.
- New: competitive/md_online_stats.json (online M-D only), metadata/md_eligibility_review.csv, artwork_gaps.json, mega_ability_review.json.
- championship_results.json: tied rows in the derived top-8 list are now in a fixed order. Values unchanged.
- build.py: reproduces manual patches (sources, file versions, eligibility metadata); maps Greninja-Bond; records Greninja as explained.
- New: scripts/reproduce.sh, scripts/manual data files; validate.py checks extended.
- reference/*.json, tournament_usage.json, win_rates.json, champions_move_overrides.json: byte-identical to 1.1.0.
- champions_learnsets.json: regenerated; records and metadata values unchanged.
## 1.1.0 and earlier
Documents and metadata as released are in handoff/history/1.1.0/.
