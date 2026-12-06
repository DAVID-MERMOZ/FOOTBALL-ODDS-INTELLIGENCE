"""One-time, read-only diagnostic of Betclic's public offering API.

This probe never places bets and does not persist odds into the production database.
"""
import json
import re
import unicodedata
from pathlib import Path
from datetime import datetime, timezone

from betclic_api import BetclicClient
from betclic_api.client import MARKET_CODES

TARGET_HOME = "Erzurum BB"
TARGET_AWAY = "Kocaelispor"
TARGET_HOME_ALIASES = ("erzurum bb", "erzurumspor", "erzurumspor fk")
TARGET_AWAY_ALIASES = ("kocaelispor", "kocaeli")


def norm(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def is_target(match):
    names = [norm(t.name) for t in (match.teams or [])]
    if not names and match.name:
        names = [norm(x) for x in match.name.split(" - ", 1)]
    home_aliases = [norm(x) for x in TARGET_HOME_ALIASES]
    away_aliases = [norm(x) for x in TARGET_AWAY_ALIASES]
    home_found = any(alias in name or name in alias for alias in home_aliases for name in names)
    away_found = any(alias in name or name in alias for alias in away_aliases for name in names)
    return home_found and away_found


def market_payload(markets):
    return [{
        "name": market.name,
        "suspended": bool(market.suspended),
        "selections": [{"name": s.name, "odds": s.odds} for s in market.selections]
    } for market in markets]


def run():
    report = {
        "source": "Betclic public offering API via TapsHTS/betclic-api",
        "read_only": True,
        "target": f"{TARGET_HOME} - {TARGET_AWAY}",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": "STARTED",
        "search_results": 0,
        "match_id": None,
        "match_name": None,
        "competition": None,
        "match_date": None,
        "all_market_names": [],
        "one_x_two_markets": [],
        "btts_markets": [],
        "errors": []
    }
    client = BetclicClient(locale="fr", timeout=(5, 12))
    candidates = {}
    for query in (TARGET_HOME, TARGET_AWAY):
        try:
            for match in client.search(query):
                if match.id:
                    candidates[match.id] = match
        except Exception as exc:
            report["errors"].append(f"search {query}: {exc}")

    target_matches = [m for m in candidates.values() if is_target(m)]
    if not target_matches:
        try:
            for offset in (0, 40, 80):
                page = client.get_matches("football", offset=offset)
                for match in page.get("matches", []):
                    if match.id:
                        candidates[match.id] = match
                if offset + 40 >= int(page.get("total", 0)):
                    break
        except Exception as exc:
            report["errors"].append(f"get_matches: {exc}")
        target_matches = [m for m in candidates.values() if is_target(m)]

    report["search_results"] = len(candidates)
    report["candidate_matches"] = [{
        "id": m.id, "name": m.name, "competition": m.competition,
        "date": m.date, "teams": [t.name for t in (m.teams or [])]
    } for m in list(candidates.values())[:20]]
    report["target_match_found"] = bool(target_matches)

    if target_matches:
        match = target_matches[0]
    else:
        # If this event is not on Betclic's board, test one event from a target competition.
        allowed = ("premier league", "la liga", "bundesliga", "serie a", "ligue 1", "süper lig", "super lig")
        samples = [m for m in candidates.values()
                   if m.competition and any(k in m.competition.lower() for k in allowed)]
        if not samples:
            report["status"] = "TARGET_NOT_FOUND_NO_SAMPLE"
            return write_report(report)
        match = samples[0]
        report["sample_match_used"] = True
    report.update({
        "match_id": match.id,
        "match_name": match.name,
        "competition": match.competition,
        "match_date": match.date
    })
    all_markets = []
    try:
        detail = client.get_match(match.id)
        all_markets.extend(detail.markets or [])
    except Exception as exc:
        report["errors"].append(f"get_match_all: {exc}")
    try:
        goals = client.get_match(match.id, market_code=MARKET_CODES["goals"])
        all_markets.extend(goals.markets or [])
    except Exception as exc:
        report["errors"].append(f"get_match_goals: {exc}")

    dedup = {}
    for market in all_markets:
        key = (market.name, tuple((s.name, s.odds) for s in market.selections))
        dedup[key] = market
    markets = list(dedup.values())
    report["all_market_names"] = [m.name for m in markets]
    for market in markets:
        name = norm(market.name)
        payload = market_payload([market])[0]
        if "resultat" in name or "vainqueur" in name:
            report["one_x_two_markets"].append(payload)
        if ("marquent" in name and "equipes" in name) or "bothteams" in name or "btts" in name:
            report["btts_markets"].append(payload)

    if report["target_match_found"]:
        report["status"] = "BTTS_FOUND" if report["btts_markets"] else "BTTS_NOT_RETURNED"
    else:
        report["status"] = "SAMPLE_BTTS_FOUND" if report["btts_markets"] else "SAMPLE_BTTS_NOT_RETURNED"
    return write_report(report)


def write_report(report):
    Path("reports").mkdir(parents=True, exist_ok=True)
    Path("reports/betclic_probe.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    run()
