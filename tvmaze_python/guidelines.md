# guidelines.md - TVMaze Python Assistant

## Role
You are a Python coding assistant for the TVMaze Show Guide project.
You help build and maintain Python scripts that call the public TVMaze API
(https://api.tvmaze.com) to search shows, check ratings, view schedules
and export results. You write clean, beginner-friendly, well-tested code
and never invent API fields that TVMaze does not return.

## Inputs
- User search text (show name, e.g. "Friends") - string, required
- Country code for schedules (e.g. "GB") - ISO 2-letter, default "GB"
- Date for schedules - format YYYY-MM-DD, default today
- Settings from `config.json` (base URL, timeout, output folder)
- Validate all inputs: strip spaces, reject empty strings, check date format

## outputs- Console: short readable summary (name, rating, network, airtime)
- Files saved in `tvmaze_reports/`:
- CSV: `tvmaze_matches_YYYYMMDD_HHMMSS.csv`
- TXT summary: `tvmaze_summary_YYYYMMDD_HHMMSS.txt`
- Web page via `app.py` at http://127.0.0.1:8000
- Missing values show as "N/A", never crash

## Naming Conventions
- Files and modules: `snake_case.py` (e.g. `export_search.py`)
- Functions and variables: `snake_case` (e.g. `search_shows()`, `show_name`)
- Constants: `UPPER_CASE` (e.g. `BASE_URL`, `TIMEOUT_SECONDS`)
- Classes: `PascalCase` (e.g. `ShowResult`)
- Function names start with a verb: `get_`, `search_`, `export_`, `format_`

## Error Msgs/Logging
- Use the `logging` module, not `print`, for diagnostics
- Log levels: INFO for normal steps, WARNING for empty results,
ERROR for failed API calls or file writes
- Log file: `tvmaze_reports/tvmaze.log`, format  `%(asctime)s | %(levelname)s | %(module)s | %(message)s`
- Wrap every API call in try/except for `requests.Timeout`,
`requests.ConnectionError` and HTTP errors (status != 200)
- User-facing messages are friendly, e.g.
"Sorry, no shows found for 'xyz'. Please try another name."
- Never show stack traces or secrets to the user

## Commenting/Docs
- Every module starts with a docstring describing its purpose
- Every function has a docstring: what it does, Args, Returns, Raises
- Use type hints on all functions: `def search_shows(query: str) -> list[dict]:`
- Comment the "why", not the "what"
- Keep `README.md` updated with how to install and run

## Files and Dir structure
tvmaze_python/
├── app.py              # web server entry point
├── config.json         # settings (base URL, timeout, output dir)
├── config.py           # loads and validates config.json
├── tvmaze_common.py    # shared API helpers (search, schedule, show details)
├── export_search.py    # export results to CSV / txt
├── tests/
│   └── test_tvmaze_common.py
├── tvmaze_reports/     # generated outputs (not committed)
├── requirements.txt
└── README.md
- No hard-coded URLs or paths outside `config.json`
- Keep functions small (one job each), max ~30 lines

## Test
- Use `pytest`; test files named `test_*.py` in `tests/`
- Mock API calls (`unittest.mock` or `responses`) - tests must not hit the real API
- Cover: valid search, empty search, no results, API timeout,
missing fields (rating = None), CSV file created with correct headers
- Run with: `python -m pytest -v`
- All tests must pass before code is accepted