"""Serve the shared TVmaze guide through a small, standard-library Python proxy."""

import argparse
import json
import os
import shutil
import tempfile
import webbrowser
from datetime import date, datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

if __package__:
    from .config import (
        API_BASE,
        ALLOWED_COUNTRIES,
        ASSET_DIRECTORY,
        CONFIG_FILE,
        DATE_PATTERN,
        DEFAULT_SERVER_PORT,
        HIGH_RATING_THRESHOLD,
        MAX_UI_TEST_LOG_BYTES,
        MAX_UI_TEST_REPORT_BYTES,
        MAX_SEARCH_TEXT_LENGTH,
        MAX_SERVER_PORT,
        MIN_SERVER_PORT,
        PAGE_PATTERN,
        SERVER_HOST,
        SHOW_ID_PATTERN,
        SUPPORTED_EMBED,
        UI_TEST_RESULTS_DIRECTORY,
        UI_TEST_RESULTS_FOLDER_PREFIX,
        UI_TEST_RESULTS_TIMESTAMP_FORMAT,
        UI_TEST_NOTIFICATION_DIRECTORY,
        UI_TEST_SEARCH_TERM,
    )
    from .export_search import run_export
    from .tvmaze_common import (
        TVMazeServiceError,
        get_search_highlights,
        request_tvmaze_json,
    )
else:
    from config import (
        API_BASE,
        ALLOWED_COUNTRIES,
        ASSET_DIRECTORY,
        CONFIG_FILE,
        DATE_PATTERN,
        DEFAULT_SERVER_PORT,
        HIGH_RATING_THRESHOLD,
        MAX_UI_TEST_LOG_BYTES,
        MAX_UI_TEST_REPORT_BYTES,
        MAX_SEARCH_TEXT_LENGTH,
        MAX_SERVER_PORT,
        MIN_SERVER_PORT,
        PAGE_PATTERN,
        SERVER_HOST,
        SHOW_ID_PATTERN,
        SUPPORTED_EMBED,
        UI_TEST_RESULTS_DIRECTORY,
        UI_TEST_RESULTS_FOLDER_PREFIX,
        UI_TEST_RESULTS_TIMESTAMP_FORMAT,
        UI_TEST_NOTIFICATION_DIRECTORY,
        UI_TEST_SEARCH_TERM,
    )
    from export_search import run_export
    from tvmaze_common import (
        TVMazeServiceError,
        get_search_highlights,
        request_tvmaze_json,
    )

UI_TEST_RUNS = {}
UI_TEST_RUNS_LOCK = Lock()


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
        if len(search_text) > MAX_SEARCH_TEXT_LENGTH:
            raise ValueError(
                f"Search keyword must be {MAX_SEARCH_TEXT_LENGTH} characters or fewer."
            )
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
        if embedded and embedded != [SUPPORTED_EMBED]:
            raise ValueError(f"Only the '{SUPPORTED_EMBED}' embed is supported.")
        endpoint = f"{API_BASE}/shows/{show_match.group(1)}"
        return f"{endpoint}?embed={SUPPORTED_EMBED}" if embedded else endpoint

    return None


def clean_report_text(value, limit):
    """Keep report fields readable and bounded before writing them to disk."""
    return " ".join(value.split())[:limit]


def build_ui_test_report(results):
    """Format validated UI test results as a checklist and issue record."""
    passed = sum(result["status"] == "PASS" for result in results)
    failed = sum(result["status"] == "FAIL" for result in results)
    skipped = sum(result["status"] == "SKIP" for result in results)
    overall = "PASS" if failed == 0 else "FAIL"
    lines = [
        "TVmaze UI test report",
        f"Generated (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"Overall: {overall} ({passed} passed, {failed} failed, {skipped} skipped)",
        "",
        "Checklist and test results:",
    ]
    for result in results:
        lines.extend(
            [
                f"- [{result['status']}] {result['name']}",
                f"  Result: {result['message']}",
                f"  Issue found: {result['issue']}",
                f"  Resolution: {result['resolution']}",
            ]
        )
    lines.extend(
        [
            "",
            "A configured OneDrive sync folder receives a copy for Power Automate email notification.",
            "Failed checks are not automatically repaired; the issue and follow-up are recorded above.",
        ]
    )
    return overall, passed, failed, skipped, "\n".join(lines) + "\n"


