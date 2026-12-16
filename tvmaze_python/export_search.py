"""Search TVmaze by show name and export every result to CSV and reports."""

import csv
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

if __package__:
    from .config import (
        API_BASE,
        CSV_FIELDS,
        MAX_SEARCH_TEXT_LENGTH,
        OUTPUT_DIRECTORY,
        RUN_TIMESTAMP_FORMAT,
        SEARCH_HIGHLIGHT_MESSAGES,
        SUMMARY_TIMESTAMP_FORMAT,
    )
    from .tvmaze_common import (
        TVMazeServiceError,
        get_show_match_categories,
        request_tvmaze_json,
    )
else:
    from config import (
        API_BASE,
        CSV_FIELDS,
        MAX_SEARCH_TEXT_LENGTH,
        OUTPUT_DIRECTORY,
        RUN_TIMESTAMP_FORMAT,
        SEARCH_HIGHLIGHT_MESSAGES,
        SUMMARY_TIMESTAMP_FORMAT,
    )
    from tvmaze_common import (
        TVMazeServiceError,
        get_show_match_categories,
        request_tvmaze_json,
    )


LOGGER = logging.getLogger(__name__)
Show = dict[str, Any]


def configure_logging() -> None:
    """Write diagnostics to the configured report folder's log file.

    Returns:
        None.

    Raises:
        OSError: If the log file cannot be created or opened.
    """
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    if LOGGER.handlers:
        return

    handler = logging.FileHandler(OUTPUT_DIRECTORY / "tvmaze.log", encoding="utf-8")
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | %(module)s | %(message)s"
        )
    )
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False


def get_matching_shows(results: list[Any]) -> tuple[list[Show], dict[str, int]]:
    """Extract show records and count configured highlight categories.

    Args:
        results: Raw records returned by the TVmaze search endpoint.

    Returns:
        Valid show records and their per-category match counts.
    """
    matches: list[Show] = []
    category_counts = {message: 0 for message in SEARCH_HIGHLIGHT_MESSAGES}
    for result in results:
        show = result.get("show") if isinstance(result, dict) else None
        if not isinstance(show, dict):
            continue
        matches.append(show)
        for category in get_show_match_categories(show):
            category_counts[category] += 1
    return matches, category_counts


def format_airtime(schedule: Any) -> str:
    """Format the show's usual schedule, or return N/A when unavailable.

    Args:
        schedule: Schedule data returned by TVmaze.

    Returns:
        A readable airtime string or N/A.
    """
    if not isinstance(schedule, dict):
        return "N/A"

    time = schedule.get("time")
    days = schedule.get("days")
    day_names = (
        [day.strip() for day in days if isinstance(day, str) and day.strip()]
        if isinstance(days, list)
        else []
    )
    if day_names and isinstance(time, str) and time.strip():
        return f"{', '.join(day_names)} at {time.strip()}"
    if isinstance(time, str) and time.strip():
        return time.strip()
    return ", ".join(day_names) if day_names else "N/A"


def get_text_value(value: Any) -> str:
    """Return a non-empty text value or the configured missing-value marker.

    Args:
        value: An untrusted value from a TVmaze response.

    Returns:
        The original non-empty string or N/A.
    """
    return value if isinstance(value, str) and value.strip() else "N/A"


def get_show_fields(show: Show) -> dict[str, str]:
    """Return CSV fields for one show, using N/A for missing values.

    Args:
        show: A show record returned by TVmaze.

    Returns:
        A mapping of configured CSV field names to display values.
    """
    rating = show.get("rating")
    average = rating.get("average") if isinstance(rating, dict) else None
    rating_text = (
        str(average)
        if isinstance(average, (int, float)) and not isinstance(average, bool)
        else "N/A"
    )
    network = show.get("network")
    web_channel = show.get("webChannel")
    network_name = network.get("name") if isinstance(network, dict) else None
    if not isinstance(network_name, str) or not network_name.strip():
        network_name = (
            web_channel.get("name") if isinstance(web_channel, dict) else None
        )
    genres = show.get("genres")
    genre_names = (
        [genre.strip() for genre in genres if isinstance(genre, str) and genre.strip()]
        if isinstance(genres, list)
        else []
    )
    return {
        "Name": get_text_value(show.get("name")),
        "Rating": rating_text,
        "Network": get_text_value(network_name),
        "Airtime": format_airtime(show.get("schedule")),
        "Language": get_text_value(show.get("language")),
        "Genres": ", ".join(genre_names) if genre_names else "N/A",
        "URL": get_text_value(show.get("url")),
    }


