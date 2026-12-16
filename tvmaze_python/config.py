"""Load and validate settings shared by the TVmaze Python applications."""

import json
import os
import re
from pathlib import Path


CONFIG_FILE = Path(__file__).with_name("config.json")
PROJECT_ROOT = CONFIG_FILE.resolve().parent.parent


def _read_config():
    try:
        with CONFIG_FILE.open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not load configuration from {CONFIG_FILE}: {error}") from error
    if not isinstance(config, dict):
        raise ValueError("The TVmaze configuration must be a JSON object.")
    return config


def _get_section(config, section_name):
    section = config.get(section_name)
    if not isinstance(section, dict):
        raise ValueError(f"Configuration section '{section_name}' must be an object.")
    return section


def _get_string(section, section_name, key):
    value = section.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"'{section_name}.{key}' must be a non-empty string.")
    return value


def _get_integer(section, section_name, key):
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"'{section_name}.{key}' must be an integer.")
    return value


def _get_string_list(section, section_name, key):
    value = section.get(key)
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise ValueError(f"'{section_name}.{key}' must be a list of non-empty strings.")
    return tuple(value)


_CONFIG = _read_config()
_API = _get_section(_CONFIG, "tvmaze_api")
_PATHS = _get_section(_CONFIG, "paths")
_SEARCH = _get_section(_CONFIG, "search")
_EXPORT = _get_section(_CONFIG, "export")
_UI_TESTS = _get_section(_CONFIG, "ui_tests")
_SERVER = _get_section(_CONFIG, "server")

API_BASE = _get_string(_API, "tvmaze_api", "base_url")
API_TIMEOUT_SECONDS = _get_integer(_API, "tvmaze_api", "timeout_seconds")
API_USER_AGENT = _get_string(_API, "tvmaze_api", "user_agent")

ASSET_DIRECTORY = PROJECT_ROOT / _get_string(
    _PATHS, "paths", "assets_directory"
)
OUTPUT_DIRECTORY = PROJECT_ROOT / _get_string(
    _PATHS, "paths", "output_directory"
)
UI_TEST_RESULTS_DIRECTORY = PROJECT_ROOT / _get_string(
    _PATHS, "paths", "ui_test_results_directory"
)
UI_TEST_NOTIFICATION_SUBDIRECTORY = Path(
    _get_string(_PATHS, "paths", "ui_test_notification_subdirectory")
)
if (
    UI_TEST_NOTIFICATION_SUBDIRECTORY.is_absolute()
    or ".." in UI_TEST_NOTIFICATION_SUBDIRECTORY.parts
):
    raise ValueError(
        "'paths.ui_test_notification_subdirectory' must stay inside OneDrive."
    )
ONEDRIVE_SYNC_ROOT = (
    os.environ.get("OneDriveCommercial") or os.environ.get("OneDrive")
)
UI_TEST_NOTIFICATION_DIRECTORY = (
    Path(ONEDRIVE_SYNC_ROOT) / UI_TEST_NOTIFICATION_SUBDIRECTORY
    if ONEDRIVE_SYNC_ROOT
    else None
)

ALLOWED_COUNTRIES = frozenset(_get_string_list(_SEARCH, "search", "allowed_countries"))
DATE_PATTERN = re.compile(_get_string(_SEARCH, "search", "date_pattern"))
PAGE_PATTERN = re.compile(_get_string(_SEARCH, "search", "page_pattern"))
SHOW_ID_PATTERN = re.compile(_get_string(_SEARCH, "search", "show_id_pattern"))
SUPPORTED_EMBED = _get_string(_SEARCH, "search", "supported_embed")
MAX_SEARCH_TEXT_LENGTH = _get_integer(
    _SEARCH, "search", "max_search_text_length"
)
HIGH_RATING_THRESHOLD = _get_integer(_SEARCH, "search", "high_rating_threshold")
SEARCH_HIGHLIGHT_MESSAGES = _get_string_list(
    _SEARCH, "search", "highlight_messages"
)

CSV_FIELDS = _get_string_list(_EXPORT, "export", "csv_fields")
RUN_TIMESTAMP_FORMAT = _get_string(_EXPORT, "export", "run_timestamp_format")
SUMMARY_TIMESTAMP_FORMAT = _get_string(
    _EXPORT, "export", "summary_timestamp_format"
)
UI_TEST_SEARCH_TERM = _get_string(_UI_TESTS, "ui_tests", "search_term")
UI_TEST_RESULTS_FOLDER_PREFIX = _get_string(
    _UI_TESTS, "ui_tests", "results_folder_prefix"
)
UI_TEST_RESULTS_TIMESTAMP_FORMAT = _get_string(
    _UI_TESTS, "ui_tests", "results_folder_timestamp_format"
)
if any(character in UI_TEST_RESULTS_FOLDER_PREFIX for character in '\\/:*?"<>|'):
    raise ValueError("The UI test results folder prefix must be a valid Windows folder name.")

SERVER_HOST = _get_string(_SERVER, "server", "host")
DEFAULT_SERVER_PORT = _get_integer(_SERVER, "server", "default_port")
MIN_SERVER_PORT = _get_integer(_SERVER, "server", "minimum_port")
MAX_SERVER_PORT = _get_integer(_SERVER, "server", "maximum_port")
MAX_UI_TEST_LOG_BYTES = _get_integer(
    _SERVER, "server", "max_ui_test_log_bytes"
)
MAX_UI_TEST_REPORT_BYTES = _get_integer(
    _SERVER, "server", "max_ui_test_report_bytes"
)

if not MIN_SERVER_PORT <= DEFAULT_SERVER_PORT <= MAX_SERVER_PORT:
    raise ValueError("The default server port must be within the configured port range.")
if MAX_UI_TEST_LOG_BYTES <= 0:
    raise ValueError("The UI test log size limit must be positive.")
if MAX_UI_TEST_REPORT_BYTES <= 0:
    raise ValueError("The UI test report size limit must be positive.")
