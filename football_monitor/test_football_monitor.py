"""Offline tests for football match filtering and report exports."""

import csv
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from football_monitor import fetch_events, filter_matches, load_config, main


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
    """Successful run writes summary and CSV under the config directory."""
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "league": "sco.1",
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
                "status": {"type": {"state": "post"}},
                "competitions": [
                    {
                        "competitors": [
                            {
                                "homeAway": "home",
                                "team": {"displayName": "Celtic"},
                                "score": "2",
                            },
                            {
                                "homeAway": "away",
                                "team": {"displayName": "Rangers"},
                                "score": "1",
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
    assert "Matches found: 1" in report_path.read_text(encoding="utf-8")
    assert "Celtic 2 - 1 Rangers" in report_path.read_text(encoding="utf-8")
    with csv_path.open(encoding="utf-8-sig", newline="") as report_file:
        rows = list(csv.DictReader(report_file))
    assert rows[0]["status"] == "Final"


def test_fetch_events_adds_selected_date_to_url() -> None:
    """A selected date is sent to ESPN as the dates query parameter."""
    response = Mock()
    response.json.return_value = {"events": []}

    with patch("football_monitor.requests.get", return_value=response) as get:
        assert fetch_events("sco.1", "20261217") == []

    get.assert_called_once_with(
        "https://site.api.espn.com/apis/site/v2/sports/soccer/sco.1/scoreboard"
        "?dates=20261217",
        timeout=10,
    )


def test_load_config_rejects_invalid_date_and_logs_error(
    tmp_path: Path, caplog
) -> None:
    """Reject dates that do not match a real YYYYMMDD calendar date."""
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "league": "sco.1",
                "output_file": "report.txt",
                "date": "20261317",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="YYYYMMDD"):
        load_config(config_path)
    assert "Invalid date in config" in caplog.text
