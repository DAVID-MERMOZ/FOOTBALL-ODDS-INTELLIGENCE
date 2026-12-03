"""Single-budget orchestrator for odds collection and result verification."""
import json
from datetime import datetime, timezone, timedelta
from database import connect, upsert_fixture, insert_odds
from api_client import APIFootball, APIError, utc_now
from config import LEAGUES, current_season, REQUESTS_PER_DAY, DAILY_RESERVE
from collector import parse_fixture, parse_odds_response

FINAL = {"FT", "AET", "PEN"}


def _utc_day(now):
    return now.astimezone(timezone.utc).date().isoformat()


def _daily_usage(conn, day):
    row = conn.execute("SELECT request_count FROM api_usage WHERE usage_date=?", (day,)).fetchone()
    return int(row["request_count"]) if row else 0


def _save_usage(conn, client, day):
    remaining = None
    try:
        remaining = int(client.remaining) if client.remaining is not None else None
    except (TypeError, ValueError):
        pass
    conn.execute("""
      INSERT INTO api_usage(usage_date, request_count, last_remaining, updated_at)
      VALUES(?,?,?,?)
      ON CONFLICT(usage_date) DO UPDATE SET
        request_count=request_count+excluded.request_count,
        last_remaining=COALESCE(excluded.last_remaining, api_usage.last_remaining),
        updated_at=excluded.updated_at
    """, (day, client.requests_made, remaining, utc_now()))


def _sync_fixtures(client, conn, now):
    # One call per competition/day; includes recent matches to catch delayed final scores.
    day = now.date()
    start = (day - timedelta(days=7)).isoformat()
    end = (day + timedelta(days=14)).isoformat()
    season = current_season()
    updated = 0
    for league in LEAGUES:
        items, paging = client.get("fixtures", {
            "league": league["id"], "season": season,
            "from": start, "to": end, "timezone": "UTC"
        })
        for item in items:
            parsed = parse_fixture(item, league, season)
            if parsed.get("fixture_id") and parsed.get("kickoff_utc"):
                upsert_fixture(conn, parsed)
                updated += 1
        conn.commit()
        print(f"FIXTURES {league['name']}: {len(items)} éléments; pages={paging.get('total', 1)}")
    conn.execute("""INSERT INTO sync_state(state_key,state_value,updated_at)
      VALUES('fixtures_last_sync',?,?) ON CONFLICT(state_key) DO UPDATE SET
      state_value=excluded.state_value, updated_at=excluded.updated_at""", (_utc_day(now), utc_now()))
    conn.commit()
    return updated


def _verify_recent_results(conn, now):
    # Results come from the daily fixture sync. Only count verified final scores.
    return conn.execute("""SELECT COUNT(*) FROM fixtures
      WHERE status_short IN ('FT','AET','PEN') AND result_verified_at IS NOT NULL
      AND kickoff_utc >= ?""", ((now - timedelta(days=7)).isoformat(),)).fetchone()[0]


