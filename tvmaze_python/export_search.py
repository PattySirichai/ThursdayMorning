"""Export TVmaze search matches and a summary for manual OneDrive upload."""

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

if __package__:
    from .tvmaze_common import (
        API_BASE,
        SEARCH_HIGHLIGHT_MESSAGES,
        TVMazeServiceError,
        get_show_match_categories,
        request_tvmaze_json,
    )
else:
    from tvmaze_common import (
        API_BASE,
        SEARCH_HIGHLIGHT_MESSAGES,
        TVMazeServiceError,
        get_show_match_categories,
        request_tvmaze_json,
    )


OUTPUT_DIRECTORY = Path(__file__).resolve().parent.parent / "tvmaze_reports"
CSV_FIELDS = ("Name", "Language", "Rating", "Genres", "URL")


def get_matching_shows(results):
    """Return matching show records and independent counts for each rule."""
    matches = []
    category_counts = {message: 0 for message in SEARCH_HIGHLIGHT_MESSAGES}

    for result in results:
        show = result.get("show") if isinstance(result, dict) else None
        categories = get_show_match_categories(show)
        for category in categories:
            category_counts[category] += 1
        if categories:
            matches.append(show)

    return matches, category_counts


def get_show_fields(show):
    """Return the shared export columns for one show."""
    genres = show.get("genres")
    if not isinstance(genres, list):
        genres = []
    rating = show.get("rating")
    average = rating.get("average") if isinstance(rating, dict) else None
    return {
        "Name": show.get("name") or "",
        "Language": show.get("language") or "",
        "Rating": average,
        "Genres": ", ".join(genre for genre in genres if isinstance(genre, str)),
        "URL": show.get("url") or "",
    }


def write_success_reports(search_term, results, output_directory, run_stamp):
    """Write matching records as CSV and TXT, plus a separate summary TXT."""
    matches, category_counts = get_matching_shows(results)
    output_directory.mkdir(parents=True, exist_ok=True)

    csv_path = output_directory / f"tvmaze_matches_{run_stamp}.csv"
    text_path = output_directory / f"tvmaze_matches_{run_stamp}.txt"
    summary_path = output_directory / f"tvmaze_summary_{run_stamp}.txt"

    with csv_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for show in matches:
            fields = get_show_fields(show)
            if fields["Rating"] is None:
                fields["Rating"] = ""
            writer.writerow(fields)

    text_lines = ["TVmaze matching shows", f"Search term: {search_term}", ""]
    for show in matches:
        fields = get_show_fields(show)
        rating_text = (
            str(fields["Rating"]) if fields["Rating"] is not None else "Not rated"
        )
        text_lines.extend(
            [
                f"Name: {fields['Name']}",
                f"Language: {fields['Language']}",
                f"Rating: {rating_text}",
                f"Genres: {fields['Genres']}",
                f"URL: {fields['URL']}",
                "",
            ]
        )
    text_path.write_text("\n".join(text_lines), encoding="utf-8")

    summary_lines = [
        "TVmaze search summary",
        f"Run time (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}",
        f"Search term: {search_term}",
        f"Results received: {len(results)}",
        f"Matching records saved: {len(matches)}",
        f"Drama matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[0]]}",
        f"High-rated (7.0+) matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[1]]}",
        f"English-language matches: {category_counts[SEARCH_HIGHLIGHT_MESSAGES[2]]}",
        "Rule counts can overlap when a show matches more than one category.",
    ]
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return csv_path, text_path, summary_path, len(matches)


def write_error_report(search_term, message, output_directory, run_stamp):
    """Write a local TXT report when the TVmaze request fails."""
    output_directory.mkdir(parents=True, exist_ok=True)
    error_path = output_directory / f"tvmaze_error_{run_stamp}.txt"
    error_path.write_text(
        "\n".join(
            [
                "TVmaze search failed",
                f"Search term: {search_term}",
                f"Error: {message}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return error_path


def main():
    """Prompt for a search term and save reports in the project folder."""
    search_term = input("Enter a show name to search: ").strip()
    if not search_term:
        print("Enter a non-empty search term.", file=sys.stderr)
        return 2
    if len(search_term) > 200:
        print("Search terms must be 200 characters or fewer.", file=sys.stderr)
        return 2

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    search_url = f"{API_BASE}/search/shows?{urlencode({'q': search_term})}"

    try:
        status, results = request_tvmaze_json(search_url)
        if status >= 400:
            message = (
                results.get("error", f"TVmaze returned HTTP {status}.")
                if isinstance(results, dict)
                else f"TVmaze returned HTTP {status}."
            )
            raise TVMazeServiceError(message)
        if not isinstance(results, list):
            raise TVMazeServiceError("TVmaze returned an unexpected response.")
    except TVMazeServiceError as error:
        print(f"TVmaze search failed: {error}", file=sys.stderr)
        try:
            error_path = write_error_report(
                search_term,
                str(error),
                OUTPUT_DIRECTORY,
                run_stamp,
            )
        except OSError as file_error:
            print(f"Could not save the error report: {file_error}", file=sys.stderr)
        else:
            print(f"Error report saved to: {error_path}")
        return 1

    try:
        report_paths = write_success_reports(
            search_term,
            results,
            OUTPUT_DIRECTORY,
            run_stamp,
        )
    except OSError as error:
        print(f"Could not save the reports: {error}", file=sys.stderr)
        return 1

    csv_path, text_path, summary_path, matching_count = report_paths
    print(f"Found {matching_count} matching shows.")
    print(f"Reports saved in: {OUTPUT_DIRECTORY}")
    for report_path in (csv_path, text_path, summary_path):
        print(f" - {report_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
