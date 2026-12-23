# pokemon-data 1.1.0 (retrieved 2026-12-23)
Data for PokéDraft. **Start with `handoff/NEXT_STEPS.md`**, then `handoff/KNOWN_ISSUES.md`.

- `reference/`: general data (PokéAPI), including `learnsets.json` (all games)
- `competitive/`: Champions Regulation M-D eligibility, learnsets, move overrides, partial tournament data
- `metadata/`: sources, versions, validation report
- `handoff/`: context, progress, schema, sources, issues

Validate: `python3 scripts/validate.py`

Rebuild (needs git, Python 3.10+, Node 18+). From the repository root:

    git clone https://github.com/PokeAPI/pokeapi ../pokeapi
    git clone --filter=blob:none --no-checkout https://github.com/PokeAPI/sprites ../sprites
    git clone https://github.com/smogon/pokemon-showdown ../ps
    # to reproduce this release, `git checkout` the commits in metadata/dataset_versions.json
    (cd scripts && npm install)
    node scripts/load_showdown.js ../ps ../sd.json
    python3 scripts/build.py ../pokeapi ../sprites ../ps ../sd.json .

Tournament numbers live in `scripts/manual/tournament_data.py` (hand-transcribed).
Pokémon names and artwork belong to their rights holders. Unofficial fan project data.
