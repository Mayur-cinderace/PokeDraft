# Known issues
**Eligibility** (v1.1.0)
- The full official list was NOT retrieved; only search excerpts of it. See `verification` per entry: official_list_excerpt 107, official_item_list_inferred 68, third_party_list 172, officially_announced 31, simulator_only 4.
- official_item_list_inferred: the Mega Stone appears on the official item list, so Mega eligibility is inferred.
- simulator_only entries are battle-only forms (Aegislash Blade, Castform weather forms) not listed separately.
- Kingambit is absent from the retrieved Bulbapedia text; kept (Serebii lists it, and it has tournament use).
- Added greninja-battle-bond (official) and meowstic-female (Bulbapedia list).
- metadata/sources.json lists the official and third-party pages used. Unlisted cosmetic forms are unknown.
- The build.py changes have not been run; the 1.1.0 JSON was patched directly.

**Tournament data**
- Nothing from in-person Regulation M-D events. Usage and win rates come from ONE Regulation M-C event and cover only 14 species (15 rows with Megas separated). Unsuitable alone for percentile valuation.
- Hand-transcribed from search and fetch text; spot-check against source pages.
- Sources disagree: Rillaboom 448 vs 450 teams, Sneasler 405 vs 406, Incineroar 343 vs 342, Kingambit 298 vs 299. Pokémon Zone groups Megas with base species (Raichu 287) while VGC History separates them (Mega Raichu Y 253). Event had 984 players, 980 teams.
- Win-rate formula and match counts unknown.
- Team lists use base species; Mega use not recorded. Worlds teams for places 4-8 not collected; Juniors/Seniors excluded.

**Reference data**
- Abilities unavailable for darkrai-mega, zygarde-mega, magearna-mega, magearna-original-mega, zeraora-mega.
- 49 forms lack an artwork file. URLs point to PokéAPI's mirror, not a Pokémon Company server; checked for existence in the repo tree, not requested over HTTP.
- moves.json has mainline values; apply Champions overrides. Champions ability/effect text changes are not captured.
- PokéAPI REST and official Pokédex pages were not queried; the GitHub data repository was used.
- One types/abilities conflict between sources: Greninja (Showdown also lists Battle Bond).

**Rights**
- Check PokéAPI, Showdown and aggregator licences/terms before redistribution. Pokémon IP belongs to its owners.
