"""Read-only Betclic odds collection for the three independent capture phases."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from database import connect, insert_odds
from odds_api_client import utc_now
from snapshot_scheduler import classify_phase, has_capture, mark_capture, capture_state_key, capture_state_complete
from betclic_odds import find_betclic_match, match_quality, parse_betclic_match

RETRY_MINUTES = 30
MAX_FIXTURES_PER_RUN = 10
FINAL = ("FT", "AET", "PEN")


def _direct_retry_due(conn, fixture_id, phase, now):
    key = f"betclic_direct_attempt:{fixture_id}:{phase}"
    row = conn.execute("SELECT state_value FROM sync_state WHERE state_key=?", (key,)).fetchone()
    if not row:
        return True
    try:
        saved = json.loads(row["state_value"])
        previous = datetime.fromisoformat(saved["last_attempt_at"].replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        return now - previous >= timedelta(minutes=RETRY_MINUTES)
    except (KeyError, TypeError, ValueError):
        return True


def _mark_direct_attempt(conn, fixture_id, phase, now, status, match_id=None):
    key = f"betclic_direct_attempt:{fixture_id}:{phase}"
    conn.execute(
        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value,updated_at=excluded.updated_at""",
        (key, json.dumps({"last_attempt_at": now.isoformat(), "status": status,
                          "betclic_match_id": match_id}), now.isoformat())
    )


def filter_due_fixtures(conn, due, now):
    """Return only work-ready fixtures and count completed/cooling-down entries."""
    eligible, already_complete, retry_skipped = [], 0, 0
    for item in due:
        _, fixture, phase = item
        event_id = fixture["provider_event_id"]
        if has_capture(conn, event_id, phase):
            already_complete += 1
        elif not _direct_retry_due(conn, fixture["fixture_id"], phase, now):
            retry_skipped += 1
        else:
            eligible.append(item)
    return eligible, already_complete, retry_skipped


def _final_status(report):
    """Distinguish fresh captures from a healthy run where all due captures already exist."""
    if report["captures_complete"]:
        return "COMPLETED"
    if report["captures_partial"] or report["errors"] or report["match_not_found"]:
        return "PARTIAL"
    if not report["fixtures_due"]:
        return "NO_ELIGIBLE_FIXTURES"
    if report["already_complete"] == report["fixtures_due"]:
        return "ALREADY_COMPLETE"
    if report["retry_skipped"] and (
        report["already_complete"] + report["retry_skipped"] == report["fixtures_due"]
    ):
        return "RETRY_DEFERRED"
    return "NO_COMPLETE_CAPTURE"


def run(now=None, client=None):
    now = now or datetime.now(timezone.utc)
    conn = connect()
    report = {
        "provider": "betclic_public_api", "bookmaker_key": "betclic_fr",
        "mode": "read_only_odds_collection", "status": "STARTED",
        "fixtures_checked": 0, "fixtures_due": 0, "matches_found": 0,
        "captures_complete": 0, "captures_partial": 0, "rows_saved": 0,
        "already_complete": 0, "retry_skipped": 0, "match_not_found": 0,
        "errors": [], "diagnostics": []
    }
    try:
        if client is None:
            try:
                from betclic_api import BetclicClient
                client = BetclicClient(locale="fr", timeout=(3, 6))
            except Exception as exc:
                report["status"] = "DEPENDENCY_UNAVAILABLE"
                report["errors"].append(str(exc))
                return _write_report(report)

        fixtures = conn.execute("""
            SELECT fixture_id,provider_event_id,provider_sport_key,home_team,away_team,
                   kickoff_utc,betclic_match_id,status_short
            FROM fixtures
            WHERE kickoff_utc>? AND status_short NOT IN ('FT','AET','PEN')
            ORDER BY kickoff_utc
        """, (now.isoformat(),)).fetchall()
        due = []
        for fixture in fixtures:
            report["fixtures_checked"] += 1
            kickoff = datetime.fromisoformat(fixture["kickoff_utc"].replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(tzinfo=timezone.utc)
            phase = classify_phase(kickoff, now)
            if phase and fixture["provider_event_id"]:
                due.append((kickoff, fixture, phase))
        due.sort(key=lambda item: item[0])
        report["fixtures_due"] = len(due)

        # Remove completed and cooling-down entries BEFORE applying the per-run
        # batch limit, preventing the first ten fixtures from starving later work.
        eligible, complete_count, retry_count = filter_due_fixtures(conn, due, now)
        report["already_complete"] += complete_count
        report["retry_skipped"] += retry_count

        report["fixtures_deferred_by_batch_limit"] = max(
            0, len(eligible) - MAX_FIXTURES_PER_RUN
        )
        for kickoff, fixture, phase in eligible[:MAX_FIXTURES_PER_RUN]:
            event_id = fixture["provider_event_id"]
            match_id = fixture["betclic_match_id"]
            try:
                detail = None
                if match_id:
                    try:
                        detail = client.get_match(int(match_id))
                        if match_quality(fixture, detail) is None:
                            detail = None
                    except Exception:
                        detail = None
                if detail is None:
                    match = find_betclic_match(client, fixture)
                    if match is None:
                        report["match_not_found"] += 1
                        _mark_direct_attempt(conn, fixture["fixture_id"], phase, now,
                                             "MATCH_NOT_FOUND", match_id)
                        conn.commit()
                        report["diagnostics"].append({
                            "fixture_id": fixture["fixture_id"], "phase": phase,
                            "home_team": fixture["home_team"], "away_team": fixture["away_team"],
                            "kickoff_utc": fixture["kickoff_utc"], "status": "MATCH_NOT_FOUND"
                        })
                        continue
                    match_id = int(match.id)
                    conn.execute("UPDATE fixtures SET betclic_match_id=? WHERE fixture_id=?",
                                 (match_id, fixture["fixture_id"]))
                    detail = client.get_match(match_id)

                captured_at = utc_now()
                rows, diagnostic = parse_betclic_match(fixture, detail, captured_at, phase)
                inserted = insert_odds(conn, rows) if rows else 0
                if rows:
                    mark_capture(conn, event_id, phase, captured_at, rows)
                _mark_direct_attempt(conn, fixture["fixture_id"], phase, now,
                                     "COMPLETE" if len(rows) == 5 else ("PARTIAL" if rows else "NO_MARKETS"),
                                     match_id)
                conn.commit()
                report["matches_found"] += 1
                report["rows_saved"] += inserted
                state_row = conn.execute(
                    "SELECT state_value FROM sync_state WHERE state_key=?",
                    (capture_state_key(event_id, phase),)
                ).fetchone()
                complete = bool(state_row and capture_state_complete(state_row["state_value"]))
                if complete:
                    report["captures_complete"] += 1
                elif rows:
                    report["captures_partial"] += 1
                diagnostic.update({"fixture_id": fixture["fixture_id"], "phase": phase,
                                   "captured_at": captured_at, "rows_inserted": inserted,
                                   "complete": complete})
                report["diagnostics"].append(diagnostic)
            except Exception as exc:
                report["errors"].append({"fixture_id": fixture["fixture_id"],
                                         "phase": phase, "error": str(exc)[:500]})
                _mark_direct_attempt(conn, fixture["fixture_id"], phase, now, "ERROR", match_id)
                conn.commit()

        report["status"] = _final_status(report)
        return _write_report(report)
    finally:
        conn.close()


def _write_report(report):
    Path("reports").mkdir(parents=True, exist_ok=True)
    Path("reports/last_betclic_direct.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    run()
