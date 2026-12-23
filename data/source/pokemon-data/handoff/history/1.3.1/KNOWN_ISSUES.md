# Known issues (1.3.0, 2026-12-23)
## User-supplied roster (1.3.1)
- 288 rows; does not raise confidence until the user confirms the names were read from the official page.
- Names with no dataset match: wishiwashi, rabsca (also plain "aegislash" is matched to the shield form). A second "gholdengo" may be a misread Squawkabilly (unproven).
- Green Plumage is absent from the corrected list; Mega forms are not in it.
## Eligibility: NOT fully verified
- 382 entries: 241 confirmed, 139 inferred, 2 unverified (metadata/md_eligibility_review.csv).
- The official page renders empty when fetched. Confirmation comes from excerpts returned by web search, not a complete copy. The excerpts were read and transcribed by hand (scripts/manual/md_official_1_3_0.py); spot-check them in a browser.
- Base forms without an excerpt are "inferred" from a fan site claiming to transcribe the official roster (pokemonchampionsmd.online, 288 forms). Its match with this dataset was judged by reading, not by a script. It may share sources with other community lists.
- All 88 eligible Megas have their stone on the official item list. Announced ones are confirmed; the rest are inferred, since a stone does not by itself prove the Mega is allowed.
- unverified: squawkabilly-blue-plumage and -white-plumage. The official page has two Squawkabilly rows without colour names; the fan site shows Green and Yellow.
- Not on the fan site: castform weather forms and aegislash-blade (battle-only). With the two plumages these explain 294 dataset non-Mega entries versus its 288.
- Bulbapedia's 295 count is still unreconciled.
- floette-eternal and entries with form_note: the exact form is not established by the official excerpt. Vivillon patterns are not modelled.
- The 1.1.0 "official_list_excerpt" values were kept and not re-checked individually.
## Statistics
- No official M-D statistics were found. md_online_stats.json is ONLINE, third-party, partial (only visible rows).
- Pikalytics and MunchStats differ in sample and method; never merge or average them. Pikalytics' win-rate basis is unclear. MunchStats Top-16 figures exist for 20 Pokemon only, win rates for 30.
- Searched again for 1.3.0: more third-party pages exist (e.g. Pokemon Zone M-D tier list, ShowdownTier, champteams.gg); not ingested, terms and methods not reviewed. No official-event M-D results found.
- "basculegion" is mapped to basculegion-male (source gives no sex). Rillaboom and others include no confidence intervals.
- tournament_usage.json and win_rates.json are still Regulation M-C.
- Conflict: Bulbapedia's Las Vegas event page says M-D; Victory Road, Pokemon Zone and MetaVGC say M-C. Kept as M-C. Settle with an official source.
- M-C sources disagree by 1-2 teams (Rillaboom 448/450, Sneasler 405/406, Incineroar 343/342, Kingambit 298/299).
## Reference data
- 5 Megas without abilities (darkrai, zygarde, magearna, magearna-original, zeraora). Showdown values are placeholders for "Future" entries; recorded in metadata/mega_ability_review.json, not applied. None is M-D eligible.
- 49 forms lack official artwork in the pinned sprites repo; 1 non-official fallback found (metadata/artwork_gaps.json).
- moves.json holds mainline values; apply Champions overrides. Champions ability text changes are not captured.
## Resolved
- Greninja: modelling difference, not a data error. Base Greninja keeps Torrent/Protean; Battle Bond is greninja-battle-bond (official M-D entry, ability cannot be changed).
## Rights
- Check PokeAPI, Showdown and aggregator terms before redistribution (not reviewed). Pokemon IP belongs to its owners.
