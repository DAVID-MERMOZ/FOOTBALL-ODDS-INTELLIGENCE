import unittest
from datetime import datetime, timezone
from main import fixture_id, parse_odds, btts_refresh_due


class OddsParsingTests(unittest.TestCase):
    def setUp(self):
        self.event = {
            "id": "provider-event-123",
            "home_team": "Home FC",
            "away_team": "Away FC",
            "bookmakers": [{
                "key": "example",
                "title": "Example Bookmaker",
                "markets": [
                    {"key": "h2h", "last_update": "2026-12-03T10:00:00Z", "outcomes": [
                        {"name": "Home FC", "price": 2.1},
                        {"name": "Draw", "price": 3.2},
                        {"name": "Away FC", "price": 3.5},
                        {"name": "Unknown", "price": 4.0},
                        {"name": "Home FC", "price": 1.0},
                    ]},
                    {"key": "btts", "last_update": "2026-12-03T10:00:00Z", "outcomes": [
                        {"name": "Yes", "price": 1.8},
                        {"name": "No", "price": 2.0},
                        {"name": "Maybe", "price": 3.0},
                    ]},
                    {"key": "totals", "outcomes": [{"name": "Over", "price": 1.9}]},
                ],
            }],
        }

    def test_fixture_id_is_stable_and_negative(self):
        self.assertEqual(fixture_id("provider-event-123"), fixture_id("provider-event-123"))
        self.assertLess(fixture_id("provider-event-123"), 0)

    def test_maps_three_way_market_and_filters_invalid_outcomes(self):
        rows = parse_odds(self.event, "2026-12-03T11:00:00+00:00")
        h2h = [r for r in rows if r[3] == "1X2"]
        self.assertEqual({r[4] for r in h2h}, {"1", "X", "2"})
        self.assertTrue(all(r[5] > 1 for r in h2h))
        self.assertEqual(len(h2h), 3)

    def test_maps_btts_yes_no_and_ignores_unknown_market_values(self):
        rows = parse_odds(self.event, "2026-12-03T11:00:00+00:00")
        btts = [r for r in rows if r[3] == "BTTS"]
        self.assertEqual({r[4] for r in btts}, {"YES", "NO"})
        self.assertEqual(len(btts), 2)

    def test_btts_refresh_is_due_when_missing_or_older_than_24_hours(self):
        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(btts_refresh_due(None, now))
        self.assertTrue(btts_refresh_due("2026-12-02T11:59:00Z", now))
        self.assertFalse(btts_refresh_due("2026-12-02T12:01:00Z", now))


if __name__ == "__main__":
    unittest.main()
