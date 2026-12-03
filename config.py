import os
from datetime import datetime, timezone

API_BASE_URL = "https://v3.football.api-sports.io"
API_KEY = os.getenv("API_FOOTBALL_KEY", "").strip()
DB_PATH = os.getenv("DB_PATH", "data/football_odds.db")
TIMEZONE = os.getenv("TIMEZONE", "Africa/Douala")
REQUESTS_PER_DAY = int(os.getenv("MAX_DAILY_REQUESTS", "100"))
DAILY_RESERVE = int(os.getenv("DAILY_RESERVE", "10"))
ODDS_PAGES_PER_LEAGUE = int(os.getenv("ODDS_PAGES_PER_LEAGUE", "2"))
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "25"))

# API-Football league IDs (stable IDs); season is selected dynamically.
LEAGUES = [
    {"id": 39, "name": "Premier League", "country": "England"},
    {"id": 140, "name": "La Liga", "country": "Spain"},
    {"id": 78, "name": "Bundesliga", "country": "Germany"},
    {"id": 135, "name": "Serie A", "country": "Italy"},
    {"id": 61, "name": "Ligue 1", "country": "France"},
    {"id": 203, "name": "Süper Lig", "country": "Türkiye"},
]

def current_season():
    now = datetime.now(timezone.utc)
    # European season start-year: Aug-Dec uses current year; Jan-Jul uses previous year.
    return now.year if now.month >= 7 else now.year - 1
