"""The Odds API v4 client with provider quota tracking."""
import os, requests
class APIError(RuntimeError): pass
class OddsAPI:
    def __init__(self):
        self.key=os.getenv("THE_ODDS_API_KEY","").strip()
        if not self.key: raise APIError("Secret THE_ODDS_API_KEY absent.")
        self.session=requests.Session(); self.remaining=None; self.used=None; self.last_cost=None; self.requests_made=0
    def get(self,path,params=None):
        p=dict(params or {}); p["apiKey"]=self.key; self.requests_made+=1
        try: r=self.session.get(f"https://api.the-odds-api.com/v4/{path.lstrip('/')}",params=p,timeout=30)
        except requests.RequestException as e: raise APIError(f"Erreur réseau The Odds API: {e}") from e
        for attr,h in (("remaining","x-requests-remaining"),("used","x-requests-used"),("last_cost","x-requests-last")):
            try:
                if r.headers.get(h) is not None: setattr(self,attr,int(r.headers[h]))
            except ValueError: pass
        if r.status_code==429: raise APIError("Quota The Odds API épuisé (HTTP 429).")
        if r.status_code>=400: raise APIError(f"The Odds API HTTP {r.status_code}: {r.text[:500]}")
        try: return r.json()
        except ValueError as e: raise APIError("Réponse The Odds API non JSON.") from e
def utc_now():
    from datetime import datetime,timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
