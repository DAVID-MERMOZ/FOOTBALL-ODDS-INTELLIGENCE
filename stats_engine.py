from datetime import datetime, timezone, timedelta
from database import connect

FINAL = ("FT", "AET", "PEN")

def report_rows(min_collection_days=20):
    conn = connect()
    try:
        first = conn.execute("SELECT MIN(captured_at) AS first_seen FROM odds_snapshots").fetchone()["first_seen"]
        if not first:
            return {"ready": False, "reason": "Aucune cote collectée.", "rows": []}
        start = datetime.fromisoformat(first.replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - start).total_seconds() / 86400
        if age_days <= min_collection_days:
            return {"ready": False, "reason": f"Collecte depuis {age_days:.1f} jours; seuil strictement supérieur à 20 jours.", "rows": []}

        # For each fixture/bookmaker/market/selection, use only the latest pre-kickoff quote.
        # This preserves multiple snapshots but prevents one match being counted several times.
        rows = conn.execute("""
        WITH ranked AS (
          SELECT o.*, f.league_name, f.country, f.kickoff_utc, f.result_1x2,
                 f.result_btts, f.status_short,
                 ROW_NUMBER() OVER (
                   PARTITION BY o.fixture_id, COALESCE(o.bookmaker_id, -1), o.bookmaker_name, o.market_key, o.selection
                   ORDER BY o.captured_at DESC, o.id DESC
                 ) AS rn
          FROM odds_snapshots o
          JOIN fixtures f ON f.fixture_id=o.fixture_id
          WHERE f.status_short IN ('FT','AET','PEN')
            AND f.result_verified_at IS NOT NULL
            AND datetime(o.captured_at) < datetime(f.kickoff_utc)
        )
        SELECT league_name, country, bookmaker_id, bookmaker_name, market_key, selection,
               COUNT(*) AS sample_size,
               ROUND(AVG(odd), 4) AS average_odds,
               SUM(CASE
                 WHEN market_key='1X2' AND selection=result_1x2 THEN 1
                 WHEN market_key='BTTS' AND selection=result_btts THEN 1
                 ELSE 0 END) AS wins
        FROM ranked
        WHERE rn=1
        GROUP BY league_name, country, bookmaker_id, bookmaker_name, market_key, selection
        ORDER BY league_name, bookmaker_name, market_key, selection
        """).fetchall()
        output = []
        for r in rows:
            d = dict(r)
            d["observed_success_pct"] = round(100 * d["wins"] / d["sample_size"], 2) if d["sample_size"] else None
            output.append(d)
        return {"ready": True, "collection_days": round(age_days, 1), "rows": output}
    finally:
        conn.close()

if __name__ == "__main__":
    import json
    print(json.dumps(report_rows(), ensure_ascii=False, indent=2))
