"""Look up a place and print its seven-day Open-Meteo forecast."""

import json
import sys
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 7

# WMO weather codes returned by Open-Meteo.
WEATHER_DESCRIPTIONS = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherServiceError(Exception):
    """Raised when a weather service request fails or returns invalid data."""


def get_json(url):
    """Fetch and validate one JSON response from a weather endpoint."""
    request = Request(url, headers={"User-Agent": "weather-forecast-script/1.0"})
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except HTTPError as error:
        raise WeatherServiceError(
            f"The weather service returned HTTP {error.code}."
        ) from error
    except URLError as error:
        raise WeatherServiceError(
            f"Could not reach the weather service: {error.reason}"
        ) from error
    except TimeoutError as error:
        raise WeatherServiceError("The weather service request timed out.") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WeatherServiceError("The weather service returned invalid JSON.") from error

    if not isinstance(payload, dict):
        raise WeatherServiceError("The weather service returned an unexpected response.")
    if payload.get("error"):
        reason = payload.get("reason", "The service reported an unknown error.")
        raise WeatherServiceError(str(reason))
    return payload


def search_locations(location_name):
    query = urlencode(
        {"name": location_name, "count": 10, "language": "en", "format": "json"}
    )
    payload = get_json(f"{GEOCODING_URL}?{query}")
    locations = payload.get("results", [])
    if not isinstance(locations, list):
        raise WeatherServiceError("The location service returned invalid results.")
    return locations


def location_label(location):
    parts = []
    for key in ("name", "admin1", "country"):
        value = location.get(key)
        if value and value not in parts:
            parts.append(value)
    return ", ".join(parts) or "Unnamed location"


def choose_location(locations, input_fn=None, output_fn=None):
    """Return the sole match or prompt the user to select among matches."""
    input_fn = input if input_fn is None else input_fn
    output_fn = print if output_fn is None else output_fn

    if len(locations) == 1:
        return locations[0]

    output_fn("Matching locations:")
    for index, location in enumerate(locations, start=1):
        output_fn(f"  {index}. {location_label(location)}")

    while True:
        choice = input_fn(f"Choose a location (1-{len(locations)}): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(locations):
            return locations[int(choice) - 1]
        output_fn("Enter one of the listed numbers.")


def get_forecast(location):
    query = urlencode(
        {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "daily": (
                "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,precipitation_sum,"
                "wind_speed_10m_max"
            ),
            "temperature_unit": "celsius",
            "timezone": "auto",
            "forecast_days": FORECAST_DAYS,
        }
    )
    payload = get_json(f"{FORECAST_URL}?{query}")
    daily = payload.get("daily")
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        raise WeatherServiceError("The forecast service returned incomplete daily data.")
    if len(daily["time"]) != FORECAST_DAYS:
        raise WeatherServiceError(
            f"The forecast service returned {len(daily['time'])} days instead of "
            f"the requested {FORECAST_DAYS}."
        )
    return payload


def daily_value(daily, field, day_index):
    values = daily.get(field)
    if isinstance(values, list) and day_index < len(values):
        return values[day_index]
    return None


def format_number(value, unit, decimals=1):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:.{decimals}f}{unit}"
    # Keep missing service values visible instead of guessing them.
    return "N/A"


def format_date(value):
    try:
        parsed_date = date.fromisoformat(value)
    except (TypeError, ValueError):
        return str(value)
    return parsed_date.strftime("%A, %d %B %Y")


def print_forecast(location, payload):
    """Print the requested daily weather fields in a readable format."""
    daily = payload["daily"]
    units = payload.get("daily_units", {})
    print(f"\n{FORECAST_DAYS}-day forecast for {location_label(location)}")
    print(f"Timezone: {payload.get('timezone', 'local time')}")
    print(
        "Units: temperature C; "
        f"precipitation {units.get('precipitation_sum', 'mm')}; "
        f"maximum wind {units.get('wind_speed_10m_max', 'km/h')}"
    )

    measures = (
        ("Precipitation chance", "precipitation_probability_max", "%", 0),
        ("Precipitation total", "precipitation_sum", " mm", 1),
        ("Maximum wind", "wind_speed_10m_max", " km/h", 1),
    )
    for day_index, forecast_date in enumerate(daily["time"]):
        code = daily_value(daily, "weather_code", day_index)
        try:
            description = WEATHER_DESCRIPTIONS.get(int(code), f"Unknown conditions (code {code})")
        except (TypeError, ValueError):
            description = "Conditions unavailable"

        print(f"\n{format_date(forecast_date)}")
        print(f"  Conditions: {description}")
        print(
            "  High / low: "
            f"{format_number(daily_value(daily, 'temperature_2m_max', day_index), ' C')} / "
            f"{format_number(daily_value(daily, 'temperature_2m_min', day_index), ' C')}"
        )
        for label, field, unit, decimals in measures:
            value = format_number(daily_value(daily, field, day_index), unit, decimals)
            print(f"  {label}: {value}")


def main():
    try:
        location_name = input(
            "Enter a city or postal code (add country to narrow results): "
        ).strip()
        if not location_name:
            print("Please enter a location.", file=sys.stderr)
            return 2

        locations = search_locations(location_name)
        if not locations:
            print(f"No matching locations found for {location_name!r}.", file=sys.stderr)
            return 1

        location = choose_location(locations)
        payload = get_forecast(location)
        print_forecast(location, payload)
        return 0
    except WeatherServiceError as error:
        print(f"Weather lookup failed: {error}", file=sys.stderr)
        return 1
    except EOFError:
        print("Input ended before a location could be selected.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
