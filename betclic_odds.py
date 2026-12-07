"""Canonical parser and matcher for Betclic's read-only public odds feed."""
from datetime import datetime, timezone
from result_backfill import normalize_team, team_similarity


def _compact(value):
    return "".join(ch for ch in normalize_team(value) if ch.isalnum())


def match_quality(fixture, match):
    teams = [getattr(team, "name", "") for team in (getattr(match, "teams", None) or [])]
    if len(teams) < 2 and getattr(match, "name", None):
        teams = match.name.split(" - ", 1)
    if len(teams) < 2:
        return None
    direct = (team_similarity(fixture["home_team"], teams[0]) +
              team_similarity(fixture["away_team"], teams[1])) / 2
    reverse = (team_similarity(fixture["home_team"], teams[1]) +
               team_similarity(fixture["away_team"], teams[0])) / 2
    if max(direct, reverse) < 0.88:
        return None
    try:
        kickoff = datetime.fromisoformat(fixture["kickoff_utc"].replace("Z", "+00:00"))
        match_date = datetime.fromisoformat(match.date.replace("Z", "+00:00"))
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        if match_date.tzinfo is None:
            match_date = match_date.replace(tzinfo=timezone.utc)
        if abs((kickoff - match_date).total_seconds()) > 6 * 3600:
            return None
    except (AttributeError, TypeError, ValueError):
        return None
    return max(direct, reverse)


def find_betclic_match(client, fixture):
    for query in (fixture["home_team"], fixture["away_team"]):
        try:
            candidates = client.search(query) or []
        except Exception:
            candidates = []
        scored = []
        for match in candidates:
            if not getattr(match, "id", None):
                continue
            quality = match_quality(fixture, match)
            if quality is not None:
                scored.append((quality, match))
        scored.sort(key=lambda item: item[0], reverse=True)
        if scored:
            if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.04:
                return None
            return scored[0][1]
    return None


def _map_1x2(market, fixture):
    if getattr(market, "suspended", False):
        return None
    selections = getattr(market, "selections", []) or []
    if len(selections) != 3:
        return None
    mapped = {}
    for selection in selections:
        compact = _compact(selection.name)
        # Betclic's public feed can expose either team names or compact 1/N/2
        # labels for the same three-way result market.
        if compact in ("nul", "n", "matchnul", "draw", "tie", "x"):
            key = "X"
        elif compact in ("1", "domicile", "home"):
            key = "1"
        elif compact in ("2", "exterieur", "away"):
            key = "2"
        elif team_similarity(selection.name, fixture["home_team"]) >= 0.88:
            key = "1"
        elif team_similarity(selection.name, fixture["away_team"]) >= 0.88:
            key = "2"
        else:
            return None
        try:
            price = float(selection.odds)
        except (TypeError, ValueError):
            return None
        if price <= 1 or key in mapped:
            return None
        mapped[key] = price
    return mapped if set(mapped) == {"1", "X", "2"} else None


def _map_btts(market):
    if getattr(market, "suspended", False):
        return None
    name = _compact(getattr(market, "name", ""))
    if not any(token in name for token in ("equipesmarquent", "bothteams", "btts")):
        return None
    selections = getattr(market, "selections", []) or []
    if len(selections) != 2:
        return None
    mapped = {}
    for selection in selections:
        label = _compact(selection.name)
        if label in ("oui", "yes"):
            key = "YES"
        elif label in ("non", "no"):
            key = "NO"
        else:
            return None
        try:
            price = float(selection.odds)
        except (TypeError, ValueError):
            return None
        if price <= 1 or key in mapped:
            return None
        mapped[key] = price
    return mapped if set(mapped) == {"YES", "NO"} else None


def parse_betclic_match(fixture, match, captured_at, phase):
    markets = getattr(match, "markets", []) or []
    one_x_two, btts = [], []
    for market in markets:
        market_name = getattr(market, "name", "") or ""
        compact_name = _compact(market_name)
        if "resultat" in compact_name or "vainqueur" in compact_name:
            mapped = _map_1x2(market, fixture)
            if mapped:
                priority = (0 if "resultatdumatch" in compact_name else 1)
                priority += (0 if "treg" in compact_name else 2)
                one_x_two.append((priority, market, mapped))
        mapped_btts = _map_btts(market)
        if mapped_btts:
            btts.append((0 if "treg" in compact_name else 1, market, mapped_btts))

    one_x_two.sort(key=lambda item: item[0])
    btts.sort(key=lambda item: item[0])
    rows, chosen = [], []
    if one_x_two:
        _, market, mapped = one_x_two[0]
        chosen.append(market.name)
        for selection in ("1", "X", "2"):
            rows.append((
                fixture["fixture_id"], None, "Betclic France", "1X2", selection,
                mapped[selection], captured_at, phase, captured_at, market.name,
                "betclic_fr", "betclic_public_api", "observed_at"
            ))
    if btts:
        _, market, mapped = btts[0]
        chosen.append(market.name)
        for selection in ("YES", "NO"):
            rows.append((
                fixture["fixture_id"], None, "Betclic France", "BTTS", selection,
                mapped[selection], captured_at, phase, captured_at, market.name,
                "betclic_fr", "betclic_public_api", "observed_at"
            ))
    return rows, {
        "match_id": getattr(match, "id", None),
        "match_name": getattr(match, "name", None),
        "competition": getattr(match, "competition", None),
        "match_date": getattr(match, "date", None),
        "markets_seen": [getattr(m, "name", "") for m in markets],
        "market_selection_diagnostics": [
            {
                "name": getattr(m, "name", ""),
                "suspended": bool(getattr(m, "suspended", False)),
                "selection_count": len(getattr(m, "selections", []) or []),
                "selection_labels": [
                    str(getattr(selection, "name", ""))
                    for selection in (getattr(m, "selections", []) or [])
                ],
            }
            for m in markets
            if "resultat" in _compact(getattr(m, "name", "")) or "vainqueur" in _compact(getattr(m, "name", ""))
        ],
        "markets_selected": chosen,
        "complete": len(rows) == 5
    }
