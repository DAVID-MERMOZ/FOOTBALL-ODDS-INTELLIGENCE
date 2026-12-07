import unittest
import sqlite3
from types import SimpleNamespace

from database import insert_odds

from betclic_odds import find_betclic_match, parse_betclic_match


def market(name, selections, suspended=False):
    return SimpleNamespace(name=name, suspended=suspended,
        selections=[SimpleNamespace(name=n, odds=o) for n,o in selections])


class BetclicOddsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = {"fixture_id":101,"home_team":"Erzurum BB","away_team":"Kocaelispor",
                        "kickoff_utc":"2026-12-06T10:30:00+00:00"}
        self.match = SimpleNamespace(
            id=1294121151004672, name="BB Erzurumspor - Kocaelispor",
            competition="Turquie Super Lig", date="2026-12-06T10:30:00.0000000Z",
            teams=[SimpleNamespace(name="BB Erzurumspor"),SimpleNamespace(name="Kocaelispor")],
            markets=[
                market("Résultat", [("BB Erzurumspor",3.35),("Kocaelispor",3.32),("Nul",1.92),
                                    ("BB Erzurumspor",2.95),("Nul",2.27),("Kocaelispor",2.93)], True),
                market("Résultat du match (t. rég)", [("BB Erzurumspor",2.60),("Nul",2.95),("Kocaelispor",2.52)]),
                market("Les 2 équipes marquent (t. rég)", [("Oui",1.88),("Non",1.67)]),
                market("Les 2 équipes marquent", [("Oui",4.20),("Non",1.11)], True)
            ])
    def test_find_betclic_match_matches_team_alias_and_kickoff(self):
        client=SimpleNamespace(search=lambda query:[self.match])
        self.assertEqual(find_betclic_match(client,self.fixture).id,self.match.id)
    def test_parser_selects_unsuspended_regular_time_markets(self):
        rows,diag=parse_betclic_match(self.fixture,self.match,"2026-12-06T06:07:00Z","H_MINUS_5")
        self.assertEqual(len(rows),5)
        self.assertEqual({(r[3],r[4],r[5]) for r in rows},
            {("1X2","1",2.60),("1X2","X",2.95),("1X2","2",2.52),
             ("BTTS","YES",1.88),("BTTS","NO",1.67)})
        self.assertTrue(diag["complete"])
        self.assertTrue(all(r[10]=="betclic_fr" and r[11]=="betclic_public_api" for r in rows))
        self.assertTrue(all(r[12]=="observed_at" for r in rows))
    def test_parser_accepts_numeric_1n2_labels(self):
        numeric = SimpleNamespace(
            id=7, name=self.match.name, competition=self.match.competition,
            date=self.match.date, teams=self.match.teams,
            markets=[
                market("Résultat du match (t. rég)", [("1",2.10),("N",3.20),("2",3.60)]),
                market("Les 2 équipes marquent (t. rég)", [("Oui",1.80),("Non",1.95)])
            ])
        rows, diag = parse_betclic_match(
            self.fixture, numeric, "2026-12-06T06:07:00Z", "H_MINUS_5"
        )
        self.assertEqual(len(rows), 5)
        self.assertEqual({(r[3],r[4],r[5]) for r in rows},
            {("1X2","1",2.10),("1X2","X",3.20),("1X2","2",3.60),
             ("BTTS","YES",1.80),("BTTS","NO",1.95)})
        self.assertTrue(diag["complete"])
        self.assertEqual(
            diag["market_selection_diagnostics"][0]["selection_labels"],
            ["1", "N", "2"]
        )

    def test_insert_odds_persists_source_timestamp_kind(self):
        conn=sqlite3.connect(":memory:")
        conn.execute("""CREATE TABLE odds_snapshots(
            fixture_id INTEGER,bookmaker_id INTEGER,bookmaker_name TEXT,
            market_key TEXT,selection TEXT,odd REAL,captured_at TEXT,phase TEXT,
            source_updated_at TEXT,raw_market_name TEXT,bookmaker_key TEXT,
            source_provider TEXT,source_timestamp_kind TEXT,
            UNIQUE(fixture_id,bookmaker_name,market_key,selection,odd,captured_at)
        )""")
        rows,_=parse_betclic_match(self.fixture,self.match,"2026-12-06T06:07:00Z","H_MINUS_5")
        inserted=insert_odds(conn,rows)
        count=conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        kinds={r[0] for r in conn.execute("SELECT DISTINCT source_timestamp_kind FROM odds_snapshots")}
        self.assertEqual(inserted,5)
        self.assertEqual(count,5)
        self.assertEqual(kinds,{"observed_at"})
        conn.close()

    def test_suspended_markets_are_not_used(self):
        match=SimpleNamespace(id=1,name=self.match.name,date=self.match.date,teams=self.match.teams,
            markets=[market("Résultat du match",[("BB Erzurumspor",2.6),("Nul",2.9),("Kocaelispor",2.5)],True),
                     market("Les 2 équipes marquent",[("Oui",1.8),("Non",1.9)],True)])
        rows,diag=parse_betclic_match(self.fixture,match,"2026-12-06T06:07:00Z","H_MINUS_5")
        self.assertEqual(rows,[])
        self.assertFalse(diag["complete"])


if __name__ == "__main__":
    unittest.main()
