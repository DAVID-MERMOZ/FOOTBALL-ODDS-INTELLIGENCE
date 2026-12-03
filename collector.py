import json
from datetime import datetime, timezone, timedelta
from database import connect, upsert_fixture, insert_odds
from api_client import APIFootball, utc_now, APIError
from config import LEAGUES, current_season, REQUESTS_PER_DAY, DAILY_RESERVE, ODDS_PAGES_PER_LEAGUE

FINAL_STATUSES = {"FT", "AET", "PEN"}
CANCELLED_STATUSES = {"CANC", "PST", "ABD", "AWD", "WO"}

def outcome_1x2(home, away):
    if home is None or away is None:
        return None
    return "1" if home > away else ("X" if home == away else "2")

def outcome_btts(home, away):
    if home is None or away is None:
        return None
    return "YES" if home > 0 and away > 0 else "NO"

def classify_phase(kickoff_utc, captured_at, first_seen=False):
    if first_seen:
        return "FIRST_OBSERVED"
    try:
        kick = datetime.fromisoformat(kickoff_utc.replace("Z", "+00:00"))
        cap = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        minutes = (kick - cap).total_seconds() / 60
    except Exception:
        return "OTHER"
    if 18*60 <= minutes <= 30*60:
        return "D_MINUS_1"
    if 45 <= minutes <= 90:
        return "H_MINUS_1_WINDOW"
    if 0 <= minutes <= 15:
        return "H_MINUS_5_WINDOW"
    return "OTHER"

def parse_fixture(item, league_meta, season):
    fx = item.get("fixture", {})
    teams = item.get("teams", {})
    goals = item.get("goals", {})
    status = fx.get("status", {})
    home, away = goals.get("home"), goals.get("away")
    short = status.get("short", "NS")
    # A final status alone is not enough: never mark a result verified without
    # both regulation score fields being present and numeric.
    finished = (
        short in FINAL_STATUSES
        and isinstance(home, int)
        and isinstance(away, int)
    )
    return {
        "fixture_id": fx.get("id"),
        "league_id": league_meta["id"],
        "league_name": league_meta["name"],
        "country": league_meta["country"],
        "season": season,
        "home_team": (teams.get("home") or {}).get("name", "Unknown"),
        "away_team": (teams.get("away") or {}).get("name", "Unknown"),
        "kickoff_utc": fx.get("date"),
        "status_short": short,
        "status_long": status.get("long"),
        "home_goals": home if finished else None,
        "away_goals": away if finished else None,
        "result_1x2": outcome_1x2(home, away) if finished else None,
        "result_btts": outcome_btts(home, away) if finished else None,
        "result_verified_at": utc_now() if finished else None,
        "last_seen_at": utc_now()
    }

def market_key(name):
    n = (name or "").lower().replace("-", " ").replace("_", " ")
    if "both teams score" in n or "both teams to score" in n or n.strip() == "btts":
        return "BTTS"
    if "match winner" in n or "1x2" in n or "fulltime result" in n or "full time result" in n:
        return "1X2"
    return None

def normalize_selection(market, value, home_name, away_name):
    v = str(value or "").strip().lower()
    if market == "BTTS":
        if v in {"yes", "oui", "both teams to score - yes"} or v.startswith("yes"):
            return "YES"
        if v in {"no", "non", "both teams to score - no"} or v.startswith("no"):
            return "NO"
    if market == "1X2":
        if v in {"home", "1", home_name.lower()} or v.startswith("home"):
            return "1"
        if v in {"draw", "x", "tie"} or v.startswith("draw"):
            return "X"
        if v in {"away", "2", away_name.lower()} or v.startswith("away"):
            return "2"
    return None

def parse_odds_response(item, fixture_meta, captured_at, first_seen=False):
    out = []
    bookmakers = item.get("bookmakers") or []
    for bookmaker in bookmakers:
        bname = bookmaker.get("name") or f"bookmaker_{bookmaker.get('id','unknown')}"
        bid = bookmaker.get("id")
        for bet in bookmaker.get("bets") or []:
            mk = market_key(bet.get("name"))
            if not mk:
                continue
            for value in bet.get("values") or []:
                selection = normalize_selection(
                    mk, value.get("value"),
                    fixture_meta["home_team"], fixture_meta["away_team"]
                )
                try:
                    odd = float(value.get("odd"))
                except (TypeError, ValueError):
                    continue
                if selection and odd > 1.0:
                    out.append((
                        fixture_meta["fixture_id"], bid, bname, mk, selection,
                        odd, captured_at,
                        classify_phase(fixture_meta["kickoff_utc"], captured_at, first_seen),
                        item.get("update"), bet.get("name")
                    ))
    return out

def daily_usage(conn):
    day = datetime.now(timezone.utc).date().isoformat()
    row = conn.execute("SELECT request_count FROM api_usage WHERE usage_date=?", (day,)).fetchone()
    return row["request_count"] if row else 0

def save_usage(conn, client):
    day = datetime.now(timezone.utc).date().isoformat()
    conn.execute("""
      INSERT INTO api_usage(usage_date, request_count, last_remaining, updated_at)
      VALUES(?,?,?,?)
      ON CONFLICT(usage_date) DO UPDATE SET
        request_count=request_count+excluded.request_count,
        last_remaining=excluded.last_remaining, updated_at=excluded.updated_at
    """, (day, client.requests_made,
          int(client.remaining) if client.remaining and str(client.remaining).isdigit() else None,
          utc_now()))

def run_collection():
    # Backward-compatible entry point; all API requests now go through one shared budget.
    from main import run_pipeline
    return run_pipeline()

if __name__ == "__main__":
    run_collection()
