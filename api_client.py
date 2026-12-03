import requests
from datetime import datetime, timezone
from config import API_BASE_URL, API_KEY, HTTP_TIMEOUT, DAILY_RESERVE

class APIError(RuntimeError):
    pass

class APIFootball:
    """Single API client with a hard per-run request ceiling."""
    def __init__(self, max_requests=0):
        if not API_KEY:
            raise APIError("Secret API_FOOTBALL_KEY absent.")
        self.session = requests.Session()
        self.session.headers.update({"x-apisports-key": API_KEY})
        self.max_requests = max(0, int(max_requests))
        self.requests_made = 0
        self.remaining = None
        self.last_paging = {}

    def get(self, endpoint, params=None):
        if self.requests_made >= self.max_requests:
            raise APIError(f"Budget de cette exécution épuisé ({self.max_requests} requêtes maximum).")
        if self.remaining is not None:
            try:
                if int(self.remaining) <= DAILY_RESERVE:
                    raise APIError(f"Arrêt préventif : réserve fournisseur atteinte ({self.remaining} requêtes restantes).")
            except (TypeError, ValueError):
                pass
        url = f"{API_BASE_URL}/{endpoint.lstrip('/')}"
        # Count before sending: a timeout may still have consumed provider quota.
        self.requests_made += 1
        try:
            response = self.session.get(url, params=params or {}, timeout=HTTP_TIMEOUT)
        except requests.RequestException as exc:
            raise APIError(f"Erreur réseau API-Football: {exc}") from exc
        self.remaining = response.headers.get("x-ratelimit-requests-remaining", self.remaining)
        if response.status_code == 429:
            raise APIError("Quota ou limite de débit API atteint (HTTP 429).")
        if response.status_code >= 400:
            raise APIError(f"API HTTP {response.status_code}: {response.text[:500]}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise APIError("Réponse API non JSON.") from exc
        if payload.get("errors"):
            raise APIError(f"Erreur API: {payload['errors']}")
        self.last_paging = payload.get("paging", {}) or {}
        return payload.get("response", []), self.last_paging

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
