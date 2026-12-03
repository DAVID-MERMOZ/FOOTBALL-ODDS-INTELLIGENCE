import csv
from pathlib import Path
from stats_engine import report_rows

def export_csv(path="reports/football_odds_statistics.csv"):
    report = report_rows()
    if not report["ready"]:
        print(report["reason"])
        return False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    rows = report["rows"]
    if not rows:
        print("Aucune statistique exploitable.")
        return False
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Rapport exporté: {path}")
    return True

if __name__ == "__main__":
    export_csv()
