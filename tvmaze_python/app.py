"""Serve the shared TVmaze guide through a small, standard-library Python proxy."""

import argparse
import json
import re
import webbrowser
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


API_BASE = "https://api.tvmaze.com"
ASSET_DIRECTORY = Path(__file__).resolve().parent.parent / "tvmaze"
ALLOWED_COUNTRIES = {"GB", "US", "CA", "AU"}
HIGH_RATING_THRESHOLD = 7
SEARCH_HIGHLIGHT_MESSAGES = (
    "Drama match found",
    "High rated show found",
    "English show found",
)
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PAGE_PATTERN = re.compile(r"[0-9]{1,6}")
SHOW_ID_PATTERN = re.compile(r"/api/shows/([1-9][0-9]{0,9})")


class TVMazeServiceError(Exception):
    """Represent a connection or response error from TVmaze."""


def get_query_value(query, name):
    """Return one required, non-blank query value."""
    values = query.get(name, [])
    if len(values) != 1 or not values[0].strip():
        raise ValueError(f"Provide exactly one value for '{name}'.")
    return values[0].strip()


def build_tvmaze_url(path, query):
    """Validate a local API request and map it to an allowed TVmaze endpoint."""
    if path == "/api/shows":
        page = get_query_value(query, "page")
        if not PAGE_PATTERN.fullmatch(page):
            raise ValueError("'page' must be a non-negative integer.")
        return f"{API_BASE}/shows?{urlencode({'page': page})}"

    if path == "/api/search/shows":
        search_text = get_query_value(query, "q")
        if len(search_text) > 200:
            raise ValueError("Search text must be 200 characters or fewer.")
        return f"{API_BASE}/search/shows?{urlencode({'q': search_text})}"

    if path == "/api/schedule":
        country = get_query_value(query, "country")
        if country not in ALLOWED_COUNTRIES:
            raise ValueError("Choose a supported country code.")
        schedule_date = get_query_value(query, "date")
        if not DATE_PATTERN.fullmatch(schedule_date):
            raise ValueError("'date' must use YYYY-MM-DD format.")
        try:
            date.fromisoformat(schedule_date)
        except ValueError as error:
            raise ValueError("'date' must be a real calendar date.") from error
        parameters = urlencode({"country": country, "date": schedule_date})
        return f"{API_BASE}/schedule?{parameters}"

    show_match = SHOW_ID_PATTERN.fullmatch(path)
    if show_match:
        embedded = query.get("embed", [])
        if embedded and embedded != ["nextepisode"]:
            raise ValueError("Only the 'nextepisode' embed is supported.")
        endpoint = f"{API_BASE}/shows/{show_match.group(1)}"
        return f"{endpoint}?embed=nextepisode" if embedded else endpoint

    return None


def request_tvmaze_json(url):
    """Fetch one TVmaze response and return its status and decoded JSON."""
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "ThursdayMorning-TVmaze/1.0",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, {"error": f"TVmaze returned HTTP {error.code}."}
    except URLError as error:
        raise TVMazeServiceError(
            f"Could not reach TVmaze: {error.reason}"
        ) from error
    except TimeoutError as error:
        raise TVMazeServiceError("The TVmaze request timed out.") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise TVMazeServiceError("TVmaze returned invalid JSON.") from error


def get_search_highlights(results):
    """Return one message for each category matched by the search results."""
    shows = [
        result["show"]
        for result in results
        if isinstance(result, dict) and isinstance(result.get("show"), dict)
    ] if isinstance(results, list) else []
    matched_messages = set()

    for show in shows:
        genres = show.get("genres")
        if isinstance(genres, list) and any(
            isinstance(genre, str) and genre.casefold() == "drama"
            for genre in genres
        ):
            matched_messages.add(SEARCH_HIGHLIGHT_MESSAGES[0])

        rating = show.get("rating")
        average = rating.get("average") if isinstance(rating, dict) else None
        if (
            isinstance(average, (int, float))
            and not isinstance(average, bool)
            and average >= HIGH_RATING_THRESHOLD
        ):
            matched_messages.add(SEARCH_HIGHLIGHT_MESSAGES[1])

        language = show.get("language")
        if isinstance(language, str) and language.casefold() == "english":
            matched_messages.add(SEARCH_HIGHLIGHT_MESSAGES[2])

        if len(matched_messages) == len(SEARCH_HIGHLIGHT_MESSAGES):
            break

    return [
        message
        for message in SEARCH_HIGHLIGHT_MESSAGES
        if message in matched_messages
    ]


class TVMazeRequestHandler(SimpleHTTPRequestHandler):
    """Serve the existing guide assets and proxy its API calls."""

    def __init__(self, *args, **kwargs):
        """Serve static files only from the existing TVmaze app directory."""
        super().__init__(*args, directory=str(ASSET_DIRECTORY), **kwargs)

    def do_GET(self):
        """Serve the guide or handle one validated TVmaze API request."""
        parsed_url = urlsplit(self.path)
        if parsed_url.path == "/" and parse_qs(parsed_url.query).get("backend") != [
            "python"
        ]:
            self.send_response(302)
            self.send_header("Location", "/?backend=python")
            self.end_headers()
            return

        if not parsed_url.path.startswith("/api/"):
            super().do_GET()
            return

        query = parse_qs(parsed_url.query, keep_blank_values=True)
        try:
            upstream_url = build_tvmaze_url(parsed_url.path, query)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return

        if upstream_url is None:
            self.send_json(404, {"error": "Unknown TVmaze API endpoint."})
            return

        try:
            status, payload = request_tvmaze_json(upstream_url)
        except TVMazeServiceError as error:
            self.send_json(502, {"error": str(error)})
            return
        if parsed_url.path == "/api/search/shows":
            for message in get_search_highlights(payload):
                print(message, flush=True)
        self.send_json(status, payload)

    def send_json(self, status, payload):
        """Write a JSON response with explicit content and length headers."""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def main():
    """Start the local guide server and optionally open it in a browser."""
    parser = argparse.ArgumentParser(description="Run the TVmaze guide with Python.")
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Local port (default: 8000).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Start the server without opening a browser.",
    )
    arguments = parser.parse_args()
    if not 0 <= arguments.port <= 65535:
        parser.error("--port must be between 0 and 65535.")

    try:
        server = ThreadingHTTPServer(
            ("127.0.0.1", arguments.port),
            TVMazeRequestHandler,
        )
    except OSError as error:
        parser.error(f"Could not start the local server: {error}")

    with server:
        guide_url = f"http://127.0.0.1:{server.server_port}/?backend=python"
        print(f"TVmaze Python guide is running at {guide_url}")
        print("Press Ctrl+C to stop the server.")
        if not arguments.no_browser:
            webbrowser.open(guide_url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nTVmaze Python guide stopped.")


if __name__ == "__main__":
    main()
