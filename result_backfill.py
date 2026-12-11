"""Conservative backfill/cross-check of older final scores from open-matchday.

This is a daily archive only. It is deliberately restricted to fixtures at least
48 hours past kickoff. Imported scores remain provisional until The Odds API
(or another independently trusted source) verifies them.
"""
import csv
import io
import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
from pathlib import Path

import requests

from database import connect

BASE = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master"
SUMMARY_URL = f"{BASE}/build_summary.json"
SEASON = "2627"
CHECK_INTERVAL_HOURS = 6
MAX_BUILD_AGE_HOURS = 36
MIN_MATCH_AGE_HOURS = 48
MAX_LEAGUE_LATEST_AGE_DAYS = 2

LEAGUES = {
    "Premier League": ("soccer_epl", "data/ENG_1_premier-league"),
    "La Liga": ("soccer_spain_la_liga", "data/ESP_1_la-liga"),
    "Bundesliga": ("soccer_germany_bundesliga", "data/GER_1_bundesliga"),
    "Serie A": ("soccer_italy_serie_a", "data/ITA_1_serie-a"),
    "Ligue 1": ("soccer_france_ligue_one", "data/FRA_1_ligue-1"),
    "Süper Lig": ("soccer_turkey_super_league", "data/TUR_1_super-lig"),
}

ALIASES = {
    "man utd": "manchester united",
    "man united": "manchester united",
    "man city": "manchester city",
    "spurs": "tottenham hotspur",
    "wolves": "wolverhampton wanderers",
    "inter": "internazionale",
    "psg": "paris saint germain",
    "atletico madrid": "atletico de madrid",
    "athletic bilbao": "athletic club",
    "bayern munich": "bayern munchen",
    "fc bayern munchen": "bayern munchen",
    "inter milan": "internazionale",
    "inter": "internazionale",
    "ac milan": "milan",
    "as roma": "roma",
    "ssc napoli": "napoli",
    "olympique de marseille": "marseille",
    "rc strasbourg alsace": "strasbourg",
    "losc lille": "lille",
    "stade rennais": "rennes",
    "as monaco": "monaco",
    "ogc nice": "nice",
    "rc lens": "lens",
    "espanyol": "espanyol barcelona",
    "rcd espanyol de barcelona": "espanyol barcelona",
    "deportivo alaves": "alaves",
    "alaves": "alaves",
    "r racing club": "racing santander",
    "racing de santander": "racing santander",
    "erzurum bb": "erzurumspor",
    "bb erzurumspor": "erzurumspor",
    "erzurumspor fk": "erzurumspor",
}


def normalize_team(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-zA-Z0-9]+", " ", value).strip().lower()
    value = re.sub(r"\b(fc|cf|afc|sc)\b", "", value)
    value = " ".join(value.split())
    return ALIASES.get(value, value)


