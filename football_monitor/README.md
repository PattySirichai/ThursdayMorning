# Football Monitor

## Purpose

`football_monitor.py` requests soccer scoreboard events from ESPN, filters them
by the configured team and match status, and prints matching scores. Finished
matches with a score difference greater than or equal to `big_win_margin` are
marked `*** BIG WIN ***`.

## How to run

From the project folder, run:

```powershell
python .\football_monitor\football_monitor.py
```

The script reads `football_monitor\config.json`. Reports and the log are written
under `football_monitor` when their configured paths are relative.

## Configuration settings

Edit `config.json` before running. The table shows the current example values
from the configuration file.

| Key | Example value | Meaning |
| --- | --- | --- |
| `leagues` | `["sco.1", "eng.1", "esp.1"]` | Non-empty list of ESPN soccer league codes. Each code may contain letters, numbers, periods, underscores, or hyphens. |
| `days_back` | `14` | Non-negative integer. Requests the inclusive range from this many days before the local current date through today. |
| `team_filter` | `""` | Optional case-insensitive partial team-name filter. An empty string includes all teams. |
| `output_file` | `"football_report.txt"` | Text report path. Relative paths are resolved from the folder containing `config.json`. |
| `status_filter` | `"all"` | Match status filter: `all`, `completed`, `scheduled`, or `live` (case-insensitive). |
| `big_win_margin` | `3` | Non-negative integer goal difference at which a finished match is marked as a big win. |

## Dependencies

- Python 3
- `requests`
- `pytest` to run the tests

## Inputs

- Settings in `football_monitor/config.json`.
- Scoreboard JSON from ESPN at
  `https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard`.
- For each configured league, the script requests each day in the configured
  window separately with `?dates=YYYYMMDD`, from the start date through today.
  A failed day is skipped with a warning.

The HTTP request timeout is 10 seconds. The script extracts the home and away
team display names, their scores, and the ESPN event state.

## Outputs

- **Text report:** The configured `output_file`, containing a summary header
  (leagues, date range, filters, and match count) followed by the matching
  league/date labels, score lines, and statuses. Missing values display as `N/A`.
- **CSV report:** A sibling file with the same base name and `.csv` extension.
  It contains `league`, `date`, `home_team`, `home_score`, `away_team`,
  `away_score`, `status`, and `big_win` columns. Text and CSV reports use the
  configured team and status filters.
- **HTML report:** `football_monitor\football_report.html`, with all successfully
  fetched matches embedded as JSON. It has team search, league and date
  dropdowns, status buttons, a big-wins-only checkbox, Reset, grouped score
  cards, and summary counts that update with the filters.
- **Log:** `football_monitor/automation.log`, containing timestamped progress
  and error messages.

The text and CSV paths are created as needed. A configured absolute
`output_file` path is used as-is. The HTML report is always written beside
`config.json`.

## Logging

Logs use the format `timestamp | level | message`.

- **INFO** records normal progress: script start, each selected league,
  total matches fetched per league, number of filtered matches processed, and
  created text and HTML report paths.
- **WARNING** records individual dates skipped after an ESPN request or response
  failure; the remaining dates are still requested.
- **ERROR** records detected problems such as missing/unreadable config,
  invalid league codes, and overall workflow failures. If every date fails for
  one league, the script proceeds to the next configured league.

## Common errors and fixes

| Error or symptom | Cause | Fix |
| --- | --- | --- |
| Configuration file not found | `config.json` is missing from `football_monitor`. | Create or restore `football_monitor\config.json`. |
| Could not read configuration file | The file cannot be opened or is not valid JSON. | Check file permissions and correct its JSON syntax. |
| Invalid leagues configuration | `leagues` is empty, is not a list, or contains an invalid code. | Supply a non-empty list of ESPN soccer league codes using letters, digits, `.`, `_`, or `-`. |
| Invalid `days_back` | The value is not a non-negative integer. | Set `days_back` to zero or a positive whole number. |
| Invalid `status_filter` | The value is not one of the supported statuses. | Set it to `all`, `completed`, `scheduled`, or `live`. |
| Skipped-date warning | A daily request had a network error, timeout, unsuccessful HTTP status, or invalid response. | The script continues with later dates. Check the warning; if all dates fail for every league, check connectivity and league codes. |
| ESPN returned invalid JSON or scoreboard response | ESPN's response could not be decoded or did not contain an `events` list. | Retry later; the script expects the ESPN scoreboard response structure. |
| Could not save reports | The output location cannot be created or written. | Check the path and folder permissions, and ensure the destination is writable. |