def write_csv_report(path: Path, show_fields: list[dict[str, str]]) -> None:
    """Write search matches to a CSV file with configured headers.

    Args:
        path: Destination CSV file path.
        show_fields: Display values for each valid show.

    Returns:
        None.

    Raises:
        OSError: If the CSV file cannot be written.
    """
    with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(show_fields)


def write_text_report(
    path: Path, search_term: str, show_fields: list[dict[str, str]]
) -> None:
    """Write a readable text copy of the CSV results.

    Args:
        path: Destination text file path.
        search_term: Validated search term used for the API request.
        show_fields: Display values for each valid show.

    Returns:
        None.

    Raises:
        OSError: If the text file cannot be written.
    """
    lines = ["TVmaze matching shows", f"Search term: {search_term}", ""]
    for show in show_fields:
        lines.append(
            f"{show['Name']} | Rating: {show['Rating']} | "
            f"Network: {show['Network']} | Airtime: {show['Airtime']}"
        )
    if not show_fields:
        lines.append("No shows found.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_summary_report(
    path: Path,
    search_term: str,
    result_count: int,
    show_fields: list[dict[str, str]],
    category_counts: dict[str, int],
) -> None:
    """Write result counts and highlight totals for this search.

    Args:
        path: Destination summary file path.
        search_term: Validated search term used for the API request.
        result_count: Number of records returned by the API.
        show_fields: Display values for each valid show.
        category_counts: Count for each configured highlight category.

    Returns:
        None.

    Raises:
        OSError: If the summary file cannot be written.
    """
    lines = [
        "TVmaze search summary",
        f"Run time (UTC): {datetime.now(timezone.utc).strftime(SUMMARY_TIMESTAMP_FORMAT)}",
        f"Search term: {search_term}",
        f"Results received: {result_count}",
        f"Matching records saved: {len(show_fields)}",
        f"Drama matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[0]]}",
        f"High-rated (7.0+) matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[1]]}",
        f"English-language matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[2]]}",
        "Rule counts can overlap when a show matches more than one category.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_success_reports(
    search_term: str,
    results: list[Any],
    output_directory: Path,
    run_stamp: str,
) -> dict[str, Any]:
    """Write CSV, TXT, and summary reports for valid search results.

    Args:
        search_term: Validated search term used for the API request.
        results: Raw records returned by the TVmaze search endpoint.
        output_directory: Folder in which to save the reports.
        run_stamp: Timestamp used to make report filenames unique.

    Returns:
        Matching count, show summaries, and report paths.

    Raises:
        OSError: If any report cannot be written.
    """
    matches, category_counts = get_matching_shows(results)
    show_fields = [get_show_fields(show) for show in matches]
    output_directory.mkdir(parents=True, exist_ok=True)

    csv_path = output_directory / f"tvmaze_matches_{run_stamp}.csv"
    text_path = output_directory / f"tvmaze_matches_{run_stamp}.txt"
    summary_path = output_directory / f"tvmaze_summary_{run_stamp}.txt"
    write_csv_report(csv_path, show_fields)
    write_text_report(text_path, search_term, show_fields)
    write_summary_report(
        summary_path, search_term, len(results), show_fields, category_counts
    )

    if not matches:
        LOGGER.warning("No shows found for search term %r.", search_term)
    LOGGER.info("Saved %s TVmaze search results for %r.", len(matches), search_term)
    return {
        "matchingCount": len(matches),
        "shows": show_fields,
        "paths": (csv_path, text_path, summary_path),
    }