def run_pipeline(now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    day = _utc_day(now)
    conn = connect()
    started = utc_now()
    used_before = _daily_usage(conn, day)
    daily_budget = max(0, REQUESTS_PER_DAY - DAILY_RESERVE - used_before)
    log_id = conn.execute(
        "INSERT INTO collection_log(started_at,mode,status,details) VALUES(?,?,?,?)",
        (started, "orchestrated", "RUNNING", f"usage_before={used_before}; budget={daily_budget}")
    ).lastrowid
    client = None
    try:
        if daily_budget <= 0:
            raise APIError("Budget quotidien local épuisé; exécution arrêtée avant tout appel API.")
        client = APIFootball(max_requests=daily_budget)
        odds_fixtures = 0
        odds_rows = 0
        paging_warnings = []

        # Six league calls every three hours. The endpoint itself refreshes about every 3 hours.
        for league in LEAGUES:
            requested_season = current_season()
            season_candidates = [requested_season] + [s for s in (2024, 2023, 2022) if s < requested_season]
            items, paging, season = [], {}, requested_season
            season_errors = []
            for candidate in season_candidates:
                try:
                    items, paging = client.get("odds", {
                        "league": league["id"], "season": candidate, "page": 1
                    })
                    season = candidate
                    if candidate != requested_season:
                        warning = f"{league['name']}: saison {requested_season} inaccessible; repli API accepté sur {candidate} (données historiques, pas la saison actuelle)."
                        paging_warnings.append(warning)
                        print("WARNING " + warning)
                    break
                except APIError as exc:
                    message = str(exc)
                    if "Free plans do not have access to this season" in message:
                        season_errors.append(f"{candidate}: accès refusé")
                        continue
                    raise
            else:
                warning = f"{league['name']}: aucune saison odds accessible parmi {season_candidates}; collecte des cotes ignorée. " + "; ".join(season_errors)
                paging_warnings.append(warning)
                print("WARNING " + warning)
                continue
            captured = utc_now()
            league_rows = 0
            league_fixtures = 0
            league_1x2 = False
            league_btts = False
            for item in items:
                fx = item.get("fixture") or {}
                teams = item.get("teams") or {}
                if not fx.get("id") or not fx.get("date"):
                    continue
                meta = {
                    "fixture_id": fx["id"], "league_id": league["id"],
                    "league_name": league["name"], "country": league["country"],
                    "season": season,
                    "home_team": (teams.get("home") or {}).get("name", "Unknown"),
                    "away_team": (teams.get("away") or {}).get("name", "Unknown"),
                    "kickoff_utc": fx["date"]
                }
                first = conn.execute(
                    "SELECT 1 FROM odds_snapshots WHERE fixture_id=? LIMIT 1", (meta["fixture_id"],)
                ).fetchone() is None
                # Do not overwrite an already known final fixture status with odds' NS placeholder.
                existing = conn.execute("SELECT status_short,status_long,home_goals,away_goals,result_1x2,result_btts,result_verified_at FROM fixtures WHERE fixture_id=?", (meta["fixture_id"],)).fetchone()
                fixture_record = {**meta, "last_seen_at": captured, "status_short": "NS"}
                if existing:
                    fixture_record.update(dict(existing))
                    fixture_record.update(meta)
                    fixture_record["last_seen_at"] = captured
                else:
                    fixture_record.update({"status_long": "Not Started"})
                upsert_fixture(conn, fixture_record)
                rows = parse_odds_response(item, meta, captured, first)
                insert_odds(conn, rows)
                league_rows += len(rows)
                league_1x2 = league_1x2 or any(r[3] == "1X2" for r in rows)
                league_btts = league_btts or any(r[3] == "BTTS" for r in rows)
                odds_fixtures += 1
                league_fixtures += 1
            odds_rows += league_rows
            conn.execute("""INSERT INTO league_coverage(league_id,season,odds_coverage,market_1x2,
              market_btts,last_checked_at,details) VALUES(?,?,?,?,?,?,?)
              ON CONFLICT(league_id,season) DO UPDATE SET
              odds_coverage=MAX(odds_coverage,excluded.odds_coverage),
              market_1x2=MAX(market_1x2,excluded.market_1x2),
              market_btts=MAX(market_btts,excluded.market_btts),
              last_checked_at=excluded.last_checked_at,
              details=excluded.details""",
              (league["id"], season, int(league_fixtures > 0), int(league_1x2), int(league_btts),
               captured, json.dumps({"parsed_odds_rows": league_rows, "paging": paging}, ensure_ascii=False)))
            if int(paging.get("total", 1) or 1) > 1:
                paging_warnings.append(f"{league['name']}: {paging['total']} pages disponibles, seule la page 1 a été lue.")
            conn.commit()
            print(f"ODDS {league['name']}: {len(items)} matchs API, {league_rows} cotes reconnues.")

        # Daily fixture refresh is coordinated in this same quota budget.
        state = conn.execute("SELECT state_value FROM sync_state WHERE state_key='fixtures_last_sync'").fetchone()
        last_sync = state["state_value"] if state else None
        fixture_updates = 0
        if last_sync != day and client.requests_made + len(LEAGUES) <= daily_budget:
            fixture_updates = _sync_fixtures(client, conn, now)
        elif last_sync != day:
            print("Synchronisation calendrier différée : budget API insuffisant.")

        verified = _verify_recent_results(conn, now)
        _save_usage(conn, client, day)
        details = {
            "odds_fixtures": odds_fixtures, "odds_rows": odds_rows,
            "fixture_rows_synced": fixture_updates, "recent_verified_results": verified,
            "paging_warnings": paging_warnings, "provider_remaining": client.remaining
        }
        conn.execute("UPDATE collection_log SET finished_at=?,requests_used=?,status=?,details=? WHERE id=?",
                     (utc_now(), client.requests_made, "SUCCESS", json.dumps(details, ensure_ascii=False), log_id))
        conn.commit()
        print(json.dumps({"status": "SUCCESS", "requests": client.requests_made, **details}, ensure_ascii=False, indent=2))
        return details
    except Exception as exc:
        if client is not None:
            _save_usage(conn, client, day)
        conn.execute("UPDATE collection_log SET finished_at=?,requests_used=?,status=?,details=? WHERE id=?",
                     (utc_now(), client.requests_made if client else 0, "ERROR", str(exc)[:1500], log_id))
        conn.commit()
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    run_pipeline()
