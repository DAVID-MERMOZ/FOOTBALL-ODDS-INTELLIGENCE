"""Daily adaptive collection from The Odds API; no fabricated odds or scores."""
import hashlib,json,re
from datetime import datetime,timezone
from database import connect,insert_odds
from odds_api_client import OddsAPI,APIError,utc_now
from config import LEAGUE_ALIASES,REGIONS

def fixture_id(event_id): return -(int(hashlib.sha256(event_id.encode()).hexdigest()[:15],16)+1)
def norm(s): return re.sub(r"[^a-z0-9]+"," ",(s or "").lower()).strip()
def resolve_leagues(sports):
    """Resolve only exact canonical sport keys or unique exact league titles."""
    out = {}
    for name, aliases in LEAGUE_ALIASES.items():
        active = [
            s for s in sports
            if s.get("group", "").lower() == "soccer" and s.get("active", True)
        ]
        canonical_key = aliases[0]
        exact_key = [s for s in active if s.get("key") == canonical_key]
        if len(exact_key) == 1:
            out[name] = exact_key[0]
            continue
        title_aliases = {norm(a) for a in aliases[1:]}
        exact_title = [
            s for s in active if norm(s.get("title", "")) in title_aliases
        ]
        if len(exact_title) == 1:
            out[name] = exact_title[0]
        # Ambiguous or missing leagues are deliberately omitted, never guessed.
    return out
def collection_status(collection_complete, scores_sync_complete=True, btts_sync_complete=True):
    """Return SUCCESS only when collection and both market/result syncs are complete."""
    return "SUCCESS" if collection_complete and scores_sync_complete and btts_sync_complete else "PARTIAL"


