# Player Value Browser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** A Streamlit page listing every Premier League player with a Transfermarkt value adjusted for their last 10 games.

**Architecture:** `player_data.py` fetches, caches, matches and calculates, with no Streamlit code. `app.py` only displays the table it returns.

**Tech Stack:** Python 3.14, Streamlit 1.69, pandas, numpy, requests, unittest.

**Spec:** `docs/superpowers/specs/2026-12-23-player-value-browser-design.md`

## Global Constraints

- No new dependencies. Tests use `unittest` (pytest is not installed).
- 10% per standard deviation, +/-25% cap, 270-minute minimum, 900 minutes for full weight.
- Transfermarkt calls 2 seconds apart, cached 24 hours. FPL cached 1 hour.
- `hello_app.py`, `test_api.py` and `pl_value_predictor2` stay untouched.
- The folder is not a git repository, so there are no commit steps.

## Review Focus

- API down with a saved file: use the file and show its date.
- API down with no saved file: a clear error, not a traceback.
- Twins and spelling variants: each player gets their own value or none.
- Early season or a tiny position group: no adjustment instead of a crash.
- Filters that match nobody: a message, not an error.

### Task 1: Data and calculation

**Files:** Create `player_data.py`, `requirements.txt`; test `test_player_data.py`

**Interfaces:** Produces `load_players() -> tuple[pd.DataFrame, dict[str, datetime]]`, `DataError`, `match_players(fpl, tm) -> dict[int, dict]`, `add_predictions(df) -> pd.DataFrame`, `cached(name, max_age, fetch) -> tuple[data, datetime]`

- [x] Write tests for matching, prediction and the cache fallback; run them and see them fail
- [x] Implement; run `python -m unittest -v`; all pass
- [x] Run against the live APIs and check the numbers against the design test

### Task 2: Page

**Files:** Create `app.py`; extend `test_player_data.py`

**Interfaces:** Consumes `load_players`, `DataError`

- [x] Write `AppTest` tests for filters, no results and the error message; see them fail
- [x] Implement; all tests pass
- [x] Drive the real app through the agent API; row selection is covered by a test instead, because the agent API cannot click table rows
