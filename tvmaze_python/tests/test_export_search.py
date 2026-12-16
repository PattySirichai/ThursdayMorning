"""Tests for the TVmaze search-and-CSV export script."""

import csv
from pathlib import Path
from unittest.mock import patch

import pytest

from tvmaze_python import export_search
from tvmaze_python.tvmaze_common import TVMazeServiceError


@pytest.fixture(autouse=True)
def disable_file_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the tests from creating a project log file."""
    monkeypatch.setattr(export_search, "configure_logging", lambda: None)


def test_run_export_writes_all_search_results_and_csv_fields(
    tmp_path: Path,
) -> None:
    """Export all valid TVmaze matches and fill missing fields with N/A."""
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
        },
        {"show": {"name": "Mystery Show"}},
        {
            "show": {
                "name": " ",
                "network": {"name": ""},
                "webChannel": {"name": "Hulu"},
                "schedule": {"time": " ", "days": [""]},
                "language": "",
                "genres": ["", "Comedy"],
                "url": "",
            }
        },
    ]
    with patch.object(export_search, "request_tvmaze_json", return_value=(200, results)):
        result = export_search.run_export("  Friends  ", tmp_path)

    csv_report = next(
        tmp_path / file["name"] for file in result["files"] if file["name"].endswith(".csv")
    )
    with csv_report.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)

    assert result["searchTerm"] == "Friends"
    assert result["matchingCount"] == 3
    assert reader.fieldnames == [
        "Name",
        "Rating",
        "Network",
        "Airtime",
        "Language",
        "Genres",
        "URL",
    ]
    assert rows[0] == {
        "Name": "Friends",
        "Rating": "8.9",
        "Network": "NBC",
        "Airtime": "Thursday at 20:00",
        "Language": "English",
        "Genres": "Comedy",
        "URL": "https://www.tvmaze.com/shows/431/friends",
    }
    assert rows[1] == {
        "Name": "Mystery Show",
        "Rating": "N/A",
        "Network": "N/A",
        "Airtime": "N/A",
        "Language": "N/A",
        "Genres": "N/A",
        "URL": "N/A",
    }
    assert rows[2] == {
        "Name": "N/A",
        "Rating": "N/A",
        "Network": "Hulu",
        "Airtime": "N/A",
        "Language": "N/A",
        "Genres": "Comedy",
        "URL": "N/A",
    }


def test_run_export_rejects_empty_search_term() -> None:
    """Do not make an API request for blank input."""
    with pytest.raises(ValueError, match="non-empty"):
        export_search.run_export("   ")


def test_run_export_creates_header_only_csv_when_no_results_are_found(
    tmp_path: Path,
) -> None:
    """Report a valid empty result without treating it as an API failure."""
    with patch.object(export_search, "request_tvmaze_json", return_value=(200, [])):
        result = export_search.run_export("Unknown Show", tmp_path)

    csv_report = next(
        tmp_path / file["name"] for file in result["files"] if file["name"].endswith(".csv")
    )
    with csv_report.open(encoding="utf-8-sig", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))

    assert result["matchingCount"] == 0
    assert rows == []
    assert "No shows found." in (tmp_path / next(
        file["name"] for file in result["files"] if file["name"].endswith(".txt")
    )).read_text(encoding="utf-8")


def test_run_export_writes_error_report_after_timeout(tmp_path: Path) -> None:
    """Save a readable error report when the shared API helper times out."""
    with patch.object(
        export_search,
        "request_tvmaze_json",
        side_effect=TVMazeServiceError("The TVmaze request timed out."),
    ):
        result = export_search.run_export("Friends", tmp_path)

    error_report = tmp_path / result["errorReport"]["name"]
    assert result["error"] == "The TVmaze request timed out."
    assert "TVmaze search failed" in error_report.read_text(encoding="utf-8")


def test_run_export_treats_non_200_status_as_api_failure(tmp_path: Path) -> None:
    """Write an error report for HTTP failures returned by the shared helper."""
    with patch.object(
        export_search,
        "request_tvmaze_json",
        return_value=(503, {"error": "Service unavailable."}),
    ):
        result = export_search.run_export("Friends", tmp_path)

    assert result["error"] == "Service unavailable."
    assert (tmp_path / result["errorReport"]["name"]).is_file()