def btts_refresh_due(last_snapshot, now, refresh_hours=24):
    """Refresh missing BTTS immediately, then at most once per refresh interval."""
    if not last_snapshot:
        return True
    try:
        previous = datetime.fromisoformat(last_snapshot.replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        return (current - previous).total_seconds() >= refresh_hours * 3600
    except (TypeError, ValueError):
        # An unreadable timestamp must not silently suppress BTTS collection.
        return True

def select_btts_candidates(candidates, limit, start_after=None):
    """Select stale BTTS events round-robin, continuing after the last serviced league."""
    if limit <= 0:
        return []
    grouped = {}
    for candidate in candidates:
        grouped.setdefault(candidate["league"], []).append(candidate)
    for league in grouped:
        grouped[league].sort(key=lambda item: item["kickoff"])
    selected = []
    leagues = sorted(grouped)
    if start_after in leagues:
        pivot = leagues.index(start_after) + 1
        leagues = leagues[pivot:] + leagues[:pivot]
    while len(selected) < limit:
        added = False
        for league in leagues:
            if grouped[league] and len(selected) < limit:
                selected.append(grouped[league].pop(0))
                added = True
        if not added:
            break
    return selected


def save_scores_sync_state(c, now, complete):
    """Advance the score-sync checkpoint only after every league was checked."""
    if not complete:
        return False
    c.execute("""INSERT INTO sync_state(state_key,state_value,updated_at)
      VALUES('scores_last_sync',?,?)
      ON CONFLICT(state_key) DO UPDATE SET
        state_value=excluded.state_value, updated_at=excluded.updated_at""",
      (now.isoformat(), utc_now()))
    return True

def ensure_columns(c):
    for t,col in [("fixtures","provider_event_id"),("fixtures","provider_sport_key"),("fixtures","source_provider"),("odds_snapshots","source_provider"),("odds_snapshots","bookmaker_key"),("odds_snapshots","source_timestamp_kind")]:
        if col not in {r[1] for r in c.execute(f"PRAGMA table_info({t})")}:
            c.execute(f"ALTER TABLE {t} ADD COLUMN {col} TEXT")
    c.commit()
def upsert_event(c,e,s):
    fid=fixture_id(e["id"]); now=utc_now()
    # Existing fixtures table remains intact; provider identity is stored separately.
    c.execute("""INSERT INTO fixtures(fixture_id,league_id,league_name,country,season,home_team,away_team,kickoff_utc,status_short,status_long,last_seen_at,provider_event_id,provider_sport_key,source_provider)
    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(fixture_id) DO UPDATE SET last_seen_at=excluded.last_seen_at,
    home_team=excluded.home_team,away_team=excluded.away_team,kickoff_utc=excluded.kickoff_utc""",
    (fid,int(hashlib.sha256(s["key"].encode()).hexdigest()[:7],16),s.get("title",s["key"]),"",datetime.now(timezone.utc).year,e["home_team"],e["away_team"],e["commence_time"],"NS","Scheduled",now,e["id"],s["key"],"the_odds_api"))
    return fid
def parse_odds(e,captured):
    rows=[]; fid=fixture_id(e["id"])
    for b in e.get("bookmakers",[]):
      bookmaker_key = str(b.get("key") or "").strip().lower() or None
      for m in b.get("markets",[]):
        key=m.get("key")
        if key not in ("h2h","btts"): continue
        mk="1X2" if key=="h2h" else "BTTS"
        for o in m.get("outcomes",[]):
          n=o.get("name","")
          if key=="h2h":
            sel="1" if n==e["home_team"] else ("2" if n==e["away_team"] else ("X" if n.lower()=="draw" else None))
          else: sel=n.upper() if n.lower() in ("yes","no") else None
          try: price=float(o["price"])
          except (KeyError,TypeError,ValueError): continue
          if sel and price>1:
            rows.append((fid,None,b.get("title") or b.get("key","unknown"),mk,sel,price,captured,"PREMATCH",m.get("last_update"),key,bookmaker_key,"the_odds_api"))
    return rows
def main():
    now=datetime.now(timezone.utc); c=connect(); ensure_columns(c); api=OddsAPI()
    log=c.execute("INSERT INTO collection_log(started_at,mode,status,details) VALUES(?,?,?,?)",(utc_now(),"the_odds_api","RUNNING","daily")).lastrowid
    report={"resolved":{},"events":0,"odds_rows":0,"btts_calls":0,"scores_verified":0,"warnings":[],"collection_complete":True,"btts_sync_complete":True,"btts_candidates":0,"btts_selected":0,"btts_state":"NOT_EVALUATED","scores_sync_state":"NOT_DUE"}
    btts_day_key = f"btts_attempts_{now.date().isoformat()}"
    btts_state = c.execute("SELECT state_value FROM sync_state WHERE state_key=?", (btts_day_key,)).fetchone()
    btts_attempts = int(btts_state["state_value"]) if btts_state else 0
    try:
      leagues=resolve_leagues(api.get("sports")); report["resolved"]={k:v["key"] for k,v in leagues.items()}
      report["unresolved_leagues"]=[k for k in LEAGUE_ALIASES if k not in leagues]
      if report["unresolved_leagues"]:
        report["collection_complete"] = False
        report["warnings"].append("Ligues non résolues: " + ", ".join(report["unresolved_leagues"]))
      btts_candidates = []
      btts_candidate_ids = set()
      btts_diagnostics = {
        "events_endpoint_total": 0, "future_events": 0,
        "past_or_live_events": 0, "invalid_kickoff": 0,
        "fresh_btts": 0, "missing_or_stale_btts": 0,
        "candidates_by_league": {}
      }
      for name,s in leagues.items():
        if api.remaining is not None and api.remaining<=0:
          report["collection_complete"] = False
          report["warnings"].append("Quota épuisé avant la collecte de toutes les ligues.")
          break
        events=api.get(f"sports/{s['key']}/odds",{"regions":REGIONS,"markets":"h2h","oddsFormat":"decimal","dateFormat":"iso"})
        report["events"]+=len(events)
        for e in events:
          fid=upsert_event(c,e,s); report["odds_rows"]+=insert_odds(c,parse_odds(e,utc_now()))
          latest = c.execute(
            "SELECT MAX(captured_at) AS captured_at FROM odds_snapshots WHERE fixture_id=? AND market_key='BTTS'",
            (fid,),
          ).fetchone()["captured_at"]
          try:
            kickoff = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
              kickoff = kickoff.replace(tzinfo=timezone.utc)
          except (KeyError, TypeError, ValueError):
            kickoff = None
          if kickoff is None:
            btts_diagnostics["invalid_kickoff"] += 1
          elif kickoff > now:
            btts_diagnostics["future_events"] += 1
            if btts_refresh_due(latest, now):
              item={"league": name, "sport_key": s["key"],
                    "event_id": e["id"], "kickoff": kickoff}
              btts_candidates.append(item)
              btts_candidate_ids.add(e["id"])
              btts_diagnostics["missing_or_stale_btts"] += 1
            else:
              btts_diagnostics["fresh_btts"] += 1
          else:
            btts_diagnostics["past_or_live_events"] += 1
          c.commit()

        # IMPORTANT: /odds only lists fixtures already offered by bookmakers.
        # The free /events endpoint provides the complete in-play + upcoming event list.
        # Use it as the authoritative BTTS candidate source so fixtures without 1X2
        # prices are not silently excluded from BTTS collection.
        try:
          event_list = api.get(f"sports/{s['key']}/events", {"dateFormat":"iso"})
          if not isinstance(event_list, list):
            raise APIError("Réponse /events invalide: liste attendue.")
          btts_diagnostics["events_endpoint_total"] += len(event_list)
          for e in event_list:
            try:
              kickoff=datetime.fromisoformat(e["commence_time"].replace("Z","+00:00"))
              if kickoff.tzinfo is None: kickoff=kickoff.replace(tzinfo=timezone.utc)
            except (KeyError,TypeError,ValueError):
              btts_diagnostics["invalid_kickoff"] += 1
              continue
            if kickoff <= now:
              btts_diagnostics["past_or_live_events"] += 1
              continue
            btts_diagnostics["future_events"] += 1
            fid=upsert_event(c,e,s)
            latest=c.execute(
              "SELECT MAX(captured_at) AS captured_at FROM odds_snapshots WHERE fixture_id=? AND market_key='BTTS'",
              (fid,)
            ).fetchone()["captured_at"]
            # Force a real BTTS refresh for every upcoming event during this
            # recovery run. Existing snapshots are retained; UNIQUE constraints
            # prevent duplicate rows, while the new capture verifies current coverage.
            if not btts_refresh_due(latest,now):
              btts_diagnostics["fresh_btts"] += 1
            if e["id"] not in btts_candidate_ids:
              btts_candidates.append({"league":name,"sport_key":s["key"],
                                      "event_id":e["id"],"kickoff":kickoff})
              btts_candidate_ids.add(e["id"])
              btts_diagnostics["missing_or_stale_btts"] += 1
            c.commit()
        except APIError as ex:
          report["btts_sync_complete"] = False
          report["warnings"].append(f"Liste événements BTTS {name}: {ex}")
        btts_diagnostics["candidates_by_league"][name] = sum(
          1 for item in btts_candidates if item["league"] == name
        )
      report["btts_diagnostics"] = btts_diagnostics
      # Spend the small BTTS budget fairly across all leagues, not in league-loop order.
      # Full BTTS coverage: no artificial daily cap and no local quota-based truncation.
      btts_slots = len(btts_candidates)
      rotation_state = c.execute("SELECT state_value FROM sync_state WHERE state_key='btts_last_league'").fetchone()
      last_btts_league = rotation_state["state_value"] if rotation_state else None
      report["btts_candidates"] = len(btts_candidates)
      selected_btts = select_btts_candidates(btts_candidates, btts_slots, last_btts_league)
      report["btts_selected"] = len(selected_btts)
      if selected_btts:
        report["btts_state"] = "ATTEMPTED"
      elif not btts_candidates:
        report["btts_state"] = "NO_ELIGIBLE_FIXTURES"
      else:
        report["btts_state"] = "NO_REQUEST_SELECTED"
      for candidate in selected_btts:
        btts_attempts += 1
        c.execute("""INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
          ON CONFLICT(state_key) DO UPDATE SET state_value=excluded.state_value,updated_at=excluded.updated_at""",
          (btts_day_key, str(btts_attempts), utc_now()))
        c.execute("""INSERT INTO sync_state(state_key,state_value,updated_at) VALUES(?,?,?)
          ON CONFLICT(state_key) DO UPDATE SET state_value=excluded.state_value,updated_at=excluded.updated_at""",
          ("btts_last_league", candidate["league"], utc_now()))
        c.commit()
        try:
          detail=api.get(f"sports/{candidate['sport_key']}/events/{candidate['event_id']}/odds",{"regions":REGIONS,"markets":"btts","oddsFormat":"decimal","dateFormat":"iso"})
          if not isinstance(detail,dict):
            raise APIError("Réponse BTTS invalide: objet attendu.")
          parsed_btts = parse_odds(detail,utc_now())
          if not parsed_btts:
            raise APIError("Aucune cote BTTS YES/NO exploitable; marché absent ou réponse vide.")
          inserted = insert_odds(c,parsed_btts)
          c.commit()
          report["odds_rows"]+=inserted
          report["btts_calls"]+=1
          report["btts_state"] = "COMPLETED"
        except APIError as ex:
          report["btts_sync_complete"] = False
          report["btts_state"] = "FAILED"
          report["warnings"].append(f"BTTS {candidate['league']}: {ex}")
      # Final scores are queried weekly: daysFrom=3 costs 2 credits per league.
      state=c.execute("SELECT state_value FROM sync_state WHERE state_key='scores_last_sync'").fetchone()
      # daysFrom=3 only covers a rolling 3-day window; sync at least every 3 days.
      due=not state or (now-datetime.fromisoformat(state["state_value"])).total_seconds()>=3*86400
      if due:
        report["scores_sync_state"] = "ATTEMPTED"
        scores_sync_complete = not bool(report["unresolved_leagues"])
        for name,s in leagues.items():
          if api.remaining is not None and api.remaining<2:
            report["warnings"].append("Scores: crédits insuffisants; synchronisation à reprendre au prochain passage.")
            scores_sync_complete = False
            break
          try:
            for e in api.get(f"sports/{s['key']}/scores",{"daysFrom":3,"dateFormat":"iso"}):
              if not e.get("completed"): continue
              scores={x.get("name"):x.get("score") for x in (e.get("scores") or [])}
              try: h=int(scores[e["home_team"]]); a=int(scores[e["away_team"]])
              except (KeyError,TypeError,ValueError): continue
              fid=fixture_id(e["id"]); r1="1" if h>a else ("X" if h==a else "2"); rb="YES" if h>0 and a>0 else "NO"
              cur=c.execute("""UPDATE fixtures SET status_short='FT',status_long='Final',home_goals=?,away_goals=?,result_1x2=?,result_btts=?,result_verified_at=?,last_seen_at=?
                WHERE fixture_id=? AND provider_event_id=?""",(h,a,r1,rb,utc_now(),utc_now(),fid,e["id"]))
              report["scores_verified"]+=cur.rowcount
          except APIError as ex:
            report["warnings"].append(f"Scores {name}: {ex}")
            scores_sync_complete = False
        report["scores_sync_complete"] = scores_sync_complete
        report["scores_sync_state"] = "COMPLETED" if scores_sync_complete else "INCOMPLETE"
        save_scores_sync_state(c, now, scores_sync_complete)
      c.execute("""INSERT INTO api_usage(usage_date,request_count,last_remaining,updated_at) VALUES(?,?,?,?)
        ON CONFLICT(usage_date) DO UPDATE SET request_count=request_count+excluded.request_count,last_remaining=excluded.last_remaining,updated_at=excluded.updated_at""",(now.date().isoformat(),api.requests_made,api.remaining,utc_now()))
      # Auditable market-level coverage: count persisted BTTS selections separately.
      btts_rows = c.execute("""
        SELECT selection, COUNT(*) AS rows, COUNT(DISTINCT fixture_id) AS fixtures,
               COUNT(DISTINCT bookmaker_name) AS bookmakers,
               MAX(captured_at) AS latest_capture
        FROM odds_snapshots
        WHERE market_key='BTTS'
        GROUP BY selection ORDER BY selection
      """).fetchall()
      report["btts_database"] = {
        "total_rows": sum(int(r["rows"]) for r in btts_rows),
        "by_selection": {r["selection"]: {
          "rows": int(r["rows"]), "fixtures": int(r["fixtures"]),
          "bookmakers": int(r["bookmakers"]), "latest_capture": r["latest_capture"]
        } for r in btts_rows},
        "fixtures_with_btts": c.execute(
          "SELECT COUNT(DISTINCT fixture_id) FROM odds_snapshots WHERE market_key='BTTS'"
        ).fetchone()[0],
        "yes_no_pairs": c.execute("""
          SELECT COUNT(*) FROM (
            SELECT fixture_id, bookmaker_name
            FROM odds_snapshots WHERE market_key='BTTS'
            GROUP BY fixture_id, bookmaker_name
            HAVING SUM(CASE WHEN selection='YES' THEN 1 ELSE 0 END)>0
               AND SUM(CASE WHEN selection='NO' THEN 1 ELSE 0 END)>0
          )
        """).fetchone()[0]
      }
      report.update({"api_calls":api.requests_made,"credits_remaining":api.remaining,"credits_used_month":api.used,"last_call_cost":api.last_cost})
      final_status = collection_status(report["collection_complete"], report.get("scores_sync_complete", True), report["btts_sync_complete"])
      report["status"] = final_status
      c.execute("UPDATE collection_log SET finished_at=?,requests_used=?,status=?,details=? WHERE id=?",(utc_now(),api.requests_made,final_status,json.dumps(report,ensure_ascii=False),log)); c.commit()
      print(json.dumps(report,ensure_ascii=False,indent=2)); return report
    except Exception as ex:
      c.execute("UPDATE collection_log SET finished_at=?,requests_used=?,status='ERROR',details=? WHERE id=?",(utc_now(),api.requests_made,str(ex)[:1500],log)); c.commit(); raise
    finally: c.close()
if __name__=="__main__": main()
