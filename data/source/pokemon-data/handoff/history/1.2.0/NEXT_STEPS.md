# Next steps (after 1.2.0)
1. `python3 scripts/validate.py`, then KNOWN_ISSUES.md. CHANGELOG.md says what changed.
2. In a browser or in game (Recruit > Recruit Pokemon > Roster Info), export or screenshot the official eligible list. Check the `unverified` rows first, then Kingambit, Vivillon and the 12 unchecked Megas. Put results in scripts/manual/md_verification.json.
3. After the Atlanta Regional (16-17 Jan 2027), check its regulation and add official-event M-D data as a new, separate block.
4. Refresh md_online_stats (edit scripts/manual/md_online.py, update dates). Ask MunchStats/Limitless about an export and terms; full per-Pokemon data would suit percentiles better than page rows.
5. Confirm the Las Vegas regulation conflict. Fill Worlds placements 4-8.
6. Ask the user: how to treat Pokemon with no usage data; draft by species or form; may online data drive valuation?
7. Before 2027-03-03 check for the next regulation set.
After any change: edit scripts, not JSON; bump VERSION; append to version_history.json; run scripts/reproduce.sh.
