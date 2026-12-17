# Football Monitor Solution Worksheet

## Business problem

Finding a selected league's matches and manually checking teams, scores, match
status, and large winning margins takes time. This script retrieves ESPN
scoreboard events, filters them using local configuration, highlights qualifying
finished wins, and produces text, CSV, and HTML reports.

## Users

The intended user is someone who runs the script and wants a filtered football
score report, such as a supporter or person reviewing match results. The code
does not define roles, accounts, or permissions.

## Inputs

- `football_monitor/config.json` supplies the league, team/status filters,
  output path, big-win threshold, and optional date.
- The ESPN API supplies event data. The script reads the first competition's
  home and away competitors, display names, scores, and event state.
- The script does not prompt for input interactively.

## Outputs

- **Console:** Each matching score and its readable status, an optional
  `*** BIG WIN ***` marker, and the report file paths. Errors are printed to
  standard error.
- **Text report:** The configured output path, containing a header with the
  league, team filter, status filter, and match count, followed by match lines.
- **CSV report:** A sibling file with the same base name and `.csv` extension.
  Columns are `home_team`, `home_score`, `away_team`, `away_score`, `status`,
  and `big_win`.
- **HTML report:** `football_monitor/football_report.html`, showing the league,
  date and filters, summary counts, and a match table with highlighted big wins.
- **Log:** `football_monitor/automation.log`, with timestamped INFO and ERROR
  messages.

Relative text/CSV paths are resolved from the directory containing
`config.json`; the HTML report is always written there. An absolute
`output_file` path is used as provided. Existing report files with the same
names are overwritten.

## Business rules

### Team filter

`team_filter` is optional. An empty value includes every event. Otherwise, the
script checks whether the filter text appears in either team's name, without
case sensitivity. It uses each team's ESPN `displayName`.

### Status filter

`status_filter` accepts `all`, `completed`, `scheduled`, or `live`, ignoring
letter case and surrounding whitespace. ESPN states map as follows:

| ESPN state | Script status |
| --- | --- |
| `pre` | `Scheduled` |
| `in` | `Live` |
| `post` | `Final` |
| Any other or missing state | `Unknown` |

`completed` selects `Final`; events with an unrecognized state are included
only when the filter is `all`.

### Big-win margin

`big_win_margin` must be a non-negative integer. A match is marked as a big win
only when its status is `Final`, both scores can be converted to integers, and
the absolute score difference is greater than or equal to the configured
margin. The code compares the difference regardless of which team won.

### Date

`date` may be an empty string or a real calendar date written as eight digits
in `YYYYMMDD` format. A non-empty date is sent to ESPN as the `dates` query
parameter and is recorded in the log. An empty date does not add a query
parameter.

## API used

The script sends an HTTP GET request to ESPN's soccer scoreboard endpoint:

```text
https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard
```

When a date is configured, it adds `?dates={date}`. The request uses the
`requests` package with a 10-second timeout. The response is expected to be a
JSON object containing an `events` list. No API key or authentication is
configured in the code.

## Configuration settings

The current `config.json` contains these values:

| Key | Current value | Code behavior |
| --- | --- | --- |
| `league` | `"sco.1"` | Required non-empty string containing letters, digits, `.`, `_`, or `-`; inserted into the ESPN endpoint. |
| `team_filter` | `""` | Optional case-insensitive partial match against either team name. |
| `output_file` | `"football_report.txt"` | Required non-empty path for the text report. |
| `status_filter` | `"all"` | Selects all statuses or one of `completed`, `scheduled`, or `live`. Defaults to `all` if omitted. |
| `big_win_margin` | `3` | Required to be a non-negative integer if specified; defaults to `3` if omitted. |
| `date` | `"20261213"` | Empty or a valid `YYYYMMDD` date; defaults to empty if omitted. |

## Risks

- The script depends on ESPN availability and on the response continuing to
  contain the expected scoreboard fields. Request, HTTP, JSON, and invalid
  response failures stop the run; there is no retry logic.
- The league check validates its character format only. It does not confirm
  that ESPN recognizes the league code.
- Unexpected or missing event fields may produce `Unknown` status or `N/A`
  team/score values. Only the first competition in an event is read.
- A configured output filename is reused on later runs, so a report can be
  overwritten.
- A date is format- and calendar-validated, but the code does not interpret it
  in a local timezone or verify that ESPN has events for that date.

## Logging and testing support

Logging provides a record of the run and helps locate failures. INFO messages
record script start, selected league, selected date when present, number of
matches processed, and created text and HTML report paths. ERROR messages
record missing or unreadable configuration, invalid league/date, ESPN request
and response problems, and overall workflow failures. The log is written to
`football_monitor/automation.log`.

The test module mocks ESPN requests for its request/report test, so that test
does not require a live API. Other tests exercise team/status filtering,
big-win marking, date query construction, invalid-date handling, and HTML
report content and escaping. Run the tests from the project folder with:

```powershell
python -m pytest -v .\football_monitor\test_football_monitor.py
```
