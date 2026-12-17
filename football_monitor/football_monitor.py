"""Fetch football scores, apply configured filters, and write reports."""

import csv
from html import escape
import json
import logging
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from email_report import send_report

import requests


# Keep configuration, logs, and default report paths beside this script.
SCRIPT_DIRECTORY = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIRECTORY / "config.json"
LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SECONDS = 10
VALID_STATUS_FILTERS = {"all", "completed", "scheduled", "live"}


# Configure one file logger for normal progress and actionable errors.
def configure_logging() -> None:
    """Write automation messages to football_monitor/automation.log."""
    SCRIPT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    if LOGGER.handlers:
        return
    handler = logging.FileHandler(
        SCRIPT_DIRECTORY / "automation.log", encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False


# Read and check settings before making a request to ESPN.
def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Read the JSON configuration and validate required settings.

    Args:
        config_path: Location of the JSON configuration file.

    Returns:
        The validated configuration settings.

    Raises:
        ValueError: If the file is missing, invalid, or has invalid settings.
    """
    config_path = CONFIG_FILE if config_path is None else config_path
    try:
        with config_path.open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except FileNotFoundError as error:
        LOGGER.error("Missing config file: %s", config_path)
        raise ValueError(f"Configuration file not found: {config_path}") from error
    except (OSError, json.JSONDecodeError) as error:
        LOGGER.error("Could not read config file %s: %s", config_path, error)
        raise ValueError(f"Could not read configuration file: {error}") from error

    if not isinstance(config, dict):
        raise ValueError("Configuration must be a JSON object.")

    leagues = config.get("leagues")
    if not isinstance(leagues, list) or not leagues:
        LOGGER.error("The configured leagues value must be a non-empty list.")
        raise ValueError("'leagues' must be a non-empty list of league codes.")
    cleaned_leagues = []
    for league in leagues:
        if (
            not isinstance(league, str)
            or not league.strip()
            or not re.fullmatch(r"[A-Za-z0-9._-]+", league.strip())
        ):
            LOGGER.error("Bad league value in config: %r", league)
            raise ValueError("Each configured league must be a valid league code.")
        cleaned_leagues.append(league.strip())

    days_back = config.get("days_back", 14)
    if isinstance(days_back, bool) or not isinstance(days_back, int) or days_back < 0:
        raise ValueError("'days_back' must be a non-negative integer.")

    output_file = config.get("output_file")
    if not isinstance(output_file, str) or not output_file.strip():
        raise ValueError("'output_file' must be a non-empty path.")

    status_filter = config.get("status_filter", "all")
    if not isinstance(status_filter, str):
        raise ValueError("'status_filter' must be all, completed, scheduled, or live.")
    status_filter = status_filter.strip().casefold()
    if status_filter not in VALID_STATUS_FILTERS:
        raise ValueError("'status_filter' must be all, completed, scheduled, or live.")

    team_filter = config.get("team_filter", "")
    if not isinstance(team_filter, str):
        raise ValueError("'team_filter' must be text.")

    big_win_margin = config.get("big_win_margin", 3)
    if (
        isinstance(big_win_margin, bool)
        or not isinstance(big_win_margin, int)
        or big_win_margin < 0
    ):
        raise ValueError("'big_win_margin' must be a non-negative integer.")

    return {
        "leagues": cleaned_leagues,
        "days_back": days_back,
        "team_filter": team_filter.strip(),
        "output_file": output_file.strip(),
        "status_filter": status_filter,
        "big_win_margin": big_win_margin,
    }


# Calculate the inclusive YYYYMMDD range used for each league request.
def get_date_range(days_back: int) -> tuple[str, str]:
    """Return the requested start and end dates in ESPN's date format."""
    end_date = date.today()
    start_date = end_date - timedelta(days=days_back)
    return start_date.strftime("%Y%m%d"), end_date.strftime("%Y%m%d")


# Expand the inclusive start/end range into individual ESPN request dates.
def get_dates_in_range(days_back: int) -> list[str]:
    """Return one YYYYMMDD value for every date in the configured window."""
    start_text, end_text = get_date_range(days_back)
    start_date = datetime.strptime(start_text, "%Y%m%d").date()
    end_date = datetime.strptime(end_text, "%Y%m%d").date()
    number_of_days = (end_date - start_date).days
    return [
        (start_date + timedelta(days=offset)).strftime("%Y%m%d")
        for offset in range(number_of_days + 1)
    ]


# Request the selected league scoreboard and reject HTTP or JSON failures.
def fetch_events(league: str, selected_date: str) -> list[dict[str, Any]]:
    """Fetch ESPN scoreboard events for a league.

    Args:
        league: ESPN soccer league code.
        selected_date: One scoreboard date in YYYYMMDD format.

    Returns:
        Scoreboard event objects.

    Raises:
        requests.RequestException: If the request fails.
        ValueError: If ESPN returns an invalid JSON structure.
    """
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard"
    url = f"{url}?{urlencode({'dates': selected_date})}"
    response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError as error:
        raise ValueError("ESPN returned invalid JSON.") from error

    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise ValueError("ESPN returned an invalid scoreboard response.")
    return [event for event in events if isinstance(event, dict)]


# Continue a league's date loop when an individual ESPN request fails.
def fetch_events_for_dates(
    league: str, selected_dates: list[str]
) -> list[dict[str, Any]]:
    """Fetch a league's events one date at a time and warn for failed days."""
    events = []
    successful_dates = 0
    for selected_date in selected_dates:
        try:
            daily_events = fetch_events(league, selected_date)
        except (ValueError, requests.RequestException) as error:
            LOGGER.warning(
                "Skipping date %s for league %s after request failure: %s",
                selected_date,
                league,
                error,
            )
            continue
        successful_dates += 1
        events.extend(daily_events)

    LOGGER.info("Total matches for league %s: %s", league, len(events))
    if not successful_dates:
        raise ValueError(f"Every scoreboard date failed for league {league}.")
    return events


# Convert ESPN event data to clear team, score, and match-status values.
def get_event_status(event: dict[str, Any]) -> str:
    """Translate ESPN's event state into a readable match status."""
    status = event.get("status")
    status_type = status.get("type") if isinstance(status, dict) else None
    state = status_type.get("state") if isinstance(status_type, dict) else None
    return {"pre": "Scheduled", "in": "Live", "post": "Final"}.get(
        state, "Unknown"
    )


def parse_score(value: Any) -> int | None:
    """Return a numeric score when ESPN provides one."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_event_date(value: Any) -> str:
    """Return an event's calendar date, or Unknown date if it is unavailable."""
    if not isinstance(value, str) or not value.strip():
        return "Unknown date"
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return "Unknown date"


def get_match_record(event: dict[str, Any]) -> dict[str, Any]:
    """Extract both teams, scores, status, and big-win marker from an event."""
    competitions = event.get("competitions")
    competition = (
        competitions[0]
        if isinstance(competitions, list)
        and competitions
        and isinstance(competitions[0], dict)
        else {}
    )
    competitors = competition.get("competitors", [])
    home = next(
        (
            item
            for item in competitors
            if isinstance(item, dict) and item.get("homeAway") == "home"
        ),
        {},
    ) if isinstance(competitors, list) else {}
    away = next(
        (
            item
            for item in competitors
            if isinstance(item, dict) and item.get("homeAway") == "away"
        ),
        {},
    ) if isinstance(competitors, list) else {}

    def team_name(competitor: Any) -> str:
        team = competitor.get("team") if isinstance(competitor, dict) else None
        name = team.get("displayName") if isinstance(team, dict) else None
        return name.strip() if isinstance(name, str) and name.strip() else "N/A"

    status = get_event_status(event)
    home_score = parse_score(home.get("score")) if isinstance(home, dict) else None
    away_score = parse_score(away.get("score")) if isinstance(away, dict) else None
    return {
        "league": event.get("league", "N/A"),
        "date": get_event_date(event.get("date")),
        "home_team": team_name(home),
        "home_score": home_score,
        "away_team": team_name(away),
        "away_score": away_score,
        "status": status,
        "big_win": False,
    }


# Build all parsed match records and mark completed games that meet the margin.
def get_match_records(
    events: list[dict[str, Any]], big_win_margin: int
) -> list[dict[str, Any]]:
    """Extract match data and set the big-win flag on each finished match."""
    matches = [get_match_record(event) for event in events]
    for match in matches:
        home_score = match["home_score"]
        away_score = match["away_score"]
        match["big_win"] = (
            match["status"] == "Final"
            and home_score is not None
            and away_score is not None
            and abs(home_score - away_score) >= big_win_margin
        )
    return matches


# Apply the configured team and status filters to parsed match records.
def filter_match_records(
    matches: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return records that meet the configured team and status filters."""
    filtered_matches = []
    team_filter = config["team_filter"].casefold()
    requested_status = config["status_filter"]
    for match in matches:
        team_names = f"{match['home_team']} {match['away_team']}".casefold()
        if team_filter and team_filter not in team_names:
            continue
        if requested_status != "all":
            expected_status = {
                "completed": "Final",
                "scheduled": "Scheduled",
                "live": "Live",
            }[requested_status]
            if match["status"] != expected_status:
                continue
        filtered_matches.append(match)
    return filtered_matches


# Preserve the existing helper for tests and callers that pass raw API events.
def filter_matches(
    events: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """Parse raw events, flag big wins, and apply configured filters."""
    records = get_match_records(events, config["big_win_margin"])
    return filter_match_records(records, config)


# Embed every fetched match and add browser-side result controls.
def write_html_report(
    path: Path,
    matches: list[dict[str, Any]],
    config: dict[str, Any],
    date_range: str,
) -> None:
    """Write an interactive, self-contained match results page."""
    # Escape script-significant characters before embedding API data as JSON.
    matches_json = json.dumps(matches, ensure_ascii=True)
    matches_json = (
        matches_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    league_options = "\n".join(
        f'      <option value="{escape(league, quote=True)}">'
        f"{escape(league)}</option>"
        for league in config["leagues"]
    )
    report_lines = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        "  <title>Interactive Football Results</title>",
        "  <style>",
        "    body { max-width: 1100px; margin: 2rem auto; padding: 0 1rem; color: #202b36; font-family: Arial, sans-serif; }",
        "    h1, h2 { color: #173b2a; }",
        "    .controls, .summary { display: flex; flex-wrap: wrap; align-items: end; gap: 1rem; padding: 1rem; margin: 1rem 0; border: 1px solid #d5dfd8; border-radius: 8px; }",
        "    .controls { background: #f8faf8; }",
        "    label { display: flex; flex-direction: column; gap: 0.35rem; }",
        "    select, input, button { padding: 0.55rem; font: inherit; }",
        "    .check-label { flex-direction: row; align-items: center; }",
        "    .status-controls { display: flex; flex-wrap: wrap; gap: 0.35rem; }",
        "    button { cursor: pointer; border: 1px solid #87978b; border-radius: 5px; background: white; }",
        "    button.active { background: #235d38; color: white; }",
        "    .summary { background: #f2f7f3; }",
        "    .summary strong { display: block; font-size: 1.5rem; color: #173b2a; }",
        "    .date-group { margin: 1.5rem 0; }",
        "    .match-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 0.8rem; }",
        "    .match-card { padding: 1rem; border: 1px solid #d5dfd8; border-radius: 8px; background: white; }",
        "    .match-card.big-win { border-color: #54a66a; background: #e1f4e5; }",
        "    .league-name, .match-status { color: #53615a; font-size: 0.9rem; }",
        "    .score-line { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 0.6rem; margin: 0.7rem 0; font-weight: bold; }",
        "    .score-line span:last-child { text-align: right; }",
        "    .score { white-space: nowrap; font-size: 1.2rem; }",
        "    .badge { display: inline-block; margin-top: 0.3rem; border-radius: 4px; background: #237a3b; color: white; padding: 0.25rem 0.5rem; font-size: 0.75rem; font-weight: bold; }",
        "    #empty-results { padding: 1.5rem; text-align: center; color: #5b6570; }",
        "  </style>",
        "</head>",
        "<body>",
        "  <h1>Interactive Football Results</h1>",
        f"  <p>Leagues: {escape(', '.join(config['leagues']))} | Date range: {escape(date_range)}</p>",
        '  <section class="controls" aria-label="Match filters">',
        '    <label for="team-search">Search teams<input id="team-search" type="search" placeholder="Enter a team name"></label>',
        '    <label for="league-filter">League<select id="league-filter"><option value="">All leagues</option>',
        league_options,
        "    </select></label>",
        '    <label for="date-filter">Date<select id="date-filter"><option value="">All dates</option></select></label>',
        '    <div><span>Status</span><div class="status-controls" role="group" aria-label="Status filter">',
        '      <button type="button" class="status-button active" data-status="all" aria-pressed="true">All</button>',
        '      <button type="button" class="status-button" data-status="Live" aria-pressed="false">Live</button>',
        '      <button type="button" class="status-button" data-status="Final" aria-pressed="false">Final</button>',
        '      <button type="button" class="status-button" data-status="Scheduled" aria-pressed="false">Scheduled</button>',
        "    </div></div>",
        '    <label class="check-label"><input id="big-wins-only" type="checkbox"> Big wins only</label>',
        '    <button type="button" id="reset-filters">Reset</button>',
        "  </section>",
        '  <section class="summary" aria-label="Filtered match summary">',
        '    <div><strong id="summary-total">0</strong>Total matches</div>',
        '    <div><strong id="summary-finished">0</strong>Finished</div>',
        '    <div><strong id="summary-big-wins">0</strong>Big wins</div>',
        "  </section>",
        '  <main id="results" aria-live="polite"></main>',
        f'  <script id="match-data" type="application/json">{matches_json}</script>',
        "  <script>",
        "    const allMatches = JSON.parse(document.getElementById('match-data').textContent);",
        "    const teamSearch = document.getElementById('team-search');",
        "    const leagueFilter = document.getElementById('league-filter');",
        "    const dateFilter = document.getElementById('date-filter');",
        "    const bigWinsOnly = document.getElementById('big-wins-only');",
        "    const results = document.getElementById('results');",
        "    let selectedStatus = 'all';",
        "    const availableDates = [...new Set(allMatches.map(match => match.date))].sort().reverse();",
        "    availableDates.forEach(matchDate => {",
        "      const option = document.createElement('option');",
        "      option.value = matchDate;",
        "      option.textContent = matchDate;",
        "      dateFilter.appendChild(option);",
        "    });",
        "    function addTextElement(parent, tagName, className, text) {",
        "      const element = document.createElement(tagName);",
        "      if (className) element.className = className;",
        "      element.textContent = text;",
        "      parent.appendChild(element);",
        "      return element;",
        "    }",
        "    function renderMatches() {",
        "      const query = teamSearch.value.trim().toLowerCase();",
        "      const visibleMatches = allMatches.filter(match => {",
        "        const teamNames = `${match.home_team} ${match.away_team}`.toLowerCase();",
        "        return (!query || teamNames.includes(query))",
        "          && (!leagueFilter.value || match.league === leagueFilter.value)",
        "          && (!dateFilter.value || match.date === dateFilter.value)",
        "          && (selectedStatus === 'all' || match.status === selectedStatus)",
        "          && (!bigWinsOnly.checked || match.big_win);",
        "      });",
        "      document.getElementById('summary-total').textContent = visibleMatches.length;",
        "      document.getElementById('summary-finished').textContent = visibleMatches.filter(match => match.status === 'Final').length;",
        "      document.getElementById('summary-big-wins').textContent = visibleMatches.filter(match => match.big_win).length;",
        "      results.replaceChildren();",
        "      if (!visibleMatches.length) {",
        "        addTextElement(results, 'p', '', 'No matches match these filters.').id = 'empty-results';",
        "        return;",
        "      }",
        "      const groups = new Map();",
        "      visibleMatches.forEach(match => {",
        "        if (!groups.has(match.date)) groups.set(match.date, []);",
        "        groups.get(match.date).push(match);",
        "      });",
        "      [...groups.entries()].sort(([first], [second]) => second.localeCompare(first)).forEach(([matchDate, dateMatches]) => {",
        "        const group = document.createElement('section');",
        "        group.className = 'date-group';",
        "        addTextElement(group, 'h2', '', matchDate);",
        "        const cards = document.createElement('div');",
        "        cards.className = 'match-list';",
        "        dateMatches.forEach(match => {",
        "          const card = document.createElement('article');",
        "          card.className = match.big_win ? 'match-card big-win' : 'match-card';",
        "          addTextElement(card, 'div', 'league-name', match.league);",
        "          const scoreLine = document.createElement('div');",
        "          scoreLine.className = 'score-line';",
        "          addTextElement(scoreLine, 'span', '', match.home_team);",
        "          const homeScore = match.home_score === null ? 'N/A' : match.home_score;",
        "          const awayScore = match.away_score === null ? 'N/A' : match.away_score;",
        "          addTextElement(scoreLine, 'span', 'score', `${homeScore} - ${awayScore}`);",
        "          addTextElement(scoreLine, 'span', '', match.away_team);",
        "          card.appendChild(scoreLine);",
        "          addTextElement(card, 'div', 'match-status', match.status);",
        "          if (match.big_win) addTextElement(card, 'span', 'badge', 'BIG WIN');",
        "          cards.appendChild(card);",
        "        });",
        "        group.appendChild(cards);",
        "        results.appendChild(group);",
        "      });",
        "    }",
        "    [teamSearch, leagueFilter, dateFilter, bigWinsOnly].forEach(control => control.addEventListener('input', renderMatches));",
        "    document.querySelectorAll('.status-button').forEach(button => button.addEventListener('click', () => {",
        "      selectedStatus = button.dataset.status;",
        "      document.querySelectorAll('.status-button').forEach(item => {",
        "        const isSelected = item === button;",
        "        item.classList.toggle('active', isSelected);",
        "        item.setAttribute('aria-pressed', String(isSelected));",
        "      });",
        "      renderMatches();",
        "    }));",
        "    document.getElementById('reset-filters').addEventListener('click', () => {",
        "      teamSearch.value = '';",
        "      leagueFilter.value = '';",
        "      dateFilter.value = '';",
        "      bigWinsOnly.checked = false;",
        "      selectedStatus = 'all';",
        "      document.querySelectorAll('.status-button').forEach(button => {",
        "        const isAll = button.dataset.status === 'all';",
        "        button.classList.toggle('active', isAll);",
        "        button.setAttribute('aria-pressed', String(isAll));",
        "      });",
        "      renderMatches();",
        "    });",
        "    renderMatches();",
        "  </script>",
        "</body>",
        "</html>",
    ]
    path.write_text("\n".join(report_lines), encoding="utf-8")


# Print the report lines and save both a readable text report and CSV copy.
def write_reports(
    matches: list[dict[str, Any]],
    all_matches: list[dict[str, Any]],
    config: dict[str, Any],
    config_path: Path,
    date_range: str,
) -> tuple[Path, Path, Path]:
    """Write filtered text/CSV reports and an interactive all-match HTML page."""
    output_path = Path(config["output_file"])
    if not output_path.is_absolute():
        output_path = config_path.parent / output_path
    csv_path = output_path.with_suffix(".csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    report_lines = [
        "Football match report",
        f"Leagues: {', '.join(config['leagues'])}",
        f"Date range: {date_range}",
        f"Team filter: {config['team_filter'] or 'None'}",
        f"Status filter: {config['status_filter']}",
        f"Matches found: {len(matches)}",
        "",
    ]
    for match in matches:
        home_score = "N/A" if match["home_score"] is None else match["home_score"]
        away_score = "N/A" if match["away_score"] is None else match["away_score"]
        report_lines.extend(
            [
                f"{match['league']} | {match['date']}",
                f"{match['home_team']} {home_score} - {away_score} {match['away_team']}",
                f"Status: {match['status']}",
            ]
        )
        if match["big_win"]:
            report_lines.append("*** BIG WIN ***")
        report_lines.append("")

    with output_path.open("w", encoding="utf-8", newline="") as report_file:
        report_file.write("\n".join(report_lines))
    with csv_path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        fieldnames = [
            "league",
            "date",
            "home_team",
            "home_score",
            "away_team",
            "away_score",
            "status",
            "big_win",
        ]
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(matches)

    # Save the HTML page beside the config, after the CSV report is complete.
    html_path = config_path.parent / "football_report.html"
    write_html_report(html_path, all_matches, config, date_range)
    LOGGER.info("Number of matches processed: %s", len(matches))
    LOGGER.info("Output file created: %s", output_path)
    LOGGER.info("HTML report created: %s", html_path)
    return output_path, csv_path, html_path


# Fetch each configured league independently, then write filtered reports.
def main() -> int:
    """Load settings, fetch league scoreboards, filter, and save reports."""
    configure_logging()
    LOGGER.info("Script started")
    try:
        config = load_config()
        selected_dates = get_dates_in_range(config["days_back"])
        date_range = f"{selected_dates[0]}-{selected_dates[-1]}"
        all_events = []
        failed_leagues = []
        successful_leagues = 0

        # A failed league is recorded and skipped without stopping other requests.
        for league in config["leagues"]:
            LOGGER.info("League selected: %s", league)
            try:
                league_events = fetch_events_for_dates(league, selected_dates)
            except (ValueError, requests.RequestException) as error:
                LOGGER.error("Continuing after league %s failed: %s", league, error)
                failed_leagues.append((league, str(error)))
                continue
            successful_leagues += 1
            all_events.extend(
                {**event, "league": league} for event in league_events
            )

        # Fail visibly instead of producing an empty success report if all failed.
        if successful_leagues == 0:
            raise ValueError("Could not retrieve data for any configured league.")

        all_matches = get_match_records(all_events, config["big_win_margin"])
        matches = filter_match_records(all_matches, config)
        output_path, csv_path, html_path = write_reports(
            matches, all_matches, config, CONFIG_FILE, date_range
        )
    except (ValueError, requests.RequestException, OSError) as error:
        LOGGER.error("Football monitor failed: %s", error)
        print(f"Football monitor error: {error}", file=sys.stderr)
        return 1

    for league, error_message in failed_leagues:
        print(f"Warning: Could not retrieve league {league}: {error_message}", file=sys.stderr)
    for match in matches:
        print(f"{match['league']} | {match['date']}")
        home_score = "N/A" if match["home_score"] is None else match["home_score"]
        away_score = "N/A" if match["away_score"] is None else match["away_score"]
        print(f"{match['home_team']} {home_score} - {away_score} {match['away_team']}")
        print(f"Status: {match['status']}")
        if match["big_win"]:
            print("*** BIG WIN ***")
    print(f"Reports saved: {output_path}, {csv_path}, and {html_path}")
    return 0


if __name__ == "__main__":
    try: raise SystemExit(main())
    finally: send_report()