def write_error_report(
    search_term: str, message: str, output_directory: Path, run_stamp: str
) -> Path:
    """Write a local TXT report when the TVmaze request fails.

    Args:
        search_term: Validated search term used for the API request.
        message: User-readable API failure details.
        output_directory: Folder in which to save the report.
        run_stamp: Timestamp used to make the report filename unique.

    Returns:
        Path to the generated error report.

    Raises:
        OSError: If the report cannot be written.
    """
    output_directory.mkdir(parents=True, exist_ok=True)
    error_path = output_directory / f"tvmaze_error_{run_stamp}.txt"
    error_path.write_text(
        f"TVmaze search failed\nSearch term: {search_term}\nError: {message}\n",
        encoding="utf-8",
    )
    return error_path


def validate_search_term(search_term: str) -> str:
    """Strip and validate a show-name search term.

    Args:
        search_term: User-provided show name or keyword.

    Returns:
        A stripped, valid search term.

    Raises:
        ValueError: If the term is empty or longer than the configured maximum.
    """
    if not isinstance(search_term, str) or not search_term.strip():
        raise ValueError("Enter a non-empty search term.")
    search_term = search_term.strip()
    if len(search_term) > MAX_SEARCH_TEXT_LENGTH:
        raise ValueError(
            f"Search terms must be {MAX_SEARCH_TEXT_LENGTH} characters or fewer."
        )
    return search_term


def get_search_results(search_term: str) -> list[Any]:
    """Call TVmaze's show-name search endpoint and validate its response.

    Args:
        search_term: Validated show name or keyword.

    Returns:
        Raw records returned by the TVmaze search endpoint.

    Raises:
        TVMazeServiceError: If the API request fails or returns invalid data.
    """
    search_url = f"{API_BASE}/search/shows?{urlencode({'q': search_term})}"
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


def run_export(
    search_term: str, output_directory: Path = OUTPUT_DIRECTORY
) -> dict[str, Any]:
    """Search TVmaze and save result, summary, or error reports.

    Args:
        search_term: User-provided show name or keyword.
        output_directory: Optional folder for generated reports.

    Returns:
        Search counts, report paths, and show summaries, or API error details.

    Raises:
        ValueError: If the search term is empty or too long.
        OSError: If a report cannot be written.
    """
    search_term = validate_search_term(search_term)
    configure_logging()
    run_stamp = datetime.now(timezone.utc).strftime(RUN_TIMESTAMP_FORMAT)
    LOGGER.info("Searching TVmaze for %r.", search_term)
    try:
        results = get_search_results(search_term)
    except TVMazeServiceError as error:
        LOGGER.error("TVmaze search failed for %r: %s", search_term, error)
        try:
            error_path = write_error_report(
                search_term, str(error), output_directory, run_stamp
            )
        except OSError as report_error:
            LOGGER.error(
                "Could not save the TVmaze error report for %r: %s",
                search_term,
                report_error,
            )
            raise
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
            search_term, results, output_directory, run_stamp
        )
    except OSError as report_error:
        LOGGER.error(
            "Could not save TVmaze reports for %r: %s", search_term, report_error
        )
        raise
    paths = reports.pop("paths")
    return {
        "searchTerm": search_term,
        "apiResultCount": len(results),
        **reports,
        "files": [
            {"name": path.name, "sizeBytes": path.stat().st_size} for path in paths
        ],
        "outputDirectory": str(output_directory.resolve()),
    }


def main() -> int:
    """Prompt for a search term, show a short summary, and save reports.

    Returns:
        Process exit code: zero for success, otherwise a non-zero failure code.
    """
    search_term = input("Enter a show title/name keyword to search: ")
    try:
        result = run_export(search_term)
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
