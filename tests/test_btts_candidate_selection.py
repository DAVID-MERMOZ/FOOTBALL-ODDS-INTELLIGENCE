import unittest
from datetime import datetime, timezone, timedelta
from main import select_btts_candidates


class TestBttsCandidateSelection(unittest.TestCase):
    def setUp(self):
        base = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
        self.candidates = [
            {"league": "Premier League", "event_id": "epl-late", "kickoff": base + timedelta(hours=4)},
            {"league": "Premier League", "event_id": "epl-early", "kickoff": base + timedelta(hours=1)},
            {"league": "La Liga", "event_id": "laliga-early", "kickoff": base + timedelta(hours=2)},
            {"league": "Serie A", "event_id": "seriea-early", "kickoff": base + timedelta(minutes=30)},
        ]

    def test_budget_rotates_across_leagues(self):
        selected = select_btts_candidates(self.candidates, 3)
        self.assertEqual(
            {item["league"] for item in selected},
            {"Premier League", "La Liga", "Serie A"},
        )

    def test_earliest_event_selected_within_each_league(self):
        selected = select_btts_candidates(self.candidates, 3)
        premier = next(item for item in selected if item["league"] == "Premier League")
        self.assertEqual(premier["event_id"], "epl-early")


    def test_rotation_continues_after_last_serviced_league(self):
        selected = select_btts_candidates(self.candidates, 2, "Premier League")
        self.assertEqual(
            [item["league"] for item in selected],
            ["Serie A", "La Liga"],
        )

    def test_unknown_rotation_state_starts_deterministically(self):
        selected = select_btts_candidates(self.candidates, 2, "Unknown League")
        self.assertEqual(
            [item["league"] for item in selected],
            ["La Liga", "Premier League"],
        )

    def test_zero_budget_selects_nothing(self):
        self.assertEqual(select_btts_candidates(self.candidates, 0), [])

    def test_budget_larger_than_queue_returns_all(self):
        selected = select_btts_candidates(self.candidates, 10)
        self.assertEqual(len(selected), 4)


if __name__ == "__main__":
    unittest.main()
