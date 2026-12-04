"""Read-only integrity report for the archived three-phase odds database."""
import json
from database import connect

PHASES = ("J_MINUS_1", "H_MINUS_5", "H_MINUS_1")
MARKETS = ("1X2", "BTTS")


def audit_database():
    conn = connect()
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fixtures = conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
        quotes = conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        phase_counts = {
            row["phase"]: row["n"]
            for row in conn.execute(
                "SELECT phase, COUNT(*) AS n FROM odds_snapshots GROUP BY phase"
            )
        }
        phase_fixture_counts = {
            row["phase"]: row["n"]
            for row in conn.execute(
                "SELECT phase, COUNT(DISTINCT fixture_id) AS n "
                "FROM odds_snapshots GROUP BY phase"
            )
        }
        phase_market_fixture_counts = {}
        for phase in PHASES:
            phase_market_fixture_counts[phase] = {}
            for market in MARKETS:
                phase_market_fixture_counts[phase][market] = conn.execute(
                    "SELECT COUNT(DISTINCT fixture_id) FROM odds_snapshots "
                    "WHERE phase=? AND market_key=?", (phase, market)
                ).fetchone()[0]
        timing_by_phase = {
            row["phase"]: {
                "before_kickoff": row["before_kickoff"],
                "at_or_after_kickoff": row["at_or_after_kickoff"]
            }
            for row in conn.execute("""
                SELECT o.phase,
                  SUM(CASE WHEN datetime(o.captured_at) < datetime(f.kickoff_utc) THEN 1 ELSE 0 END) AS before_kickoff,
                  SUM(CASE WHEN datetime(o.captured_at) >= datetime(f.kickoff_utc) THEN 1 ELSE 0 END) AS at_or_after_kickoff
                FROM odds_snapshots o JOIN fixtures f USING(fixture_id)
                GROUP BY o.phase
            """)
        }
        phase_market_counts = {
            row["phase"]: {
                market["market_key"]: market["n"]
                for market in conn.execute(
                    "SELECT market_key, COUNT(*) AS n FROM odds_snapshots "
                    "WHERE phase=? GROUP BY market_key", (row["phase"],)
                )
            }
            for row in conn.execute(
                "SELECT DISTINCT phase FROM odds_snapshots ORDER BY phase"
            )
        }
        complete_phase_rows = conn.execute("""
            SELECT fixture_id, phase, COUNT(DISTINCT market_key) AS markets
            FROM odds_snapshots
            WHERE phase IN ('J_MINUS_1','H_MINUS_5','H_MINUS_1')
            GROUP BY fixture_id, phase
            HAVING SUM(CASE WHEN market_key='1X2' THEN 1 ELSE 0 END) > 0
               AND SUM(CASE WHEN market_key='BTTS' THEN 1 ELSE 0 END) > 0
        """).fetchall()
        fixture_phase = {}
        for row in complete_phase_rows:
            fixture_phase.setdefault(str(row["fixture_id"]), set()).add(row["phase"])
        triple_fixtures = sorted(
            fid for fid, phases in fixture_phase.items()
            if set(PHASES).issubset(phases)
        )
        verified_results = conn.execute("""
            SELECT COUNT(*) FROM fixtures
            WHERE status_short IN ('FT','AET','PEN')
              AND result_verified_at IS NOT NULL
              AND home_goals IS NOT NULL AND away_goals IS NOT NULL
              AND result_1x2 IS NOT NULL AND result_btts IS NOT NULL
        """).fetchone()[0]
        duplicate_groups = conn.execute("""
            SELECT COUNT(*) FROM (
              SELECT fixture_id, bookmaker_name, market_key, selection, odd, captured_at, COUNT(*) n
              FROM odds_snapshots
              GROUP BY fixture_id, bookmaker_name, market_key, selection, odd, captured_at
              HAVING n > 1
            )
        """).fetchone()[0]
        report = {
            "integrity_check": integrity,
            "fixtures_total": fixtures,
            "odds_rows_total": quotes,
            "rows_by_phase": phase_counts,
            "fixtures_by_phase": phase_fixture_counts,
            "fixtures_by_market_and_phase": phase_market_fixture_counts,
            "timing_by_phase": timing_by_phase,
            "markets_by_phase": phase_market_counts,
            "fixture_phase_pairs_with_both_markets": len(complete_phase_rows),
            "fixtures_with_all_three_phases_and_both_markets": len(triple_fixtures),
            "triple_phase_fixture_ids": triple_fixtures[:20],
            "verified_final_results": verified_results,
            "duplicate_groups": duplicate_groups,
            "note": "A phase counts as complete only when both 1X2 and BTTS rows exist."
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if integrity != "ok" or duplicate_groups:
            raise SystemExit("Database integrity or duplicate check failed.")
        return report
    finally:
        conn.close()


if __name__ == "__main__":
    audit_database()
