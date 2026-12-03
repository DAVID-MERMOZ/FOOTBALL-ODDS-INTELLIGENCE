"""Offline result audit. Live fixture/result synchronization is run by main.py."""
import json
from database import connect

def verify_results():
    conn = connect()
    try:
        row = conn.execute("""SELECT
          COUNT(*) AS total,
          SUM(CASE WHEN status_short IN ('FT','AET','PEN') AND result_verified_at IS NOT NULL THEN 1 ELSE 0 END) AS verified,
          SUM(CASE WHEN status_short IN ('PST','CANC','ABD','AWD','WO') THEN 1 ELSE 0 END) AS excluded
          FROM fixtures""").fetchone()
        report = dict(row)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return report
    finally:
        conn.close()

if __name__ == "__main__":
    verify_results()
