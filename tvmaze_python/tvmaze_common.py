"""Shared TVmaze API and search-matching helpers."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASE = "https://api.tvmaze.com"
HIGH_RATING_THRESHOLD = 7
SEARCH_HIGHLIGHT_MESSAGES = (
    "Drama match found",
    "High rated show found",
    "English show found",
)


class TVMazeServiceError(Exception):
    """Represent a connection or response error from TVmaze."""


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


def get_show_match_categories(show):
    """Return each search rule matched by one show's data."""
    if not isinstance(show, dict):
        return ()

    categories = []
    genres = show.get("genres")
    if isinstance(genres, list) and any(
        isinstance(genre, str) and genre.casefold() == "drama"
        for genre in genres
    ):
        categories.append(SEARCH_HIGHLIGHT_MESSAGES[0])

    rating = show.get("rating")
    average = rating.get("average") if isinstance(rating, dict) else None
    if (
        isinstance(average, (int, float))
        and not isinstance(average, bool)
        and average >= HIGH_RATING_THRESHOLD
    ):
        categories.append(SEARCH_HIGHLIGHT_MESSAGES[1])

    language = show.get("language")
    if isinstance(language, str) and language.casefold() == "english":
        categories.append(SEARCH_HIGHLIGHT_MESSAGES[2])

    return tuple(categories)


def get_search_highlights(results):
    """Return one message for each category matched by the search results."""
    matched_categories = set()
    if isinstance(results, list):
        for result in results:
            show = result.get("show") if isinstance(result, dict) else None
            matched_categories.update(get_show_match_categories(show))
            if len(matched_categories) == len(SEARCH_HIGHLIGHT_MESSAGES):
                break

    return [
        message
        for message in SEARCH_HIGHLIGHT_MESSAGES
        if message in matched_categories
    ]
