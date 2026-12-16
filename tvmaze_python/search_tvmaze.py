"""Prompt for a TVmaze show search and export matching shows to CSV."""

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

if __package__:
    from .config import (
        API_BASE,
        MAX_SEARCH_TEXT_LENGTH,
        OUTPUT_DIRECTORY,
        RUN_TIMESTAMP_FORMAT,
    )
    from .export_search import (
        configure_logging,
        validate_search_term,
        write_error_report,
        write_success_reports,
    )
    from .tvmaze_common import TVMazeServiceError, request_tvmaze_json
else:
    from config import (
        API_BASE,
        MAX_SEARCH_TEXT_LENGTH,
        OUTPUT_DIRECTORY,
        RUN_TIMESTAMP_FORMAT,
    )
    from export_search import (
        configure_logging,
        validate_search_term,
        write_error_report,
        write_success_reports,
    )
    from tvmaze_common import TVMazeServiceError, request_tvmaze_json


LOGGER = logging.getLogger(__name__)


def search_shows(show_name: str) -> list[Any]:
    """Search TVmaze for one show-name keyword.

    Args:
        show_name: Show name or keyword to search.

    Returns:
        Raw search records returned by the TVmaze API.

    Raises:
        ValueError: If the show name is empty or too long.
        TVMazeServiceError: If TVmaze fails or returns an invalid response.
    """
    show_name = validate_search_term(show_name)
    search_url = f"{API_BASE}/search/shows?{urlencode({'q': show_name})}"
    status, results = request_tvmaze_json(search_url)
    if status != 200:
        message = (
            results.get("error", f"TVmaze returned HTTP {status}.")
            if isinstance(results, dict)
            else f"TVmaze returned HTTP {status}."
        )
        raise TVMazeServiceError(message)
    if not isinstance(results, list):
        raise TVMazeServiceError("TVmaze returned an unexpected response.")
    return results


def run_search(
    show_name: str,
    output_directory: Path = OUTPUT_DIRECTORY,
) -> dict[str, Any]:
    """Search TVmaze and write CSV and text reports.

    Args:
        show_name: Show name or keyword to search.
        output_directory: Folder in which reports are saved.

    Returns:
        Search details or a friendly API error result.

    Raises:
        ValueError: If the show name is empty or too long.
        OSError: If reports cannot be written.
    """
    show_name = validate_search_term(show_name)
    configure_logging()
    run_stamp = datetime.now(timezone.utc).strftime(RUN_TIMESTAMP_FORMAT)
    LOGGER.info("Searching TVmaze for %r.", show_name)

    try:
        results = search_shows(show_name)
    except TVMazeServiceError as error:
        LOGGER.error("TVmaze search failed for %r: %s", show_name, error)
        error_path = write_error_report(
            show_name, str(error), output_directory, run_stamp
        )
        return {
            "error": str(error),
            "errorReport": {
                "name": error_path.name,
                "sizeBytes": error_path.stat().st_size,
            },
            "outputDirectory": str(output_directory.resolve()),
        }

    try:
        reports = write_success_reports(
            show_name, results, output_directory, run_stamp
        )
    except OSError as error:
        LOGGER.error("Could not save TVmaze reports for %r: %s", show_name, error)
        raise

    paths = reports.pop("paths")
    return {
        "searchTerm": show_name,
        "apiResultCount": len(results),
        **reports,
        "files": [
            {"name": path.name, "sizeBytes": path.stat().st_size} for path in paths
        ],
        "outputDirectory": str(output_directory.resolve()),
    }


def main() -> int:
    """Ask for a show name, search TVmaze, and print the saved report names.

    Returns:
        Process exit code: zero for success, otherwise a non-zero failure code.
    """
    show_name = input("Enter a show title/name keyword to search: ")
    try:
        result = run_search(show_name)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    except OSError as error:
        LOGGER.error("Could not save TVmaze reports: %s", error)
        print(f"Could not save reports: {error}", file=sys.stderr)
        return 1

    if "error" in result:
        print(f"Sorry, TVmaze search failed: {result['error']}", file=sys.stderr)
        print(f"Error report saved in: {result['outputDirectory']}", file=sys.stderr)
        return 1
    if result["matchingCount"] == 0:
        print(
            f"Sorry, no shows found for '{result['searchTerm']}'. "
            "Please try another name."
        )
    else:
        print(f"Found {result['matchingCount']} shows:")
        for show in result["shows"]:
            print(
                f"- {show['Name']} | Rating: {show['Rating']} | "
                f"Network: {show['Network']} | Airtime: {show['Airtime']}"
            )
    print(f"Reports saved in: {result['outputDirectory']}")
    for report in result["files"]:
        print(f" - {report['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