## Known limitations

- The script depends on the public ESPN scoreboard API and does not retry failed
  dates. It skips failed days and continues; it exits with an error if every
  date for every configured league fails.
- Only events with ESPN's `pre`, `in`, and `post` state values map to
  `Scheduled`, `Live`, and `Final`. Other state values become `Unknown`.
- It reads the first competition in each event and uses competitor `team.displayName`
  and integer-convertible scores. Missing values appear as `N/A`.
- Big-win marking applies only to finished matches with both scores available.
- The script does not check whether a syntactically valid league code exists
  before requesting it from ESPN. Each day is a separate sequential request,
  so larger date windows and league lists take longer to retrieve.

## Testing

Run the offline tests from the project folder:

```powershell
python -m pytest -v .\football_monitor\test_football_monitor.py
```

The tests mock the ESPN requests; they do not need live API responses. The
interactive HTML uses plain JavaScript and runs locally in a browser.

## Support and ownership

The code does not specify a support contact or named owner. For troubleshooting,
review `football_monitor\automation.log` and the configuration values. Changes
to the script should be tested with the pytest command above.

## Email Pass/Fail report (new)

After every run, `football_monitor.py` calls `send_report()` from `email_report.py`.

What it does:
1. Checks 4 results: API returned data, Report created, Team filter worked, Configuration loaded.
2. Appends the results with the run date/time to `test_results.txt`.
3. Sends an HTML email (table with green Pass / red Fail) through the local Outlook app.

Settings in `config.json`:

| Key | Example | Meaning |
| --- | --- | --- |
| `send_email` | `true` | Turn the email on or off |
| `email_to` | `app13@QAdelegate01007261.onmicrosoft.com` | Who receives the report |

Requirements:
- Outlook desktop must be installed and signed in.
- Install pywin32: `python -m pip install pywin32`

Run on its own (without fetching matches): `python football_monitor\email_report.py`

Common issues:

| Problem | Fix |
| --- | --- |
| No email sent, no error | `config.json` is invalid or `send_email` is false |
| "Report created" is Fail | Run `football_monitor.py` first (report must be under 5 minutes old) |
| `No module named win32com` | Run `python -m pip install pywin32` |

## Interactive results page (new)

`football_report.html` shows all matches for the `leagues` list over the last `days_back` days.
Open it in a browser to filter by team, league, date, status, or big wins only.

## Automated full test run (new)

`run_all_tests.py` runs every Part 6 test case automatically and emails one summary.

How it works:
1. Backs up `config.json`, then changes it for each test case.
2. Runs `football_monitor.py` for each case (no email per run).
3. Restores the original `config.json` at the end, even if a test fails.
4. Appends the results to `test_results.txt` and sends one summary email.

Test cases:

| Test case | Expected result |
| --- | --- |
| Scottish league (`sco.1`) | Only sco.1 matches |
| English league (`eng.1`) | Only eng.1 matches |
| Valid team (`Celtic`) | Only Celtic matches |
| Invalid team (`Zzzz FC`) | 0 matches, no crash |
| Missing config file | Error logged, exit code 1 |

Run: `python football_monitor\run_all_tests.py` (takes about 1 to 2 minutes)

Bug found by this test: the script returned exit code 0 when `config.json` was missing,
so a scheduler would think it succeeded. Fixed by using `raise SystemExit(main())`.

## Known limitations

- ESPN only returns one day per request, so a long `days_back` makes the run slower.
- The ESPN API is public and unofficial, so its format may change without notice.
- Email needs the Outlook desktop app signed in on the same machine (Windows only).
- Team filter is a simple text match, for example "City" matches several teams.
- Do not edit `config.json` while `run_all_tests.py` is running.