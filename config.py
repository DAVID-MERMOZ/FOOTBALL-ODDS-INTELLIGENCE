import os
DB_PATH=os.getenv("DB_PATH","data/football_odds.db")
REGIONS=os.getenv("ODDS_REGIONS","eu")
# Common title/key variants; actual active keys are always resolved from /sports.
LEAGUE_ALIASES={
 "Premier League":("england","premier league","epl"),
 "La Liga":("spain","la liga","laliga"),
 "Bundesliga":("germany","bundesliga"),
 "Serie A":("italy","serie a","seriea"),
 "Ligue 1":("france","ligue 1","ligue1"),
 "Süper Lig":("turkey","super lig","süper lig","superlig","turkish super league"),
}
