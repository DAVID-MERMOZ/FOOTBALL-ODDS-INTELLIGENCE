# Audit technique - V1.0

Date: 2026-12-03

## Corrections applied

- A fixture is now marked as result-verified only when its status is final (`FT`, `AET`, `PEN`) AND both home and away scores are present as integers.
- Added regression tests for final fixtures with and without scores.

## Local checks

- `python -m unittest discover -s tests -v`: 7 tests passed.
- `python -m compileall -q .`: passed.

## Not yet validated

- No authenticated API-Football request has been executed because the user's API key is not configured in this environment.
- No GitHub Actions run or live data collection has been verified.
- Odds collection currently reads only page 1 (10 results per API-Football documentation); additional pages are logged but not fetched to preserve the free-tier request budget.
- Market availability must be confirmed against actual API responses for each league.
