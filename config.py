import os
DB_PATH=os.getenv("DB_PATH","data/football_odds.db")
REGIONS=os.getenv("ODDS_REGIONS","eu")
LEAGUE_ALIASES={
 "Premier League":("premier league","epl"),
 "La Liga":("la liga","laliga"),
 "Bundesliga":("bundesliga",),
 "Serie A":("serie a","seriea"),
 "Ligue 1":("ligue 1","ligue1"),
 "Süper Lig":("super lig","süper lig","superlig","turkish super league"),
}