def team_similarity(left, right):
    a, b = normalize_team(left), normalize_team(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def parse_result_row(row):
    """Return a validated full-time score or None; blank never means zero."""
    try:
        home_goals = int(str(row.get("ft_home", "")).strip())
        away_goals = int(str(row.get("ft_away", "")).strip())
    except (TypeError, ValueError):
        return None
    if home_goals < 0 or away_goals < 0:
        return None
    expected = "H" if home_goals > away_goals else ("A" if home_goals < away_goals else "D")
    supplied = str(row.get("ft_result") or "").strip().upper()
    if supplied and supplied != expected:
        return None
    return home_goals, away_goals


def find_fixture_match(row, fixtures):
    """Require close team-name matches and a unique date/team candidate."""
    try:
        match_date = datetime.strptime(row["date"], "%Y-%m-%d").date()
    except (KeyError, TypeError, ValueError):
        return None
    candidates = []
    for fixture in fixtures:
        try:
            kickoff = datetime.fromisoformat(
                fixture["kickoff_utc"].replace("Z", "+00:00")
            )
            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if abs((kickoff.date() - match_date).days) > 1:
            continue
        home_score = team_similarity(row.get("home"), fixture["home_team"])
        away_score = team_similarity(row.get("away"), fixture["away_team"])
        if home_score < 0.88 or away_score < 0.88:
            continue
        combined = (home_score + away_score) / 2
        candidates.append((combined, home_score, away_score, fixture))
    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates:
        return None
    if len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 0.06:
        return None
    return candidates[0][3]


def apply_result_candidate(conn, fixture, score, source, build_timestamp):
    """Store provisional scores or cross-check existing scores without overwriting them."""
    home_goals, away_goals = score
    result_1x2 = "1" if home_goals > away_goals else ("X" if home_goals == away_goals else "2")
    result_btts = "YES" if home_goals > 0 and away_goals > 0 else "NO"
    provider = f"open_matchday:{source or 'unspecified'}"
    existing = conn.execute(
        """SELECT home_goals,away_goals,result_verified_at,result_source_provider
           FROM fixtures WHERE fixture_id=?""",
        (fixture["fixture_id"],)
    ).fetchone()

    if existing and existing["home_goals"] is not None and existing["away_goals"] is not None:
        status = "MATCHED" if (
            int(existing["home_goals"]) == home_goals
            and int(existing["away_goals"]) == away_goals
        ) else "CONFLICT"
        conn.execute(
            """UPDATE fixtures SET result_crosscheck_provider=?,
               result_crosscheck_updated_at=?,result_crosscheck_status=?,
               result_crosscheck_home_goals=?,result_crosscheck_away_goals=?
               WHERE fixture_id=?""",
            (provider, build_timestamp, status, home_goals, away_goals,
             fixture["fixture_id"])
        )
        return status

    conn.execute(
        """UPDATE fixtures SET status_short='FT',
           status_long='Final (provisional - open-matchday)',
           home_goals=?,away_goals=?,result_1x2=?,result_btts=?,
           result_source_provider=?,result_source_updated_at=?,
           result_crosscheck_provider=?,result_crosscheck_updated_at=?,
           result_crosscheck_status='PROVISIONAL',
           result_crosscheck_home_goals=?,result_crosscheck_away_goals=?,
           last_seen_at=?
           WHERE fixture_id=?""",
        (home_goals, away_goals, result_1x2, result_btts, provider,
         build_timestamp, provider, build_timestamp, home_goals, away_goals,
         datetime.now(timezone.utc).isoformat(), fixture["fixture_id"])
    )
    return "PROVISIONAL"


def _state(conn, key):
    row = conn.execute(
        "SELECT state_value FROM sync_state WHERE state_key=?", (key,)
    ).fetchone()
    return row["state_value"] if row else None


def _save_state(conn, key, value, now):
    conn.execute(
        """INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value,updated_at=excluded.updated_at""",
        (key, value, now.isoformat())
    )


def run(session=None, now=None):
    now = now or datetime.now(timezone.utc)
    session = session or requests.Session()
    conn = connect()
    report = {
        "provider": "open-matchday",
        "mode": "historical_backfill_and_crosscheck_only",
        "minimum_match_age_hours": MIN_MATCH_AGE_HOURS,
        "status": "NOT_DUE",
        "build_timestamp": None,
        "matches_provisional": 0,
        "existing_results_matched": 0,
        "existing_results_conflicted": 0,
        "unmatched_or_ambiguous": 0,
        "recent_matches_skipped": 0,
        "leagues_processed": {},
        "errors": []
    }
    try:
        last_check = _state(conn, "open_matchday_last_check_v5")
        if last_check:
            try:
                checked = datetime.fromisoformat(last_check.replace("Z", "+00:00"))
                if checked.tzinfo is None:
                    checked = checked.replace(tzinfo=timezone.utc)
                if now - checked < timedelta(hours=CHECK_INTERVAL_HOURS):
                    report["status"] = "CHECK_COOLDOWN"
                    return _write_report(report)
            except ValueError:
                pass

        try:
            response = session.get(SUMMARY_URL, timeout=(5, 20),
                                   headers={"User-Agent": "FootballOddsIntelligence/1.0"})
            response.raise_for_status()
            summary = response.json()
        except (requests.RequestException, ValueError) as exc:
            report["status"] = "SOURCE_UNAVAILABLE"
            report["errors"].append(str(exc))
            _save_state(conn, "open_matchday_last_check_v5", now.isoformat(), now)
            conn.commit()
            return _write_report(report)

        generated = summary.get("generated_utc")
        if not generated:
            report["status"] = "INVALID_SOURCE_METADATA"
            return _write_report(report)
        build_time = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        if build_time.tzinfo is None:
            build_time = build_time.replace(tzinfo=timezone.utc)
        report["build_timestamp"] = generated
        _save_state(conn, "open_matchday_last_check_v5", now.isoformat(), now)
        previous_build = _state(conn, "open_matchday_last_build_v5")
        # Reprocess an unchanged source build on the normal six-hour cadence.
        # A previous pass may have skipped a result because the fixture was not
        # yet in SQLite, the result was still inside the 48h safety window, or
        # team/date matching was ambiguous. Skipping identical builds forever
        # would make those records permanently unrecoverable.
        report["source_build_unchanged"] = previous_build == generated
        if now - build_time > timedelta(hours=MAX_BUILD_AGE_HOURS):
            report["status"] = "STALE_SOURCE"
            conn.commit()
            return _write_report(report)

        cutoff = now - timedelta(hours=MIN_MATCH_AGE_HOURS)
        league_meta = {item.get("league"): item for item in summary.get("leagues", [])}
        for league, (sport_key, folder) in LEAGUES.items():
            meta = league_meta.get(league) or {}
            latest = meta.get("latest")
            if meta.get("errors"):
                report["leagues_processed"][league] = {"status": "SOURCE_ERRORS"}
                report["errors"].append({"league": league, "error": "build_summary reports source errors"})
                continue
            try:
                if not latest or (now.date() - datetime.strptime(latest, "%Y-%m-%d").date()).days > MAX_LEAGUE_LATEST_AGE_DAYS:
                    report["leagues_processed"][league] = {"status": "LEAGUE_DATA_STALE"}
                    continue
            except ValueError:
                report["leagues_processed"][league] = {"status": "INVALID_LATEST_DATE"}
                continue

            try:
                csv_response = session.get(
                    f"{BASE}/{folder}/results_{SEASON}.csv",
                    timeout=(5, 25),
                    headers={"User-Agent": "FootballOddsIntelligence/1.0"}
                )
                csv_response.raise_for_status()
                reader = csv.DictReader(io.StringIO(csv_response.content.decode("utf-8-sig")))
                # Include legacy fixtures without provider_sport_key; strict team/date matching
                # plus rejection of a conflicting non-null sport key prevents cross-league matches.
                fixtures = conn.execute(
                    """SELECT fixture_id,league_name,provider_sport_key,kickoff_utc,
                              home_team,away_team,status_short,home_goals,away_goals,
                              result_verified_at,result_source_provider
                       FROM fixtures"""
                ).fetchall()
                league_stats = {"sport_key": sport_key, "rows_seen": 0, "provisional": 0, "matched": 0,
                                "conflicts": 0, "unmatched_or_ambiguous": 0,
                                "recent_skipped": 0,
                                "db_fixture_samples": [
                                    {"league": x["league_name"], "sport_key": x["provider_sport_key"],
                                     "home": x["home_team"], "away": x["away_team"],
                                     "kickoff_utc": x["kickoff_utc"], "status": x["status_short"]}
                                    for x in fixtures[:5]
                                ],
                                "final_fixture_count": sum(
                                    1 for x in fixtures if x["status_short"] in ("FT","AET","PEN")
                                ),
                                "final_fixture_samples": [
                                    {"league": x["league_name"], "sport_key": x["provider_sport_key"],
                                     "home": x["home_team"], "away": x["away_team"],
                                     "kickoff_utc": x["kickoff_utc"], "score": [x["home_goals"],x["away_goals"]]}
                                    for x in fixtures if x["status_short"] in ("FT","AET","PEN")
                                ][:8],
                                "unmatched_samples": []}
                for row in reader:
                    league_stats["rows_seen"] += 1
                    score = parse_result_row(row)
                    if score is None:
                        continue
                    fixture = find_fixture_match(row, fixtures)
                    if fixture is None:
                        league_stats["unmatched_or_ambiguous"] += 1
                        report["unmatched_or_ambiguous"] += 1
                        if len(league_stats["unmatched_samples"]) < 5:
                            league_stats["unmatched_samples"].append({
                                "date": row.get("date"), "home": row.get("home"),
                                "away": row.get("away"), "score": [row.get("ft_home"), row.get("ft_away")]
                            })
                        continue
                    if fixture["provider_sport_key"] and fixture["provider_sport_key"] != sport_key:
                        league_stats["unmatched_or_ambiguous"] += 1
                        report["unmatched_or_ambiguous"] += 1
                        continue
                    try:
                        match_kickoff = datetime.fromisoformat(
                            fixture["kickoff_utc"].replace("Z", "+00:00")
                        )
                        if match_kickoff.tzinfo is None:
                            match_kickoff = match_kickoff.replace(tzinfo=timezone.utc)
                    except (KeyError, TypeError, ValueError):
                        continue
                    if match_kickoff > cutoff:
                        league_stats["recent_skipped"] += 1
                        report["recent_matches_skipped"] += 1
                        continue
                    outcome = apply_result_candidate(
                        conn, fixture, score, row.get("source"), generated
                    )
                    if outcome == "PROVISIONAL":
                        league_stats["provisional"] += 1
                        report["matches_provisional"] += 1
                    elif outcome == "MATCHED":
                        league_stats["matched"] += 1
                        report["existing_results_matched"] += 1
                    elif outcome == "CONFLICT":
                        league_stats["conflicts"] += 1
                        report["existing_results_conflicted"] += 1
                report["leagues_processed"][league] = league_stats
                conn.commit()
            except (requests.RequestException, UnicodeDecodeError, csv.Error) as exc:
                report["errors"].append({"league": league, "error": str(exc)})
                report["leagues_processed"][league] = {"status": "FETCH_OR_PARSE_ERROR"}

        if not report["errors"]:
            _save_state(conn, "open_matchday_last_build_v5", generated, now)
        conn.commit()
        report["status"] = "UPDATED_WITH_WARNINGS" if report["errors"] else "UPDATED"
        return _write_report(report)
    finally:
        conn.close()


def _write_report(report):
    Path("reports").mkdir(parents=True, exist_ok=True)
    Path("reports/last_result_backfill.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    run()
