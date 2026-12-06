"""Read-only integrity and Betclic-scope audit of archived odds."""
import json
from pathlib import Path
from database import connect

PHASES = ("J_MINUS_1", "H_MINUS_5", "H_MINUS_1")


def audit_database():
    conn = connect()
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fixtures = conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
        all_quotes = conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        betclic = conn.execute("""
            SELECT COUNT(*) FROM odds_snapshots
            WHERE bookmaker_key='betclic_fr' AND source_provider IN ('the_odds_api','betclic_public_api')
        """).fetchone()[0]
        legacy_unclassified = conn.execute("""
            SELECT COUNT(*) FROM odds_snapshots
            WHERE bookmaker_key IS NULL OR source_provider IS NULL
        """).fetchone()[0]
        phase_counts = {
            row['phase'] + '|' + row['source_provider']: row['n']
            for row in conn.execute('''
                SELECT phase,source_provider,COUNT(*) n FROM odds_snapshots
                WHERE bookmaker_key='betclic_fr'
                  AND source_provider IN ('the_odds_api','betclic_public_api')
                GROUP BY phase,source_provider
            ''')
        }
        complete_pairs = {}
        complete_pairs_by_source = {}
        complete_fixtures_by_source = {}
        for phase in PHASES:
            rows = conn.execute('''
                SELECT fixture_id,source_provider,market_key,selection,captured_at
                FROM odds_snapshots
                WHERE phase=? AND bookmaker_key='betclic_fr'
                  AND source_provider IN ('the_odds_api','betclic_public_api')
            ''', (phase,)).fetchall()
            snapshots = {}
            for row in rows:
                key = (row['fixture_id'], row['source_provider'], row['captured_at'])
                snapshots.setdefault(key, {}).setdefault(row['market_key'], set()).add(row['selection'])
            by_source = {}
            for (fixture_id, source_provider, captured_at), markets in snapshots.items():
                if {'1','X','2'}.issubset(markets.get('1X2', set())) and {'YES','NO'}.issubset(markets.get('BTTS', set())):
                    by_source.setdefault(source_provider, set()).add(fixture_id)
            union_ids = set()
            for ids in by_source.values():
                union_ids.update(ids)
            complete_pairs[phase] = len(union_ids)
            complete_pairs_by_source[phase] = {source: len(ids) for source, ids in by_source.items()}
            complete_fixtures_by_source[phase] = {source: sorted(ids) for source, ids in by_source.items()}

        triple_by_source = {}
        for source in ('the_odds_api', 'betclic_public_api'):
            sets = [set(complete_fixtures_by_source[phase].get(source, [])) for phase in PHASES]
            triple_by_source[source] = sorted(set.intersection(*sets)) if sets else []
        triple = set()
        for ids in triple_by_source.values():
            triple.update(ids)
        final_results = conn.execute("""
            SELECT COUNT(DISTINCT f.fixture_id)
            FROM fixtures f
            WHERE f.status_short IN ('FT','AET','PEN')
              AND f.result_verified_at IS NOT NULL
              AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
              AND f.result_1x2 IS NOT NULL AND f.result_btts IS NOT NULL
              AND EXISTS (
                SELECT 1 FROM odds_snapshots o WHERE o.fixture_id=f.fixture_id
                  AND o.bookmaker_key='betclic_fr' AND o.source_provider IN ('the_odds_api','betclic_public_api')
              )
        """).fetchone()[0]
        verified_results_by_source = {
            row["result_source_provider"] or "UNSPECIFIED": row["n"]
            for row in conn.execute("""
                SELECT result_source_provider, COUNT(*) n
                FROM fixtures
                WHERE status_short IN ('FT','AET','PEN')
                  AND result_verified_at IS NOT NULL
                  AND home_goals IS NOT NULL AND away_goals IS NOT NULL
                GROUP BY result_source_provider
            """)
        }
        complete_betclic_results = conn.execute("""
            SELECT COUNT(DISTINCT f.fixture_id)
            FROM fixtures f
            WHERE f.status_short IN ('FT','AET','PEN')
              AND f.result_verified_at IS NOT NULL
              AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
              AND EXISTS (
                SELECT 1 FROM odds_snapshots o
                WHERE o.fixture_id=f.fixture_id
                  AND o.bookmaker_key='betclic_fr'
                  AND o.source_provider IN ('the_odds_api','betclic_public_api')
                GROUP BY o.fixture_id,o.bookmaker_key,o.source_provider,o.phase,o.captured_at
                HAVING COUNT(DISTINCT CASE
                         WHEN o.market_key='1X2' AND o.selection IN ('1','X','2')
                         THEN o.selection END)=3
                   AND COUNT(DISTINCT CASE
                         WHEN o.market_key='BTTS' AND o.selection IN ('YES','NO')
                         THEN o.selection END)=2
              )
        """).fetchone()[0]
        provisional_results = conn.execute("""
            SELECT COUNT(*) FROM fixtures
            WHERE status_short IN ('FT','AET','PEN')
              AND result_verified_at IS NULL
              AND result_source_provider LIKE 'open_matchday:%'
              AND home_goals IS NOT NULL AND away_goals IS NOT NULL
        """).fetchone()[0]
        crosscheck_status_counts = {
            row["result_crosscheck_status"] or "UNSPECIFIED": row["n"]
            for row in conn.execute("""
                SELECT result_crosscheck_status, COUNT(*) n
                FROM fixtures
                WHERE result_crosscheck_provider IS NOT NULL
                GROUP BY result_crosscheck_status
            """)
        }
        legacy_unattributed_verified = conn.execute("""
            SELECT COUNT(*) FROM fixtures
            WHERE result_verified_at IS NOT NULL
              AND result_source_provider IS NULL
              AND home_goals IS NOT NULL AND away_goals IS NOT NULL
        """).fetchone()[0]
        duplicate_groups = conn.execute("""
            SELECT COUNT(*) FROM (
              SELECT fixture_id,bookmaker_key,source_provider,market_key,selection,odd,captured_at,COUNT(*) n
              FROM odds_snapshots
              WHERE bookmaker_key='betclic_fr' AND source_provider IN ('the_odds_api','betclic_public_api')
              GROUP BY fixture_id,bookmaker_key,source_provider,market_key,selection,odd,captured_at
              HAVING n>1
            )
        """).fetchone()[0]
        report = {
            "integrity_check": integrity,
            "fixtures_total_all_sources": fixtures,
            "odds_rows_total_all_sources": all_quotes,
            "odds_rows_betclic_only": betclic,
            "legacy_or_unclassified_rows_preserved": legacy_unclassified,
            "betclic_rows_by_phase_and_source": phase_counts,
            "betclic_rows_by_source": {
                row["source_provider"]: row["n"] for row in conn.execute("""
                    SELECT source_provider,COUNT(*) n FROM odds_snapshots
                    WHERE bookmaker_key='betclic_fr'
                    GROUP BY source_provider
                """)
            },
            "betclic_source_timestamp_kinds": {
                row["source_timestamp_kind"] or "UNSPECIFIED": row["n"]
                for row in conn.execute("""
                    SELECT source_timestamp_kind,COUNT(*) n FROM odds_snapshots
                    WHERE bookmaker_key='betclic_fr'
                    GROUP BY source_timestamp_kind
                """)
            },
            "betclic_rows_by_phase": {
                phase: sum(count for key,count in phase_counts.items() if key.startswith(phase+"|"))
                for phase in PHASES
            },
            "betclic_complete_fixture_phase_pairs": complete_pairs,
            "betclic_fixtures_with_all_three_complete_phases": len(triple),
            "betclic_triple_phase_fixture_ids": sorted(triple)[:20],
            "betclic_triple_phase_by_source": {source: ids for source,ids in triple_by_source.items() if ids},
            "betclic_complete_fixture_phase_pairs_by_source": complete_pairs_by_source,
            "verified_final_results_with_betclic_history": final_results,
            "verified_final_results_by_source": verified_results_by_source,
            "verified_final_results_with_complete_betclic_capture": complete_betclic_results,
            "provisional_open_matchday_results_not_used_for_model_metrics": provisional_results,
            "result_crosscheck_status_counts": crosscheck_status_counts,
            "legacy_verified_results_without_source_attribution": legacy_unattributed_verified,
            "betclic_duplicate_groups": duplicate_groups,
            "completeness_definition": "Same fixture, bookmaker, source provider, phase and capture timestamp must contain 1X2 selections 1/X/2 and BTTS selections YES/NO."
        }
        Path("reports").mkdir(parents=True, exist_ok=True)
        Path("reports/last_audit.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if integrity != "ok" or duplicate_groups:
            raise SystemExit("Database integrity or Betclic duplicate check failed.")
        return report
    finally:
        conn.close()


if __name__ == "__main__":
    audit_database()
