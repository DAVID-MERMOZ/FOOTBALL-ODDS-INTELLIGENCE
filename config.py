import os
DB_PATH=os.getenv("DB_PATH","data/football_odds.db")
REGIONS=os.getenv("ODDS_REGIONS","eu")
LEAGUE_ALIASES={
 "Premier League":("england","premier league"),
 "La Liga":("spain","la liga"),
 "Bundesliga":("germany","bundesliga"),
 "Serie A":("italy","serie a"),
 "Ligue 1":("france","ligue 1"),
 "Süper Lig":("turkey","super lig","süper lig"),
}