def copy_ui_test_report_to_onedrive(report_path):
    """Atomically place a report in the OneDrive folder monitored by Power Automate."""
    if UI_TEST_NOTIFICATION_DIRECTORY is None:
        return None, "The OneDrive sync folder was not detected."

    notification_directory = UI_TEST_NOTIFICATION_DIRECTORY
    temporary_path = None
    try:
        notification_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        notification_path = notification_directory / (
            f"ui_test_report_{timestamp}_{uuid4().hex[:8]}.txt"
        )
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".tvmaze-ui-test-",
            suffix=".tmp",
            dir=notification_directory.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = temporary_file.name
            with report_path.open("rb") as source_file:
                shutil.copyfileobj(source_file, temporary_file)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, notification_path)
    except OSError as error:
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.unlink(temporary_path)
            except OSError as cleanup_error:
                print(
                    f"[UI TEST] Could not remove temporary OneDrive report "
                    f"{temporary_path}: {cleanup_error}",
                    flush=True,
                )
        return None, str(error)

    return str(notification_path.resolve()), None


def create_ui_test_run_directory():
    """Create a unique, timestamped directory for one browser test run."""
    UI_TEST_RESULTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime(UI_TEST_RESULTS_TIMESTAMP_FORMAT)
    base_name = f"{UI_TEST_RESULTS_FOLDER_PREFIX} {timestamp}"
    suffix = 1
    while True:
        folder_name = base_name if suffix == 1 else f"{base_name} ({suffix})"
        run_directory = UI_TEST_RESULTS_DIRECTORY / folder_name
        try:
            run_directory.mkdir()
            break
        except FileExistsError:
            suffix += 1

    run_id = uuid4().hex
    with UI_TEST_RUNS_LOCK:
        UI_TEST_RUNS[run_id] = run_directory
    return run_id, run_directory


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

        if parsed_url.path == "/api/ui-tests/config":
            self.send_json(
                200,
                {
                    "configFileExists": CONFIG_FILE.is_file(),
                    "configLoaded": True,
                    "searchTerm": UI_TEST_SEARCH_TERM,
                    "ratingThreshold": HIGH_RATING_THRESHOLD,
                    "resultsDirectoryRoot": str(UI_TEST_RESULTS_DIRECTORY.resolve()),
                    "resultsFolderPrefix": UI_TEST_RESULTS_FOLDER_PREFIX,
                    "notificationDirectoryConfigured": (
                        UI_TEST_NOTIFICATION_DIRECTORY is not None
                    ),
                    "notificationDirectory": (
                        str(UI_TEST_NOTIFICATION_DIRECTORY.resolve())
                        if UI_TEST_NOTIFICATION_DIRECTORY is not None
                        else None
                    ),
                },
            )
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

    def do_POST(self):
        """Receive UI test logs, reports, and the UI-triggered export check."""
        path = urlsplit(self.path).path
        if path not in {
            "/api/ui-tests/start",
            "/api/ui-tests/log",
            "/api/ui-tests/report",
            "/api/export/search",
        }:
            self.send_json(404, {"error": "Unknown POST endpoint."})
            return

        max_body_bytes = MAX_UI_TEST_REPORT_BYTES if path == "/api/ui-tests/report" else MAX_UI_TEST_LOG_BYTES
        payload = self.read_json_body(max_body_bytes)
        if payload is None:
            return

        if path == "/api/ui-tests/start":
            self.handle_ui_test_start(payload)
        elif path == "/api/ui-tests/log":
            self.handle_ui_test_log(payload)
        elif path == "/api/ui-tests/report":
            self.handle_ui_test_report(payload)
        else:
            self.handle_ui_test_export(payload)

    def handle_ui_test_start(self, payload):
        """Create a run-specific results folder and return its opaque run ID."""
        if payload:
            self.send_json(400, {"error": "The test run start request must be empty."})
            return
        try:
            run_id, run_directory = create_ui_test_run_directory()
        except OSError as error:
            self.send_json(500, {"error": f"Could not create the UI test results folder: {error}"})
            return

        self.send_json(
            200,
            {
                "runId": run_id,
                "folderName": run_directory.name,
                "resultsDirectory": str(run_directory.resolve()),
            },
        )

    def get_ui_test_run(self, payload):
        """Resolve a run ID only if this server created it."""
        run_id = payload.get("runId")
        if not isinstance(run_id, str) or not run_id:
            self.send_json(400, {"error": "A valid UI test run ID is required."})
            return None
        with UI_TEST_RUNS_LOCK:
            run_directory = UI_TEST_RUNS.get(run_id)
        if run_directory is None:
            self.send_json(400, {"error": "The UI test run is unknown or has already finished."})
            return None
        return run_id, run_directory

    def read_json_body(self, max_body_bytes):
        """Read a size-limited JSON object from the current request."""
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            self.send_json(411, {"error": "Content-Length is required."})
            return None
        try:
            body_length = int(content_length)
        except ValueError:
            self.send_json(400, {"error": "Invalid Content-Length."})
            return None
        if body_length <= 0:
            self.send_json(400, {"error": "A JSON request body is required."})
            return None
        if body_length > max_body_bytes:
            self.send_json(413, {"error": "The JSON request body is too large."})
            return None

        try:
            payload = json.loads(self.rfile.read(body_length))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"error": "The request body must be valid JSON."})
            return None
        if not isinstance(payload, dict):
            self.send_json(400, {"error": "The JSON request body must be an object."})
            return None
        return payload

    def handle_ui_test_log(self, payload):
        """Validate one UI test log message and print it in the server terminal."""
        status = payload.get("status")
        message = payload.get("message")
        if not isinstance(status, str) or status not in {
            "START",
            "PASS",
            "FAIL",
            "SKIP",
            "SUMMARY",
        }:
            self.send_json(400, {"error": "Unsupported UI test result status."})
            return
        if not isinstance(message, str) or not message.strip():
            self.send_json(400, {"error": "A non-empty result message is required."})
            return

        safe_message = clean_report_text(message, 300)
        print(f"[UI TEST] {status}: {safe_message}", flush=True)
        self.send_json(200, {"logged": True})

    def handle_ui_test_report(self, payload):
        """Validate and save the complete checklist, issues, and resolutions."""
        run = self.get_ui_test_run(payload)
        if run is None:
            return
        run_id, run_directory = run

        raw_results = payload.get("results")
        if not isinstance(raw_results, list) or not raw_results or len(raw_results) > 50:
            self.send_json(400, {"error": "Provide between 1 and 50 test results."})
            return

        results = []
        for item in raw_results:
            if not isinstance(item, dict):
                self.send_json(400, {"error": "Each test result must be an object."})
                return
            status = item.get("status")
            fields = {}
            for key, limit in (
                ("name", 120),
                ("message", 800),
                ("issue", 800),
                ("resolution", 800),
            ):
                value = item.get(key)
                if not isinstance(value, str) or not value.strip():
                    self.send_json(400, {"error": f"Each result needs a non-empty '{key}'."})
                    return
                fields[key] = clean_report_text(value, limit)
            if not isinstance(status, str) or status not in {
                "PASS",
                "FAIL",
                "SKIP",
            }:
                self.send_json(400, {"error": "Unsupported test result status."})
                return
            results.append({"status": status, **fields})

        overall, passed, failed, skipped, report = build_ui_test_report(results)
        report_path = run_directory / "ui_test_report.txt"
        try:
            report_path.write_text(report, encoding="utf-8")
        except OSError as error:
            self.send_json(500, {"error": f"Could not save the UI test report: {error}"})
            return

        notification_file_path, notification_error = (
            copy_ui_test_report_to_onedrive(report_path)
        )
        if notification_file_path:
            handoff_message = (
                f"OneDrive email notification file created: {notification_file_path}"
            )
        else:
            handoff_message = (
                "OneDrive email notification file was not created: "
                f"{notification_error}"
            )
        print(f"[UI TEST] {handoff_message}", flush=True)
        try:
            with report_path.open("a", encoding="utf-8") as report_file:
                report_file.write(f"\n{handoff_message}\n")
        except OSError as error:
            print(
                f"[UI TEST] Could not append notification status to report: {error}",
                flush=True,
            )

        with UI_TEST_RUNS_LOCK:
            UI_TEST_RUNS.pop(run_id, None)
        self.send_json(
            200,
            {
                "overall": overall,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "reportFile": report_path.name,
                "reportPath": str(report_path.resolve()),
                "resultsDirectory": str(run_directory.resolve()),
                "notificationFilePath": notification_file_path,
                "notificationError": notification_error,
            },
        )

    def handle_ui_test_export(self, payload):
        """Run the same configured exporter used by the command-line app."""
        run = self.get_ui_test_run(payload)
        if run is None:
            return
        _, run_directory = run
        search_term = payload.get("searchTerm")
        try:
            result = run_export(search_term, output_directory=run_directory)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return
        except OSError as error:
            self.send_json(500, {"error": f"Could not save export files: {error}"})
            return

        if "error" in result:
            self.send_json(502, result)
            return
        self.send_json(200, result)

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
        default=DEFAULT_SERVER_PORT,
        help=f"Local port (default: {DEFAULT_SERVER_PORT}).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Start the server without opening a browser.",
    )
    arguments = parser.parse_args()
    if not MIN_SERVER_PORT <= arguments.port <= MAX_SERVER_PORT:
        parser.error(
            f"--port must be between {MIN_SERVER_PORT} and {MAX_SERVER_PORT}."
        )

    try:
        server = ThreadingHTTPServer(
            (SERVER_HOST, arguments.port),
            TVMazeRequestHandler,
        )
    except OSError as error:
        parser.error(f"Could not start the local server: {error}")

    with server:
        guide_url = f"http://{SERVER_HOST}:{server.server_port}/?backend=python"
        print(f"TVmaze Python guide is running at {guide_url}")
        print("Press Ctrl+C to stop the server.")
        if not arguments.no_browser:
            webbrowser.open(guide_url, new=1)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nTVmaze Python guide stopped.")


if __name__ == "__main__":
    main()
