"""Three independent The Odds API snapshots per fixture: J-1, H-5, and H-1."""
import json
import os
from pathlib import Path
from datetime import datetime, timezone, timedelta
from database import connect, insert_odds
from odds_api_client import OddsAPI, APIError, utc_now
from config import LEAGUE_ALIASES, BOOKMAKERS
from main import resolve_leagues, ensure_columns, upsert_event, parse_odds, fixture_id

def parse_bookmaker_filter(value=BOOKMAKERS):
    """Return validated The Odds API bookmaker keys from a comma-separated setting."""
    keys = sorted({item.strip().lower() for item in str(value or "").split(",") if item.strip()})
    if not keys:
        raise ValueError("ODDS_BOOKMAKERS est vide : collecte refusée pour éviter un retour multi-bookmakers.")
    return keys


def filter_event_bookmakers(event, allowed_keys):
    """Strictly retain only requested bookmaker keys, even if the API returns extras."""
    allowed = set(allowed_keys)
    filtered = dict(event)
    filtered["bookmakers"] = [
        bookmaker for bookmaker in (event.get("bookmakers") or [])
        if str(bookmaker.get("key") or "").strip().lower() in allowed
    ]
    return filtered


def market_coverage(rows):
    """Return parsed selections grouped by canonical market for Betclic."""
    coverage = {}
    for row in rows:
        if len(row) >= 12 and row[10] == "betclic_fr" and row[11] == "the_odds_api":
            coverage.setdefault(row[3], set()).add(row[4])
    return coverage


def missing_market_keys(rows):
    """Return provider market keys needed to complete all five outcomes."""
    coverage = market_coverage(rows)
    missing = []
    if not {"1", "X", "2"}.issubset(coverage.get("1X2", set())):
        missing.append("h2h")
    if not {"YES", "NO"}.issubset(coverage.get("BTTS", set())):
        missing.append("btts")
    return missing


def merge_event_markets(primary, supplemental, allowed_keys):
    """Merge supplemental markets without mixing bookmakers or losing better coverage."""
    merged = dict(primary)
    allowed = set(allowed_keys)
    bookmakers = {}
    for source in (primary, supplemental):
        if not isinstance(source, dict):
            continue
        for bookmaker in source.get("bookmakers") or []:
            key = str(bookmaker.get("key") or "").strip().lower()
            if key not in allowed:
                continue
            target = bookmakers.setdefault(key, {
                **bookmaker, "markets": {}, "title": bookmaker.get("title") or key
            })
            for market in bookmaker.get("markets") or []:
                market_key = market.get("key")
                if market_key not in ("h2h", "btts"):
                    continue
                old = target["markets"].get(market_key)
                old_count = len((old or {}).get("outcomes") or [])
                new_count = len(market.get("outcomes") or [])
                old_update = str((old or {}).get("last_update") or "")
                new_update = str(market.get("last_update") or "")
                if old is None or new_count > old_count or new_update > old_update:
                    target["markets"][market_key] = market
    merged["bookmakers"] = [
        {**item, "markets": list(item["markets"].values())}
        for item in bookmakers.values()
    ]
    return merged


