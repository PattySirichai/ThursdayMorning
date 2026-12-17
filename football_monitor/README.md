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
| `league` | `"sco.1"` | ESPN soccer league code used in the scoreboard URL. It must contain only letters, numbers, periods, underscores, or hyphens. |
| `team_filter` | `""` | Optional case-insensitive partial team-name filter. An empty string includes all teams. |
| `output_file` | `"football_report.txt"` | Text report path. Relative paths are resolved from the folder containing `config.json`. |
| `status_filter` | `"all"` | Match status filter: `all`, `completed`, `scheduled`, or `live` (case-insensitive). |
| `big_win_margin` | `3` | Non-negative integer goal difference at which a finished match is marked as a big win. |
| `date` | `"20261213"` | Empty string requests the default scoreboard; otherwise, use a real date in `YYYYMMDD` format. This is sent as ESPN's `dates` query parameter. |

## Dependencies

- Python 3
- `requests`
- `pytest` to run the tests

## Inputs

- Settings in `football_monitor/config.json`.
- Scoreboard JSON from ESPN at
  `https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard`.
- If `date` is non-empty, the request includes `?dates={date}`.

The HTTP request timeout is 10 seconds. The script extracts the home and away
team display names, their scores, and the ESPN event state.

## Outputs

- **Text report:** The configured `output_file`, containing a summary header
  (league, filters, and match count) followed by the matching score lines and
  statuses. Missing team names or scores display as `N/A`.
- **CSV report:** A sibling file with the same base name and `.csv` extension.
  It contains `home_team`, `home_score`, `away_team`, `away_score`, `status`,
  and `big_win` columns.
- **HTML report:** `football_monitor\football_report.html`, with league, date,
  active filters, match totals, and a table. Big-win rows are highlighted.
- **Log:** `football_monitor/automation.log`, containing timestamped progress
  and error messages.

The text and CSV paths are created as needed. A configured absolute
`output_file` path is used as-is. The HTML report is always written beside
`config.json`.

## Logging

Logs use the format `timestamp | level | message`.

- **INFO** records normal progress: script start, selected league, selected
  date when present, number of matches processed, created text report path,
  and HTML report path.
- **ERROR** records detected problems such as missing/unreadable config,
  invalid league or date, ESPN request/HTTP/JSON failures, invalid scoreboard
  data, and overall workflow failures.

## Common errors and fixes

| Error or symptom | Cause | Fix |
| --- | --- | --- |
| Configuration file not found | `config.json` is missing from `football_monitor`. | Create or restore `football_monitor\config.json`. |
| Could not read configuration file | The file cannot be opened or is not valid JSON. | Check file permissions and correct its JSON syntax. |
| The configured league is invalid | `league` is empty or contains unsupported characters. | Set `league` to a non-empty ESPN soccer league code containing letters, digits, `.`, `_`, or `-`. |
| Invalid date / date format error | `date` is not empty and is not a real `YYYYMMDD` date. | Use eight digits for a valid calendar date, such as `20261213`, or set it to `""`. |
| Invalid `status_filter` | The value is not one of the supported statuses. | Set it to `all`, `completed`, `scheduled`, or `live`. |
| ESPN request failed | A network error, timeout, or unsuccessful HTTP status occurred. | Check the internet connection and league value, then try again. |
| ESPN returned invalid JSON or scoreboard response | ESPN's response could not be decoded or did not contain an `events` list. | Retry later; the script expects the ESPN scoreboard response structure. |
| Could not save reports | The output location cannot be created or written. | Check the path and folder permissions, and ensure the destination is writable. |

## Known limitations

- The script depends on the public ESPN scoreboard API and does not retry failed
  requests.
- Only events with ESPN's `pre`, `in`, and `post` state values map to
  `Scheduled`, `Live`, and `Final`. Other state values become `Unknown`.
- It reads the first competition in each event and uses competitor `team.displayName`
  and integer-convertible scores. Missing values appear as `N/A`.
- Big-win marking applies only to finished matches with both scores available.
- The script does not check whether a syntactically valid league code exists
  before requesting it from ESPN.

## Testing

Run the offline tests from the project folder:

```powershell
python -m pytest -v .\football_monitor\test_football_monitor.py
```

The tests mock the ESPN request; they do not need a live API response.

## Support and ownership

The code does not specify a support contact or named owner. For troubleshooting,
review `football_monitor\automation.log` and the configuration values. Changes
to the script should be tested with the pytest command above.
