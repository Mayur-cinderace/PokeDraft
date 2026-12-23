# Project context
**PokéDraft** is a Pokémon auction drafting platform being built by the user. Stack: React, TypeScript, FastAPI, Python, PostgreSQL.

**Use of this data:** to be loaded into PostgreSQL by the application and to feed a percentile-based Pokémon valuation engine.

**Requirements the user set**
- Keep general reference data separate from Champions competitive data.
- PokéAPI does not establish Champions eligibility.
- Never fabricate statistics; mark unavailable data explicitly.
- Record ruleset and dates for eligibility; include source URLs, retrieval dates and versions.
- Consistent ids; distinguish species, forms and Megas; no duplicates.
- Scope of this work is data only: no application code, DB models, APIs or auction logic.
- Handoff must work from a different Claude account with no access to the original chat.

**Assumptions made (confirm with the user)**
- "Relevant ruleset" = Regulation Set M-D, the one live on the retrieval date.
- Masters Division only for tournament data.
- The valuation engine's formula is not yet specified in the request.