def market_fallback_due(conn, event_id, phase, now, cooldown_minutes=30):
    """Limit missing-market fallback calls to one attempt per event/phase per cooldown."""
    key = f"market_fallback:{event_id}:{phase}"
    row = conn.execute(
        "SELECT state_value FROM sync_state WHERE state_key=?", (key,)
    ).fetchone()
    if not row:
        return True
    try:
        state_value = row["state_value"] if hasattr(row, "keys") else row[0]
        state = json.loads(state_value)
        previous = datetime.fromisoformat(state["last_attempt_at"].replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        return current - previous >= timedelta(minutes=cooldown_minutes)
    except (KeyError, TypeError, ValueError):
        return True


def mark_market_fallback(conn, event_id, phase, attempted_at, requested_markets, returned_markets):
    key = f"market_fallback:{event_id}:{phase}"
    conn.execute(
        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value,updated_at=excluded.updated_at""",
        (key, json.dumps({
            "last_attempt_at": attempted_at,
            "requested_markets": sorted(requested_markets),
            "returned_markets": sorted(returned_markets)
        }), utc_now())
    )


# Wide windows tolerate a delayed 15-minute GitHub Actions run.
PHASE_WINDOWS = (
    ("J_MINUS_1", 17 * 60 + 50, 30 * 60 + 10),
    ("H_MINUS_5", 4 * 60 + 10, 5 * 60 + 40),
    ("H_MINUS_1", 35, 75),
)

def is_upcoming_fixture(kickoff, now):
    """Whether a fixture belongs in the forward schedule, independent of capture phase."""
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return kickoff > now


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

def capture_state_complete(state_value):
    """A phase is complete only after both requested markets were archived."""
    try:
        state = json.loads(state_value)
    except (TypeError, ValueError):
        return False
    required_1x2 = {"1", "X", "2"}
    required_btts = {"YES", "NO"}
    coverage = state.get("outcomes_by_bookmaker") or {}
    return any(
        required_1x2.issubset(set(values.get("1X2") or []))
        and required_btts.issubset(set(values.get("BTTS") or []))
        for values in coverage.values()
    )

def has_capture(conn, event_id, phase):
    row = conn.execute(
        "SELECT state_value FROM sync_state WHERE state_key=?",
        (capture_state_key(event_id, phase),)
    ).fetchone()
    return bool(row and capture_state_complete(row["state_value"]))

def mark_capture(conn, event_id, phase, captured_at, rows):
    key = capture_state_key(event_id, phase)
    previous = conn.execute(
        "SELECT state_value FROM sync_state WHERE state_key=?", (key,)
    ).fetchone()
    try:
        old_state = json.loads(previous["state_value"]) if previous else {}
    except (TypeError, ValueError):
        old_state = {}
    # Merge outcome coverage across retries for the SAME bookmaker/provider only.
    # A later BTTS response can complete an earlier 1X2 response without
    # combining different sources or bookmakers.
    coverage = {}
    for scope, markets in (old_state.get("outcomes_by_bookmaker") or {}).items():
        coverage[scope] = {
            market: set(values or []) for market, values in (markets or {}).items()
        }
    for row in rows:
        if len(row) < 12 or not row[10] or row[11] not in ("the_odds_api", "betclic_public_api"):
            continue
        market, selection = row[3], row[4]
        if market in ("1X2", "BTTS"):
            scope = f"{row[10]}|{row[11]}"
            coverage.setdefault(scope, {}).setdefault(market, set()).add(selection)
    outcomes = {
        scope: {market: sorted(values) for market, values in markets.items()}
        for scope, markets in coverage.items()
    }
    merged_markets = sorted(
        market for market in ("1X2", "BTTS")
        if any(market in values for values in outcomes.values())
    )
    complete = any(
        {"1", "X", "2"}.issubset(set(values.get("1X2", [])))
        and {"YES", "NO"}.issubset(set(values.get("BTTS", [])))
        for values in outcomes.values()
    )
    conn.execute(
        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value, updated_at=excluded.updated_at""",
        (key, json.dumps({
            "captured_at": captured_at,
            "rows": int(old_state.get("rows", 0)) + len(rows),
            "markets": merged_markets,
            "outcomes_by_bookmaker": outcomes,
            "complete": complete
        }), utc_now())
    )

def capture_retry_due(conn, event_id, phase, now):
    """Throttle partial-capture retries while preserving a second chance inside each phase."""
    row = conn.execute(
        "SELECT state_value FROM sync_state WHERE state_key=?",
        (capture_state_key(event_id, phase),)
    ).fetchone()
    if not row:
        return True
    try:
        state_value = row["state_value"] if hasattr(row, "keys") else row[0]
        state = json.loads(state_value)
        previous = datetime.fromisoformat(state["captured_at"].replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        cooldown = timedelta(hours=6) if phase == "J_MINUS_1" else timedelta(minutes=30)
        return current - previous >= cooldown
    except (KeyError, TypeError, ValueError):
        return True


def score_sync_due(now, last_sync, force=False):
    """Allow an explicit one-time recovery run to bypass the normal 3-day score checkpoint."""
    return bool(force or last_sync is None or now >= last_sync)


def parse_final_score(scored):
    """Return verified integer goals only for a completed, well-formed provider event."""
    if not isinstance(scored, dict) or not scored.get("completed"):
        return None
    home, away = scored.get("home_team"), scored.get("away_team")
    if not home or not away or not isinstance(scored.get("scores"), list):
        return None
    score_map = {
        item.get("name"): item.get("score")
        for item in scored["scores"] if isinstance(item, dict)
    }
    try:
        hg, ag = int(score_map[home]), int(score_map[away])
    except (KeyError, TypeError, ValueError):
        return None
    if hg < 0 or ag < 0:
        return None
    return hg, ag


def run():
    now = datetime.now(timezone.utc)
    force_scores = os.getenv("FORCE_SCORE_SYNC", "0").strip().lower() in ("1", "true", "yes")
    conn = connect()
    ensure_columns(conn)
    api = OddsAPI()
    allowed_bookmakers = parse_bookmaker_filter()
    report = {
        "bookmaker_filter": allowed_bookmakers,
        "bookmakers_seen": {},
        "provider": "The Odds API",
        "capture_windows": ["J_MINUS_1", "H_MINUS_5", "H_MINUS_1"],
        "phase_window_fixtures": {"J_MINUS_1": 0, "H_MINUS_5": 0, "H_MINUS_1": 0},
        "phase_pending_fixtures": {"J_MINUS_1": 0, "H_MINUS_5": 0, "H_MINUS_1": 0},
        "leagues": {}, "fixtures_seen": 0, "fixtures_due": 0,
        "captures_saved": 0, "odds_rows_saved": 0,
        "already_captured": 0, "capture_retry_skipped_cooldown": 0,
        "incomplete_markets": 0,
        "capture_diagnostics": [],
        "market_fallbacks_attempted": 0, "market_fallbacks_completed": 0,
        "market_fallbacks_skipped_cooldown": 0, "market_fallback_errors": [],
        "force_score_sync": force_scores,
        "score_events_received": 0, "score_completed_received": 0,
        "score_results_saved": 0, "score_events_unmatched": 0,
        "score_completed_without_valid_score": 0,
        "warnings": []
    }
    log_id = conn.execute(
        "INSERT INTO collection_log(started_at,mode,status,details) VALUES(?,?,?,?)",
        (utc_now(), "the_odds_api_three_snapshots", "RUNNING", "three independent phase scheduler")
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

                event_id = event.get("id")
                if not event_id:
                    report["warnings"].append(
                        f"Événement sans identifiant fournisseur dans {league_name}; fixture non enregistrable."
                    )
                    continue
                # Discover and persist every upcoming fixture independently of
                # J-1/H-5/H-1; odds requests remain restricted to capture windows.
                if is_upcoming_fixture(kickoff, now):
                    upsert_event(conn, event, sport)
                phase = classify_phase(kickoff, now)
                if phase is None:
                    continue
                report["phase_window_fixtures"][phase] += 1
                if has_capture(conn, event_id, phase):
                    report["already_captured"] += 1
                    continue
                if not capture_retry_due(conn, event_id, phase, now):
                    report["capture_retry_skipped_cooldown"] += 1
                    continue

                report["phase_pending_fixtures"][phase] += 1
                fid = fixture_id(event_id)
                league_due += 1
                report["fixtures_due"] += 1
                try:
                    detail = api.get(
                        f"sports/{sport['key']}/events/{event_id}/odds",
                        {
                            "bookmakers": ",".join(allowed_bookmakers),
                            "markets": "h2h,btts",
                            "oddsFormat": "decimal",
                            "dateFormat": "iso"
                        }
                    )
                    if not isinstance(detail, dict):
                        raise APIError("Réponse event odds invalide: objet attendu.")
                    for key in ("id", "home_team", "away_team", "commence_time"):
                        detail.setdefault(key, event.get(key))
                    filtered_detail = filter_event_bookmakers(detail, allowed_bookmakers)
                    for bookmaker in filtered_detail.get("bookmakers", []):
                        key = str(bookmaker.get("key") or "unknown")
                        report["bookmakers_seen"][key] = bookmaker.get("title") or key

                    # If the combined response omits a market, request only that market.
                    # The fallback is throttled per event/phase to protect API credits.
                    initial_rows = parse_odds(filtered_detail, utc_now())
                    missing_keys = missing_market_keys(initial_rows)
                    fallback_diagnostic = {
                        "requested_markets": missing_keys,
                        "returned_markets": [],
                        "attempted": False
                    }
                    if missing_keys and filtered_detail.get("bookmakers"):
                        if market_fallback_due(conn, event_id, phase, now):
                            fallback_diagnostic["attempted"] = True
                            report["market_fallbacks_attempted"] += 1
                            try:
                                supplemental = api.get(
                                    f"sports/{sport['key']}/events/{event_id}/odds",
                                    {
                                        "bookmakers": ",".join(allowed_bookmakers),
                                        "markets": ",".join(missing_keys),
                                        "oddsFormat": "decimal",
                                        "dateFormat": "iso"
                                    }
                                )
                                if not isinstance(supplemental, dict):
                                    raise APIError("Réponse de récupération de marché invalide.")
                                for key in ("id", "home_team", "away_team", "commence_time"):
                                    supplemental.setdefault(key, event.get(key))
                                supplemental = filter_event_bookmakers(supplemental, allowed_bookmakers)
                                fallback_diagnostic["returned_markets"] = sorted({
                                    str(m.get("key") or "")
                                    for b in supplemental.get("bookmakers", [])
                                    for m in (b.get("markets") or [])
                                })
                                filtered_detail = merge_event_markets(
                                    filtered_detail, supplemental, allowed_bookmakers
                                )
                                if any(k in fallback_diagnostic["returned_markets"] for k in missing_keys):
                                    report["market_fallbacks_completed"] += 1
                            except APIError as fallback_error:
                                fallback_diagnostic["error"] = str(fallback_error)
                                report["market_fallback_errors"].append({
                                    "event_id": event_id, "phase": phase,
                                    "error": str(fallback_error)
                                })
                            finally:
                                mark_market_fallback(
                                    conn, event_id, phase, utc_now(), missing_keys,
                                    fallback_diagnostic["returned_markets"]
                                )
                                conn.commit()
                        else:
                            report["market_fallbacks_skipped_cooldown"] += 1
                            fallback_diagnostic["skipped_cooldown"] = True

                    # One logical batch timestamp binds the primary and fallback responses.
                    captured_at = utc_now()
                    rows = parse_odds(filtered_detail, captured_at)
                    rows = [tuple(list(row[:7]) + [phase] + list(row[8:])) for row in rows]
                    market_coverage = {}
                    for row in rows:
                        market_coverage.setdefault(row[3], set()).add(row[4])
                    diagnostic = {
                        "fixture_id": fid, "provider_event_id": event_id,
                        "league": league_name, "home_team": event.get("home_team"),
                        "away_team": event.get("away_team"), "phase": phase,
                        "captured_at": captured_at,
                        "market_fallback": fallback_diagnostic,
                        "bookmakers_returned": [
                            str(b.get("key") or "") for b in filtered_detail.get("bookmakers", [])
                        ],
                        "market_keys_returned": {
                            str(b.get("key") or ""): [
                                str(m.get("key") or "") for m in (b.get("markets") or [])
                            ] for b in filtered_detail.get("bookmakers", [])
                        },
                        "parsed_outcomes": {
                            market: sorted(selections) for market, selections in market_coverage.items()
                        },
                        "missing_outcomes": {
                            "1X2": sorted({"1", "X", "2"} - market_coverage.get("1X2", set())),
                            "BTTS": sorted({"YES", "NO"} - market_coverage.get("BTTS", set()))
                        }
                    }
                    report["capture_diagnostics"].append(diagnostic)
                    if not rows:
                        report["incomplete_markets"] += 1
                        report["warnings"].append(
                            f"{league_name} {event.get('home_team')} - {event.get('away_team')}: aucune cote Betclic exploitable; phase laissée en attente."
                        )
                        continue
                    inserted = insert_odds(conn, rows)
                    # Archive every available quote, but keep retrying this phase
                    # until both 1X2 and BTTS have been observed (or its window closes).
                    mark_capture(conn, event_id, phase, captured_at, rows)
                    conn.commit()
                    report["captures_saved"] += 1
                    report["odds_rows_saved"] += inserted
                    state_row = conn.execute(
                        "SELECT state_value FROM sync_state WHERE state_key=?",
                        (capture_state_key(event_id, phase),)
                    ).fetchone()
                    complete = bool(state_row and capture_state_complete(state_row["state_value"]))
                    if not complete:
                        report["incomplete_markets"] += 1
                        report["warnings"].append(
                            f"{league_name} {event.get('home_team')} - {event.get('away_team')}: capture {phase} partielle; marchés cumulés insuffisants, nouvelle tentative au prochain passage."
                        )
                except APIError as exc:
                    report["warnings"].append(
                        f"Capture {phase} {league_name} {event_id}: {exc}"
                    )
                    # Do not mark the phase: the next run retries it.
            report["leagues"][league_name] = {
                "sport_key": sport["key"], "events": len(events),
                "fixtures_due": league_due
            }

        # Track score synchronization independently per league. A failure or
        # unresolved league must not cause successful leagues to be queried every 15 minutes.
        score_attempted = 0
        score_failed = []
        score_missing_results = []
        score_pending_leagues = []
        for league_name, sport in leagues.items():
            score_key = f"scores_last_sync:{sport['key']}"
            score_state = conn.execute(
                "SELECT state_value FROM sync_state WHERE state_key=?", (score_key,)
            ).fetchone()
            saved = {}
            try:
                saved = json.loads(score_state["state_value"]) if score_state else {}
                last_sync = datetime.fromisoformat(saved.get("next_retry_at") or saved.get("last_success_at") or score_state["state_value"]) if score_state else None
                if last_sync and last_sync.tzinfo is None:
                    last_sync = last_sync.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                last_sync = None
            if not score_sync_due(now, last_sync, force_scores):
                if int(saved.get("failures", 0)) > 0:
                    score_pending_leagues.append(league_name)
                continue

            score_attempted += 1
            try:
                score_events = api.get(
                    f"sports/{sport['key']}/scores",
                    {"daysFrom": 3, "dateFormat": "iso"}
                )
                if not isinstance(score_events, list):
                    raise APIError("Réponse scores invalide: liste attendue.")
                report["score_events_received"] += len(score_events)
                league_missing_results = 0
                for scored in score_events:
                    if not isinstance(scored, dict) or not scored.get("completed"):
                        continue
                    report["score_completed_received"] += 1
                    parsed_score = parse_final_score(scored)
                    if parsed_score is None:
                        league_missing_results += 1
                        report["score_completed_without_valid_score"] += 1
                        continue
                    hg, ag = parsed_score
                    fid = fixture_id(scored["id"])
                    r1 = "1" if hg > ag else ("X" if hg == ag else "2")
                    rb = "YES" if hg > 0 and ag > 0 else "NO"
                    conn.execute(
                        """UPDATE fixtures SET status_short='FT', status_long='Final',
                           home_goals=?, away_goals=?, result_1x2=?, result_btts=?,
                           result_verified_at=?, result_source_provider=?,
                           result_source_updated_at=?, last_seen_at=?
                           WHERE fixture_id=? AND provider_event_id=?""",
                        (hg, ag, r1, rb, utc_now(), "the_odds_api",
                         scored.get("last_update") or utc_now(), utc_now(), fid, scored["id"])
                    )
                    if conn.execute("SELECT changes()").fetchone()[0]:
                        report["score_results_saved"] += 1
                    else:
                        report["score_events_unmatched"] += 1
                if league_missing_results:
                    previous_failures = int(saved.get("failures", 0)) if isinstance(saved, dict) else 0
                    retry_hours = min(6 * (2 ** min(previous_failures, 3)), 48)
                    retry_at = now + __import__("datetime").timedelta(hours=retry_hours)
                    conn.execute(
                        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
                           ON CONFLICT(state_key) DO UPDATE SET state_value=excluded.state_value,updated_at=excluded.updated_at""",
                        (score_key, json.dumps({"last_attempt_at": now.isoformat(), "next_retry_at": retry_at.isoformat(), "failures": previous_failures + 1}), utc_now())
                    )
                    score_missing_results.append({
                        "league": league_name,
                        "completed_events_without_valid_score": league_missing_results
                    })
                    report["warnings"].append(
                        f"Synchronisation scores {league_name}: {league_missing_results} résultat(s) terminé(s) sans score exploitable; checkpoint non avancé."
                    )
                else:
                    conn.execute(
                        """INSERT INTO sync_state(state_key,state_value,updated_at)
                           VALUES(?,?,?) ON CONFLICT(state_key) DO UPDATE SET
                           state_value=excluded.state_value, updated_at=excluded.updated_at""",
                        (score_key, json.dumps({"last_success_at": now.isoformat(), "next_retry_at": (now + __import__("datetime").timedelta(days=3)).isoformat(), "failures": 0}), utc_now())
                    )
            except APIError as exc:
                previous_failures = int(saved.get("failures", 0)) if isinstance(saved, dict) else 0
                retry_hours = min(6 * (2 ** min(previous_failures, 3)), 48)
                retry_at = now + __import__("datetime").timedelta(hours=retry_hours)
                conn.execute(
                    """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
                       ON CONFLICT(state_key) DO UPDATE SET state_value=excluded.state_value,updated_at=excluded.updated_at""",
                    (score_key, json.dumps({"last_attempt_at": now.isoformat(), "next_retry_at": retry_at.isoformat(), "failures": previous_failures + 1}), utc_now())
                )
                score_failed.append(league_name)
                report["warnings"].append(f"Synchronisation scores {league_name}: {exc}")

        if score_attempted == 0:
            report["scores_sync_state"] = "NOT_DUE"
        elif score_failed or score_missing_results or missing:
            report["scores_sync_state"] = "INCOMPLETE"
        else:
            report["scores_sync_state"] = "COMPLETED"
        report["scores_sync_attempted_leagues"] = score_attempted
        report["scores_sync_failed_leagues"] = score_failed
        report["scores_sync_missing_results"] = score_missing_results
        report["scores_sync_missing_leagues"] = missing
        report["scores_sync_pending_leagues"] = score_pending_leagues
        report["scores_sync_complete"] = not score_failed and not score_missing_results and not score_pending_leagues and not missing
        conn.commit()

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
        Path("reports").mkdir(parents=True, exist_ok=True)
        Path("reports/last_collection.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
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
