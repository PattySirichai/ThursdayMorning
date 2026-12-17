# email_report.py - check 4 results, save to test_results.txt, email via Outlook
import csv, json, time
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).parent  # the football_monitor folder


def check(ok):
    return "Pass" if ok else "Fail"


def send_report():
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1) Load config.json
    try:
        config = json.loads((FOLDER / "config.json").read_text(encoding="utf-8"))
    except Exception:
        config = {}

    # 2) Read matches from the CSV report
    csv_file = FOLDER / "football_report.csv"
    rows = []
    if csv_file.exists():
        with open(csv_file, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

    # 3) Report file created in the last 5 minutes?
    report = FOLDER / config.get("output_file", "football_report.txt")
    report_ok = report.exists() and time.time() - report.stat().st_mtime < 300

    # 4) Every row contains the team filter (empty filter = Pass)
    team = config.get("team_filter", "").lower()
    team_ok = all(team in " ".join(r.values()).lower() for r in rows)

    results = {
        "API returned data": check(len(rows) > 0),
        "Report created": check(report_ok),
        "Team filter worked": check(team_ok),
        "Configuration loaded": check(bool(config)),
    }

    # Save results to test_results.txt (append each run)
    with open(FOLDER / "test_results.txt", "a", encoding="utf-8") as f:
        f.write(f"\nRun: {now}\n")
        for name, result in results.items():
            f.write(f"{name:<22} {result}\n")
    print("Test results saved to test_results.txt")

    # Build the HTML table for the email
    rows_html = "".join(
        f"<tr><td>{n}</td><td style='color:{'green' if r == 'Pass' else 'red'}'><b>{r}</b></td></tr>"
        for n, r in results.items()
    )
    html = (
        f"<p>Run date/time: <b>{now}</b></p>"
        "<table border='1' cellpadding='6' style='border-collapse:collapse'>"
        "<tr style='background:#7fcfa8'><th>Test</th><th>Pass/Fail</th></tr>"
        f"{rows_html}</table>"
    )

    # Send the email through Outlook (only if send_email is true)
    if config.get("send_email"):
        try:
            import win32com.client
            mail = win32com.client.Dispatch("Outlook.Application").CreateItem(0)
            mail.To = config["email_to"]
            status = "PASS" if "Fail" not in results.values() else "FAIL"
            mail.Subject = f"Football Monitor - {status} - {now}"
            mail.HTMLBody = html
            mail.Send()
            print("Email sent to", config["email_to"])
        except Exception as err:
            print("Email failed:", err)


if __name__ == "__main__":
    send_report()