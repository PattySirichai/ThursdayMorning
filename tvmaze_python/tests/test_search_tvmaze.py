"""Tests for the interactive TVmaze search entry script."""

import csv
from pathlib import Path
from unittest.mock import patch

import pytest

from tvmaze_python import search_tvmaze


@pytest.fixture(autouse=True)
def disable_file_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests from writing the project log file."""
    monkeypatch.setattr(search_tvmaze, "configure_logging", lambda: None)


def test_run_search_exports_matching_csv(tmp_path: Path) -> None:
    """Export a successful show search to the requested report folder."""
    results = [
        {
            "show": {
                "name": "Friends",
                "rating": {"average": 8.9},
                "network": {"name": "NBC"},
                "schedule": {"time": "20:00", "days": ["Thursday"]},
                "language": "English",
                "genres": ["Comedy"],
                "url": "https://www.tvmaze.com/shows/431/friends",
            }
        }
    ]
    with patch.object(
        search_tvmaze, "request_tvmaze_json", return_value=(200, results)
    ):
        result = search_tvmaze.run_search(" Friends ", tmp_path)

    csv_name = next(
        report["name"]
        for report in result["files"]
        if report["name"].endswith(".csv")
    )
    with (tmp_path / csv_name).open(encoding="utf-8-sig", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))

    assert result["searchTerm"] == "Friends"
    assert rows[0]["Name"] == "Friends"
    assert rows[0]["Rating"] == "8.9"


def test_run_search_rejects_empty_name(tmp_path: Path) -> None:
    """Reject blank input before calling TVmaze."""
    with pytest.raises(ValueError, match="non-empty"):
        search_tvmaze.run_search("   ", tmp_path)
