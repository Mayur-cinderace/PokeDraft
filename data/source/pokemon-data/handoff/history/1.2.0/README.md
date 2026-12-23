# pokemon-data 1.2.0 (retrieved 2026-12-23)
Data for PokéDraft. **Start with `handoff/NEXT_STEPS.md`**, then `handoff/KNOWN_ISSUES.md`.

- `reference/`: general data (PokéAPI), including `learnsets.json` (all games)
- `competitive/`: Champions Regulation M-D eligibility, learnsets, move overrides, partial tournament data (M-C in-person; separate M-D online)
- `metadata/`: sources, versions, validation report
- `handoff/`: context, progress, schema, sources, issues

Validate: `python3 scripts/validate.py`

Rebuild and compare against this release (needs git, Python 3.10+, Node 18+, network). From the repository root:

    sh scripts/reproduce.sh /tmp/pd-build

Tournament numbers live in `scripts/manual/` (hand-transcribed: tournament_data.py, md_online.py, md_bulbapedia_list.py).
Pokémon names and artwork belong to their rights holders. Unofficial fan project data.
