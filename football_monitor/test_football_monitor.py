"""Offline tests for football match filtering and report exports."""

import csv
import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from football_monitor import (
    fetch_events,
    fetch_events_for_dates,
    filter_matches,
    get_dates_in_range,
    get_date_range,
    load_config,
    main,
)


def test_filters_team_and_final_status_and_flags_big_win() -> None:
    """Match team filters are partial/case-insensitive and flag large wins."""
    events = [
        {
            "status": {"type": {"state": "post"}},
            "competitions": [
                {
                    "competitors": [
                        {
                            "homeAway": "home",
                            "team": {"displayName": "Celtic"},
                            "score": "4",
                        },
                        {
                            "homeAway": "away",
                            "team": {"displayName": "Rangers"},
                            "score": "0",
                        },
                    ]
                }
            ],
        },
        {
            "status": {"type": {"state": "pre"}},
            "competitions": [
                {
                    "competitors": [
                        {
                            "homeAway": "home",
                            "team": {"displayName": "Celtic"},
                            "score": "0",
                        },
                        {
                            "homeAway": "away",
                            "team": {"displayName": "Hearts"},
                            "score": "0",
                        },
                    ]
                }
            ],
        },
    ]

    matches = filter_matches(
        events,
        {
            "team_filter": "CEL",
            "status_filter": "completed",
            "big_win_margin": 3,
        },
    )

    assert len(matches) == 1
    assert matches[0]["status"] == "Final"
    assert matches[0]["big_win"] is True


def test_main_writes_text_and_csv_reports(tmp_path: Path, monkeypatch) -> None:
    """Successful run writes text, CSV, and HTML reports under the config folder."""
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "leagues": ["sco.1"],
                "days_back": 0,
                "team_filter": "Celtic",
                "output_file": "football_report.txt",
                "status_filter": "all",
                "big_win_margin": 3,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("football_monitor.CONFIG_FILE", config_path)
    monkeypatch.setattr("football_monitor.configure_logging", lambda: None)
    response = Mock()
    response.json.return_value = {
        "events": [
            {
                "date": "2026-12-13T15:00:00Z",
                "status": {"type": {"state": "post"}},
                "competitions": [
                    {
                        "competitors": [
                            {
                                "homeAway": "home",
                                "team": {"displayName": "Celtic"},
                                "score": "4",
                            },
                            {
                                "homeAway": "away",
                                "team": {"displayName": "Rangers & <United>"},
                                "score": "0",
                            },
                        ]
                    }
                ],
            }
        ]
    }
    monkeypatch.setattr("football_monitor.requests.get", Mock(return_value=response))

    with patch("builtins.print"):
        assert main() == 0

    report_path = tmp_path / "football_report.txt"
    csv_path = tmp_path / "football_report.csv"
    text_report = report_path.read_text(encoding="utf-8")
    assert "Matches found: 1" in text_report
    assert "Celtic 4 - 0 Rangers & <United>" in text_report
    with csv_path.open(encoding="utf-8-sig", newline="") as report_file:
        rows = list(csv.DictReader(report_file))
    assert rows[0]["league"] == "sco.1"
    assert rows[0]["date"] == "2026-12-13"
    assert rows[0]["status"] == "Final"
    assert rows[0]["big_win"] == "True"

    html_report = (tmp_path / "football_report.html").read_text(encoding="utf-8")
    assert "<title>Interactive Football Results</title>" in html_report
    assert 'id="team-search"' in html_report
    assert 'id="league-filter"' in html_report
    assert 'id="date-filter"' in html_report
    assert 'data-status="Live"' in html_report
    assert 'id="big-wins-only"' in html_report
    assert 'id="reset-filters"' in html_report
    assert "Rangers \\u0026 \\u003cUnited\\u003e" in html_report
    assert "renderMatches" in html_report
    assert "dateMatches.forEach" in html_report


def test_fetch_events_adds_single_date_to_url() -> None:
    """One YYYYMMDD date is sent to ESPN as the dates query parameter."""
    response = Mock()
    response.json.return_value = {"events": []}

    with patch("football_monitor.requests.get", return_value=response) as get:
        assert fetch_events("sco.1", "20261217") == []

    get.assert_called_once_with(
        "https://site.api.espn.com/apis/site/v2/sports/soccer/sco.1/scoreboard"
        "?dates=20261217",
        timeout=10,
    )


def test_load_config_rejects_negative_days_back(tmp_path: Path) -> None:
    """Only allow a non-negative integer history window."""
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "leagues": ["sco.1"],
                "days_back": -1,
                "output_file": "report.txt",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="days_back"):
        load_config(config_path)


def test_get_date_range_includes_today_and_requested_history() -> None:
    """The range starts N days before today and ends on today."""
    with patch("football_monitor.date") as mocked_date:
        mocked_date.today.return_value = date(2026, 12, 17)
        assert get_date_range(14) == ("20261203", "20261217")


def test_get_dates_in_range_returns_each_date_inclusive() -> None:
    """The per-day request list includes both the start date and today."""
    with patch("football_monitor.date") as mocked_date:
        mocked_date.today.return_value = date(2026, 12, 17)
        assert get_dates_in_range(2) == ["20261215", "20261216", "20261217"]


def test_fetch_events_for_dates_skips_a_failed_day_and_logs_total() -> None:
    """A failed day warns, then subsequent dates are fetched normally."""
    with (
        patch(
            "football_monitor.fetch_events",
            side_effect=[requests.ConnectionError("offline"), [{"id": "event"}]],
        ) as fetch,
        patch("football_monitor.LOGGER.warning") as warning,
        patch("football_monitor.LOGGER.info") as info,
    ):
        events = fetch_events_for_dates("sco.1", ["20261216", "20261217"])

    assert events == [{"id": "event"}]
    assert fetch.call_args_list[0].args == ("sco.1", "20261216")
    assert fetch.call_args_list[1].args == ("sco.1", "20261217")
    warning.assert_called_once()
    info.assert_called_once_with("Total matches for league %s: %s", "sco.1", 1)


def test_main_continues_after_one_league_request_fails(
    tmp_path: Path, monkeypatch
) -> None:
    """A failed league does not prevent reports from a succeeding league."""
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "leagues": ["bad.1", "sco.1"],
                "days_back": 0,
                "team_filter": "",
                "output_file": "football_report.txt",
                "status_filter": "all",
                "big_win_margin": 3,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("football_monitor.CONFIG_FILE", config_path)
    monkeypatch.setattr("football_monitor.configure_logging", lambda: None)
    monkeypatch.setattr(
        "football_monitor.get_dates_in_range",
        lambda days_back: ["20261217"],
    )
    failed_response = Mock()
    failed_response.raise_for_status.side_effect = requests.HTTPError("not found")
    successful_response = Mock()
    successful_response.json.return_value = {"events": []}
    request_mock = Mock(side_effect=[failed_response, successful_response])
    monkeypatch.setattr("football_monitor.requests.get", request_mock)

    with patch("builtins.print"):
        assert main() == 0

    assert request_mock.call_count == 2
    report = (tmp_path / "football_report.txt").read_text(encoding="utf-8")
    assert "Leagues: bad.1, sco.1" in report
    assert "Date range: 20261217-20261217" in report
