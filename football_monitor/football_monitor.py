"""Fetch football scores, apply configured filters, and write reports."""

import csv
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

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

    league = config.get("league")
    if (
        not isinstance(league, str)
        or not league.strip()
        or not re.fullmatch(r"[A-Za-z0-9._-]+", league.strip())
    ):
        LOGGER.error("Bad league value in config: %r", league)
        raise ValueError("The configured league is invalid.")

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

    # Accept an empty date for the current scoreboard, otherwise require YYYYMMDD.
    selected_date = config.get("date", "")
    if not isinstance(selected_date, str):
        LOGGER.error("Invalid date value in config: %r", selected_date)
        raise ValueError("'date' must be empty or use YYYYMMDD format.")
    selected_date = selected_date.strip()
    if selected_date:
        try:
            if not re.fullmatch(r"\d{8}", selected_date):
                raise ValueError("Date must contain exactly 8 digits.")
            datetime.strptime(selected_date, "%Y%m%d")
        except ValueError as error:
            LOGGER.error("Invalid date in config: %r", selected_date)
            raise ValueError("'date' must be a valid date in YYYYMMDD format.") from error

    return {
        "league": league.strip(),
        "team_filter": team_filter.strip(),
        "output_file": output_file.strip(),
        "status_filter": status_filter,
        "big_win_margin": big_win_margin,
        "date": selected_date,
    }


# Request the selected league scoreboard and reject HTTP or JSON failures.
def fetch_events(league: str, selected_date: str = "") -> list[dict[str, Any]]:
    """Fetch ESPN scoreboard events for a league.

    Args:
        league: ESPN soccer league code.
        selected_date: Optional scoreboard date in YYYYMMDD format.

    Returns:
        Scoreboard event objects.

    Raises:
        requests.RequestException: If the request fails.
        ValueError: If ESPN returns an invalid JSON structure.
    """
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard"
    if selected_date:
        url = f"{url}?{urlencode({'dates': selected_date})}"
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as error:
        LOGGER.error("ESPN request failed for league %s: %s", league, error)
        raise

    try:
        payload = response.json()
    except ValueError as error:
        LOGGER.error("ESPN returned invalid JSON for league %s: %s", league, error)
        raise ValueError("ESPN returned invalid JSON.") from error

    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        LOGGER.error("ESPN returned an invalid scoreboard for league %s.", league)
        raise ValueError("ESPN returned an invalid scoreboard response.")
    return [event for event in events if isinstance(event, dict)]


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
        "home_team": team_name(home),
        "home_score": home_score,
        "away_team": team_name(away),
        "away_score": away_score,
        "status": status,
        "big_win": False,
    }


# Filter records using the requested team's name and match status.
def filter_matches(
    events: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """Create filtered match records and flag qualifying final results."""
    matches = []
    team_filter = config["team_filter"].casefold()
    requested_status = config["status_filter"]
    for event in events:
        match = get_match_record(event)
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

        home_score = match["home_score"]
        away_score = match["away_score"]
        if (
            match["status"] == "Final"
            and home_score is not None
            and away_score is not None
            and abs(home_score - away_score) >= config["big_win_margin"]
        ):
            match["big_win"] = True
        matches.append(match)
    return matches


# Print the report lines and save both a readable text report and CSV copy.
def write_reports(
    matches: list[dict[str, Any]], config: dict[str, Any], config_path: Path
) -> tuple[Path, Path]:
    """Write the text and CSV reports next to the configuration by default."""
    output_path = Path(config["output_file"])
    if not output_path.is_absolute():
        output_path = config_path.parent / output_path
    csv_path = output_path.with_suffix(".csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    report_lines = [
        "Football match report",
        f"League: {config['league']}",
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

    LOGGER.info("Number of matches processed: %s", len(matches))
    LOGGER.info("Output file created: %s", output_path)
    return output_path, csv_path


# Run the full workflow and convert expected failures to friendly messages.
def main() -> int:
    """Load settings, fetch matches, filter them, and save both reports."""
    configure_logging()
    LOGGER.info("Script started")
    try:
        config = load_config()
        LOGGER.info("League selected: %s", config["league"])
        if config["date"]:
            LOGGER.info("Date selected: %s", config["date"])
        events = fetch_events(config["league"], config["date"])
        matches = filter_matches(events, config)
        output_path, csv_path = write_reports(matches, config, CONFIG_FILE)
    except (ValueError, requests.RequestException, OSError) as error:
        LOGGER.error("Football monitor failed: %s", error)
        print(f"Football monitor error: {error}", file=sys.stderr)
        return 1

    for match in matches:
        home_score = "N/A" if match["home_score"] is None else match["home_score"]
        away_score = "N/A" if match["away_score"] is None else match["away_score"]
        print(f"{match['home_team']} {home_score} - {away_score} {match['away_team']}")
        print(f"Status: {match['status']}")
        if match["big_win"]:
            print("*** BIG WIN ***")
    print(f"Reports saved: {output_path} and {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
