# Next steps, in order
1. Run `python3 scripts/validate.py`, then read KNOWN_ISSUES.md.
2. **Finish verifying eligibility:** open the official Eligible Pokémon page (URL in metadata/sources.json) and check entries marked third_party_list or simulator_only. Then update scripts/manual/md_verification.json.
3. Check for Regulation M-D in-person events (none collected; Las Vegas and Worlds used earlier sets). Add them to scripts/manual/tournament_data.py.
4. Collect the full Las Vegas usage table and other 2027-season events under M-C. Look for an export or API and check its terms first.
5. Optionally add online M-D data (Limitless; Pokémon Zone showed 149 tournaments), labelled as online.
6. Fill Worlds placements 4-8 teams from the official page.
7. Verify the five Megas with no ability in PokéAPI, and artwork gaps (validation_report.json lists both).
8. Ask the user how percentiles should treat Pokémon with no usage data, and whether drafting is by species or form (Mega separate or not).
9. Before 2027-03-03, check for the next regulation set and rebuild.
