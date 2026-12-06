"""Betclic-only descriptive statistics with strict sample and snapshot gates."""
from datetime import datetime, timezone
from database import connect

FINAL = ("FT", "AET", "PEN")
MIN_VERIFIED_RESULTS = 30
MAX_SOURCE_AGE_HOURS = 24


def report_rows(min_collection_days=20, min_verified_results=MIN_VERIFIED_RESULTS):
    conn = connect()
    try:
        first = conn.execute("""
            SELECT MIN(captured_at) AS first_seen
            FROM odds_snapshots
            WHERE bookmaker_key='betclic_fr' AND source_provider IN ('the_odds_api','betclic_public_api')
        """).fetchone()["first_seen"]
        if not first:
            return {"ready": False, "status": "INSUFFICIENT_SAMPLE",
                    "reason": "Aucune cote Betclic identifiée canoniquement.", "rows": []}
        start = datetime.fromisoformat(first.replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - start).total_seconds() / 86400
        verified = conn.execute("""
            SELECT COUNT(DISTINCT f.fixture_id)
            FROM fixtures f
            WHERE f.status_short IN ('FT','AET','PEN')
              AND f.result_verified_at IS NOT NULL
              AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
              AND f.result_1x2 IS NOT NULL AND f.result_btts IS NOT NULL
              AND EXISTS (
                SELECT 1
                FROM odds_snapshots o
                WHERE o.fixture_id=f.fixture_id
                  AND o.bookmaker_key='betclic_fr'
                  AND o.source_provider IN ('the_odds_api','betclic_public_api')
                  AND o.phase IN ('J_MINUS_1','H_MINUS_5','H_MINUS_1')
                GROUP BY o.fixture_id,o.bookmaker_key,o.source_provider,o.phase,o.captured_at
                HAVING COUNT(DISTINCT CASE
                         WHEN o.market_key='1X2' AND o.selection IN ('1','X','2')
                         THEN o.selection END)=3
                   AND COUNT(DISTINCT CASE
                         WHEN o.market_key='BTTS' AND o.selection IN ('YES','NO')
                         THEN o.selection END)=2
              )
        """).fetchone()[0]
        if age_days <= min_collection_days or verified < min_verified_results:
            reasons = []
            if age_days <= min_collection_days:
                reasons.append("collecte Betclic depuis %.1f jours (seuil > %s)" % (age_days, min_collection_days))
            if verified < min_verified_results:
                reasons.append("%s résultats Betclic vérifiés (minimum %s)" % (verified, min_verified_results))
            return {"ready": False, "status": "INSUFFICIENT_SAMPLE",
                    "collection_days": round(age_days, 1),
                    "verified_betclic_results": verified,
                    "minimum_verified_results": min_verified_results,
                    "reason": "; ".join(reasons), "rows": []}

        rows = conn.execute("""
        WITH eligible AS (
          SELECT o.*, f.league_name, f.country, f.kickoff_utc,
                 f.result_1x2, f.result_btts
          FROM odds_snapshots o
          JOIN fixtures f ON f.fixture_id=o.fixture_id
          WHERE o.bookmaker_key='betclic_fr'
            AND o.source_provider IN ('the_odds_api','betclic_public_api')
            AND o.phase IN ('J_MINUS_1','H_MINUS_5','H_MINUS_1')
            AND f.status_short IN ('FT','AET','PEN')
            AND f.result_verified_at IS NOT NULL
            AND datetime(o.captured_at) < datetime(f.kickoff_utc)
            AND o.source_updated_at IS NOT NULL
            AND datetime(o.source_updated_at) >= datetime(o.captured_at, '-24 hours')
            AND datetime(o.source_updated_at) <= datetime(o.captured_at, '+5 minutes')
        ),
        complete_captures AS (
          SELECT fixture_id, bookmaker_key, source_provider, phase, captured_at
          FROM eligible
          GROUP BY fixture_id, bookmaker_key, source_provider, phase, captured_at
          HAVING COUNT(DISTINCT CASE
                   WHEN market_key='1X2' AND selection IN ('1','X','2')
                   THEN selection END)=3
             AND COUNT(DISTINCT CASE
                   WHEN market_key='BTTS' AND selection IN ('YES','NO')
                   THEN selection END)=2
        ),
        ranked AS (
          SELECT e.*,
                 ROW_NUMBER() OVER (
                   PARTITION BY e.fixture_id,e.bookmaker_key,e.source_provider,e.market_key,e.selection
                   ORDER BY e.captured_at DESC
                 ) AS rn
          FROM eligible e
          JOIN complete_captures v
            ON v.fixture_id=e.fixture_id
           AND v.bookmaker_key=e.bookmaker_key
           AND v.source_provider=e.source_provider
           AND v.phase=e.phase
           AND v.captured_at=e.captured_at
        )
        SELECT league_name,country,bookmaker_key,bookmaker_name,source_provider,source_timestamp_kind,market_key,selection,
               COUNT(*) AS sample_size,
               ROUND(AVG(odd),4) AS average_odds,
               SUM(CASE
                 WHEN market_key='1X2' AND selection=result_1x2 THEN 1
                 WHEN market_key='BTTS' AND selection=result_btts THEN 1
                 ELSE 0 END) AS wins
        FROM ranked
        WHERE rn=1
        GROUP BY league_name,country,bookmaker_key,bookmaker_name,source_provider,source_timestamp_kind,market_key,selection
        ORDER BY league_name,market_key,selection
        """).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["observed_success_pct"] = round(100 * item["wins"] / item["sample_size"], 2) if item["sample_size"] else None
            output.append(item)
        if not output:
            return {"ready": False, "status": "INSUFFICIENT_SAMPLE",
                    "collection_days": round(age_days, 1),
                    "verified_betclic_results": verified,
                    "reason": "Aucun snapshot Betclic complet, synchronisé et frais.", "rows": []}
        return {"ready": True, "status": "DESCRIPTIVE_ONLY",
                "collection_days": round(age_days, 1),
                "verified_betclic_results": verified,
                "source_max_age_hours": MAX_SOURCE_AGE_HOURS,
                "rows": output}
    finally:
        conn.close()


if __name__ == "__main__":
    import json
    print(json.dumps(report_rows(), ensure_ascii=False, indent=2))
