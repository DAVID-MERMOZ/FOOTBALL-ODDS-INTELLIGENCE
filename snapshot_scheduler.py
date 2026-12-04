"""Three independent The Odds API snapshots per fixture: J-1, H-5, pre-kickoff."""
import json
from datetime import datetime, timezone
from database import connect, insert_odds
from odds_api_client import OddsAPI, APIError, utc_now
from config import LEAGUE_ALIASES, REGIONS
from main import resolve_leagues, ensure_columns, upsert_event, parse_odds

# Wide windows tolerate a delayed 15-minute GitHub Actions run.
PHASE_WINDOWS = (
    ("J_MINUS_1", 18 * 60, 30 * 60),
    ("H_MINUS_5", 4 * 60 + 30, 5 * 60 + 30),
    ("PREMATCH", 0, 15),
)

def classify_phase(kickoff, now):
    """Return the one active capture phase, or None outside all windows."""
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    minutes = (kickoff - now).total_seconds() / 60
    for phase, lower, upper in PHASE_WINDOWS:
        if lower <= minutes <= upper:
            return phase
    return None

def capture_state_key(event_id, phase):
    return f"snapshot:{event_id}:{phase}"

def has_capture(conn, event_id, phase):
    return conn.execute(
        "SELECT 1 FROM sync_state WHERE state_key=?",
        (capture_state_key(event_id, phase),)
    ).fetchone() is not None

def mark_capture(conn, event_id, phase, captured_at, row_count):
    conn.execute(
        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value, updated_at=excluded.updated_at""",
        (capture_state_key(event_id, phase),
         json.dumps({"captured_at": captured_at, "rows": row_count}),
         utc_now())
    )

def run():
    now = datetime.now(timezone.utc)
    conn = connect()
    ensure_columns(conn)
    api = OddsAPI()
    report = {
        "provider": "The Odds API",
        "capture_windows": ["J_MINUS_1", "H_MINUS_5", "PREMATCH"],
        "leagues": {}, "fixtures_seen": 0, "fixtures_due": 0,
        "captures_saved": 0, "odds_rows_saved": 0,
        "already_captured": 0, "incomplete_markets": 0,
        "warnings": []
    }
    log_id = conn.execute(
        "INSERT INTO collection_log(started_at,mode,status,details) VALUES(?,?,?,?)",
        (utc_now(), "the_odds_api_three_snapshots", "RUNNING", "15-minute phase scheduler")
    ).lastrowid
    try:
        leagues = resolve_leagues(api.get("sports"))
        report["leagues"] = {name: sport["key"] for name, sport in leagues.items()}
        missing = sorted(set(LEAGUE_ALIASES) - set(leagues))
        if missing:
            report["warnings"].append("Ligues non résolues: " + ", ".join(missing))

        for league_name, sport in leagues.items():
            # /events is quota-free and provides the complete event schedule.
            events = api.get(
                f"sports/{sport['key']}/events",
                {"dateFormat": "iso"}
            )
            if not isinstance(events, list):
                raise APIError(f"Réponse /events invalide pour {league_name}.")
            league_due = 0
            for event in events:
                report["fixtures_seen"] += 1
                try:
                    kickoff = datetime.fromisoformat(
                        event["commence_time"].replace("Z", "+00:00")
                    )
                    if kickoff.tzinfo is None:
                        kickoff = kickoff.replace(tzinfo=timezone.utc)
                except (KeyError, TypeError, ValueError):
                    report["warnings"].append(
                        f"Horaire invalide pour événement {event.get('id', 'unknown')}."
                    )
                    continue

                phase = classify_phase(kickoff, now)
                if phase is None:
                    continue
                event_id = event.get("id")
                if not event_id:
                    continue
                if has_capture(conn, event_id, phase):
                    report["already_captured"] += 1
                    continue

                fixture_id = upsert_event(conn, event, sport)
                league_due += 1
                report["fixtures_due"] += 1
                captured_at = utc_now()
                try:
                    detail = api.get(
                        f"sports/{sport['key']}/events/{event_id}/odds",
                        {
                            "regions": REGIONS,
                            "markets": "h2h,btts",
                            "oddsFormat": "decimal",
                            "dateFormat": "iso"
                        }
                    )
                    if not isinstance(detail, dict):
                        raise APIError("Réponse event odds invalide: objet attendu.")
                    rows = parse_odds(detail, captured_at)
                    # Retain the exact capture phase on every stored bookmaker selection.
                    rows = [tuple(list(row[:7]) + [phase] + list(row[8:])) for row in rows]
                    markets = {row[3] for row in rows}
                    if not {"1X2", "BTTS"}.issubset(markets):
                        report["incomplete_markets"] += 1
                        report["warnings"].append(
                            f"{league_name} {event.get('home_team')} - "
                            f"{event.get('away_team')}: marchés disponibles "
                            f"{sorted(markets)}; capture non validée, nouvel essai au prochain passage."
                        )
                        continue
                    inserted = insert_odds(conn, rows)
                    mark_capture(conn, event_id, phase, captured_at, len(rows))
                    conn.commit()
                    report["captures_saved"] += 1
                    report["odds_rows_saved"] += inserted
                except APIError as exc:
                    report["warnings"].append(
                        f"Capture {phase} {league_name} {event_id}: {exc}"
                    )
                    # Do not mark the phase: the next run retries it.
            report["leagues"][league_name] = {
                "sport_key": sport["key"], "events": len(events),
                "fixtures_due": league_due
            }

        report.update({
            "api_calls": api.requests_made,
            "credits_remaining": api.remaining,
            "credits_used_month": api.used,
            "last_call_cost": api.last_cost,
            "status": "SUCCESS" if not missing and not report["warnings"] else "PARTIAL"
        })
        conn.execute(
            "UPDATE collection_log SET finished_at=?,requests_used=?,status=?,details=? WHERE id=?",
            (utc_now(), api.requests_made, report["status"],
             json.dumps(report, ensure_ascii=False), log_id)
        )
        conn.commit()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return report
    except Exception as exc:
        conn.execute(
            "UPDATE collection_log SET finished_at=?,requests_used=?,status='ERROR',details=? WHERE id=?",
            (utc_now(), api.requests_made, str(exc)[:1500], log_id)
        )
        conn.commit()
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    run()
