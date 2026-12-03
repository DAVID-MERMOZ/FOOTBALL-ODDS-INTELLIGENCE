"""The Odds API v4 client with explicit quota/rate-limit diagnostics."""
import os
import time
import requests


class APIError(RuntimeError):
    pass


class OddsAPI:
    def __init__(self):
        self.key = os.getenv("THE_ODDS_API_KEY", "").strip()
        if not self.key:
            raise APIError("Secret THE_ODDS_API_KEY absent.")
        self.session = requests.Session()
        self.remaining = None
        self.used = None
        self.last_cost = None
        self.requests_made = 0
        self.last_status = None
        self.last_error_body = None

    def get(self, path, params=None):
        p = dict(params or {})
        p["apiKey"] = self.key
        url = f"https://api.the-odds-api.com/v4/{path.lstrip('/')}"
        for attempt in range(3):
            self.requests_made += 1
            try:
                r = self.session.get(url, params=p, timeout=30)
            except requests.RequestException as e:
                raise APIError(f"Erreur réseau The Odds API: {e}") from e

            self.last_status = r.status_code
            for attr, header in (
                ("remaining", "x-requests-remaining"),
                ("used", "x-requests-used"),
                ("last_cost", "x-requests-last"),
            ):
                try:
                    value = r.headers.get(header)
                    if value is not None:
                        setattr(self, attr, int(value))
                except (TypeError, ValueError):
                    pass

            if r.status_code == 429:
                body = r.text[:1000]
                self.last_error_body = body
                lower = body.lower()
                quota_exhausted = any(token in lower for token in (
                    "out_of_usage_credits", "usage credits", "quota exceeded",
                    "monthly quota", "subscription quota",
                ))
                remaining_text = (
                    str(self.remaining) if self.remaining is not None
                    else r.headers.get("x-requests-remaining", "non communiqué")
                )
                if quota_exhausted or (self.remaining is not None and self.remaining <= 0):
                    raise APIError(
                        "QUOTA_CONFIRMÉMENT ÉPUISÉ (HTTP 429). "
                        f"Crédits restants={remaining_text}. Réponse fournisseur={body}"
                    )
                if attempt < 2:
                    retry_after = r.headers.get("Retry-After")
                    try:
                        delay = min(max(int(retry_after), 2), 30) if retry_after else 5 * (attempt + 1)
                    except ValueError:
                        delay = 5 * (attempt + 1)
                    time.sleep(delay)
                    continue
                raise APIError(
                    "HTTP 429 sans preuve d'épuisement du quota : possible limitation "
                    "temporaire de débit ou restriction du compte/plan. "
                    f"Crédits restants={remaining_text}; "
                    f"Retry-After={r.headers.get('Retry-After', 'absent')}; "
                    f"réponse fournisseur={body}"
                )

            if r.status_code >= 400:
                self.last_error_body = r.text[:1000]
                raise APIError(f"The Odds API HTTP {r.status_code}: {self.last_error_body}")
            try:
                return r.json()
            except ValueError as e:
                raise APIError("Réponse The Odds API non JSON.") from e

        raise APIError("Échec après tentatives de connexion.")
    

def utc_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
