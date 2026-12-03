import unittest

from main import resolve_leagues


class LeagueResolutionTests(unittest.TestCase):
    def setUp(self):
        self.sports = [
            {"key": "soccer_epl", "title": "EPL", "group": "Soccer", "active": True},
            {"key": "soccer_spain_la_liga", "title": "La Liga - Spain", "group": "Soccer", "active": True},
            {"key": "soccer_austria_bundesliga", "title": "Austrian Football Bundesliga", "group": "Soccer", "active": True},
            {"key": "soccer_germany_bundesliga", "title": "Bundesliga - Germany", "group": "Soccer", "active": True},
            {"key": "soccer_italy_serie_a", "title": "Serie A - Italy", "group": "Soccer", "active": True},
            {"key": "soccer_france_ligue_one", "title": "Ligue 1 - France", "group": "Soccer", "active": True},
            {"key": "soccer_denmark_superliga", "title": "Denmark Superliga", "group": "Soccer", "active": True},
            {"key": "soccer_turkey_super_league", "title": "Turkey Super League", "group": "Soccer", "active": True},
        ]

    def test_resolves_exact_six_target_leagues(self):
        found = resolve_leagues(self.sports)
        self.assertEqual(found["Bundesliga"]["key"], "soccer_germany_bundesliga")
        self.assertEqual(found["Süper Lig"]["key"], "soccer_turkey_super_league")
        self.assertEqual(len(found), 6)

    def test_does_not_guess_when_canonical_key_missing(self):
        sports = [s for s in self.sports if s["key"] != "soccer_turkey_super_league"]
        found = resolve_leagues(sports)
        self.assertNotIn("Süper Lig", found)


if __name__ == "__main__":
    unittest.main()
