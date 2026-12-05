import os

DB_PATH = os.getenv("DB_PATH", "data/football_odds.db")
REGIONS = os.getenv("ODDS_REGIONS", "eu")  # Legacy collector only.
BOOKMAKERS = os.getenv("ODDS_BOOKMAKERS", "betclic_fr").strip()

# Canonical The Odds API sport keys prevent substring collisions
# (e.g. Austria Bundesliga vs Germany Bundesliga).
LEAGUE_ALIASES = {
    "Premier League": ("soccer_epl", "premier league", "epl"),
    "La Liga": ("soccer_spain_la_liga", "la liga", "laliga"),
    "Bundesliga": ("soccer_germany_bundesliga", "bundesliga"),
    "Serie A": ("soccer_italy_serie_a", "serie a", "seriea"),
    "Ligue 1": ("soccer_france_ligue_one", "ligue 1", "ligue1"),
    "Süper Lig": ("soccer_turkey_super_league", "super lig", "süper lig", "superlig", "turkish super league"),
}
