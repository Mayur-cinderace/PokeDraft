# Known issues (1.2.0, 2026-12-23)
## Eligibility: NOT fully verified
- 382 entries: 138 confirmed, 72 inferred, 172 unverified (metadata/md_eligibility_review.csv).
- The official full list is linked from https://news.pokemon-home.com/en/page/878.html but the list page itself was never retrieved (the fetch tool refused the link).
- "confirmed" entries marked official_list_excerpt rest on search excerpts gathered for 1.1.0 and not re-checked.
- Bulbapedia cross-check is community evidence only. Not listed there: kingambit (absent from two retrievals; Serebii and tournament data include it), castform weather forms and aegislash-blade (battle-only), vivillon-icy-snow (see next).
- Vivillon: the dataset's representative is vivillon-icy-snow, the cross-check maps to vivillon-meadow, and the official roster features High Plains. Patterns are not modelled individually.
- 12 Megas above dex 689 were not cross-checked (retrieved page was cut off).
- Bulbapedia's roster page gives 295 recruitable forms; the dataset has 294 non-Mega entries including battle-only forms. Unreconciled; cosmetic variants are the likely cause (not verified).
## Statistics
- No official M-D statistics were found. md_online_stats.json is ONLINE, third-party, partial (only visible rows).
- Pikalytics and MunchStats differ in sample and method; never merge or average them. Pikalytics' win-rate basis is unclear. MunchStats Top-16 figures exist for 20 Pokemon only, win rates for 30.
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
