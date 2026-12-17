# run_all_tests.py - run all Part 6 test cases + a normal run, email one summary
import csv, json, shutil, subprocess, sys
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).parent
CONFIG = FOLDER / "config.json"
BACKUP = FOLDER / "config_backup.json"
SCRIPT = FOLDER / "football_monitor.py"
CSV_FILE = FOLDER / "football_report.csv"


def run_with(changes):
    """Run football_monitor.py with temporary config changes."""
    config = json.loads(BACKUP.read_text(encoding="utf-8"))
    config.update(changes)
    config["send_email"] = False  # no email for each single run
    CONFIG.write_text(json.dumps(config, indent=4), encoding="utf-8")
    result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    rows = []
    if CSV_FILE.exists():
        with open(CSV_FILE, encoding="utf-8") as f:
            rows = [" ".join(r.values()).lower() for r in csv.DictReader(f)]
    return result.returncode, rows


def table(headers, rows):
    """Build an HTML table. The last value in each row is True/False."""
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = ""
    for row in rows:
        *cells, ok = row
        tds = "".join(f"<td>{c}</td>" for c in cells)
        colour = "green" if ok else "red"
        body += f"<tr>{tds}<td style='color:{colour}'><b>{'Pass' if ok else 'Fail'}</b></td></tr>"
    return ("<table border='1' cellpadding='6' style='border-collapse:collapse'>"
            f"<tr style='background:#7fcfa8'>{head}</tr>{body}</table>")


def main():
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    shutil.copy(CONFIG, BACKUP)  # keep the original config safe
    results = []
    checks = []
    try:
        # 1) Scottish league
        code, rows = run_with({"leagues": ["sco.1"], "team_filter": ""})
        ok = code == 0 and len(rows) > 0 and all("sco.1" in r for r in rows)
        results.append(("Scottish league", "sco.1 matches only", f"{len(rows)} matches", ok))

        # 2) English league
        code, rows = run_with({"leagues": ["eng.1"], "team_filter": ""})
        ok = code == 0 and len(rows) > 0 and all("eng.1" in r for r in rows)
        results.append(("English league", "eng.1 matches only", f"{len(rows)} matches", ok))

        # 3) Valid team
        code, rows = run_with({"leagues": ["sco.1"], "team_filter": "Celtic"})
        ok = code == 0 and all("celtic" in r for r in rows)
        results.append(("Valid team (Celtic)", "Only Celtic matches", f"{len(rows)} Celtic matches", ok))

        # 4) Invalid team
        code, rows = run_with({"leagues": ["sco.1"], "team_filter": "Zzzz FC"})
        ok = code == 0 and len(rows) == 0
        results.append(("Invalid team (Zzzz FC)", "0 matches, no crash", f"{len(rows)} matches, exit {code}", ok))

        # 5) Missing configuration file
        CONFIG.unlink()
        result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        ok = result.returncode != 0
        results.append(("Missing config file", "Error logged, script stops", f"exit code {result.returncode}", ok))

        # 6) Normal run with the original settings (the 4 standard checks)
        code, rows = run_with({})
        team = json.loads(BACKUP.read_text(encoding="utf-8")).get("team_filter", "").lower()
        report = FOLDER / "football_report.txt"
        checks = [
            ("API returned data", len(rows) > 0),
            ("Report created", code == 0 and report.exists()),
            ("Team filter worked", all(team in r for r in rows)),
            ("Configuration loaded", code == 0),
        ]
    finally:
        shutil.copy(BACKUP, CONFIG)  # always restore the original config
        BACKUP.unlink()

    passed = sum(1 for r in results if r[3]) + sum(1 for c in checks if c[1])
    total = len(results) + len(checks)
    summary = f"{passed}/{total} passed"

    # Save to test_results.txt
    with open(FOLDER / "test_results.txt", "a", encoding="utf-8") as f:
        f.write(f"\nFull test run: {now} - {summary}\n")
        for name, expected, actual, ok in results:
            f.write(f"{name:<24} {'Pass' if ok else 'Fail':<5} {actual}\n")
        for name, ok in checks:
            f.write(f"{name:<24} {'Pass' if ok else 'Fail'}\n")
    print(f"All tests finished: {summary}")

    # Build one email with both tables
    html = (
        f"<p>Run date/time: <b>{now}</b><br>Result: <b>{summary}</b></p>"
        "<h3>1. Test cases (Part 6)</h3>"
        + table(["Test case", "Expected", "Actual", "Pass/Fail"], results)
        + "<h3>2. Normal run checks</h3>"
        + table(["Test", "Pass/Fail"], checks)
    )

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    try:
        import win32com.client
        mail = win32com.client.Dispatch("Outlook.Application").CreateItem(0)
        mail.To = config["email_to"]
        mail.Subject = f"Football Monitor - Full Test Run - {summary} - {now}"
        mail.HTMLBody = html
        mail.Send()
        print("Summary email sent to", config["email_to"])
    except Exception as err:
        print("Email failed:", err)


if __name__ == "__main__":
    main()