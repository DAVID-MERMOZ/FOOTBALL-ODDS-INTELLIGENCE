import unittest
from datetime import datetime, timezone, timedelta
from snapshot_scheduler import (
    classify_phase, capture_state_key, capture_state_complete, parse_final_score,
    parse_bookmaker_filter, filter_event_bookmakers
)

UTC = timezone.utc

class ThreeSnapshotScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

    def test_default_bookmaker_filter_is_betclic_fr(self):
        self.assertEqual(parse_bookmaker_filter("betclic_fr"), ["betclic_fr"])

    def test_bookmaker_filter_rejects_empty_configuration(self):
        with self.assertRaises(ValueError):
            parse_bookmaker_filter(" , ")

    def test_event_filter_excludes_other_bookmakers(self):
        event = {"bookmakers": [
            {"key": "betclic_fr", "title": "Betclic"},
            {"key": "pinnacle", "title": "Pinnacle"},
        ]}
        filtered = filter_event_bookmakers(event, ["betclic_fr"])
        self.assertEqual([b["key"] for b in filtered["bookmakers"]], ["betclic_fr"])
        self.assertEqual(len(event["bookmakers"]), 2)

    def test_j_minus_1_window(self):
        self.assertEqual(classify_phase(self.now + timedelta(hours=24), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=18), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=30), self.now), "J_MINUS_1")

    def test_h_minus_5_window(self):
        self.assertEqual(classify_phase(self.now + timedelta(hours=5), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=4, minutes=30), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=5, minutes=30), self.now), "H_MINUS_5")

    def test_h_minus_1_one_hour_window(self):
        # H-1 capture accepts 40–70 minutes before kickoff to tolerate the 15-minute cron cadence.
        self.assertEqual(classify_phase(self.now + timedelta(minutes=70), self.now), "H_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(minutes=60), self.now), "H_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(minutes=40), self.now), "H_MINUS_1")
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=39), self.now))
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=71), self.now))
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=15), self.now))

    def test_outside_windows_is_not_captured(self):
        for minutes in (31 * 60, 17 * 60, 6 * 60, 3 * 60, 71, 39, 16, -1):
            self.assertIsNone(classify_phase(self.now + timedelta(minutes=minutes), self.now))

    def test_later_phase_is_independent_from_missed_earlier_phase(self):
        # Phase keys are independent: missing J-1 cannot suppress H-5 or H_MINUS_1.
        self.assertNotEqual(capture_state_key("event-1", "J_MINUS_1"),
                            capture_state_key("event-1", "H_MINUS_5"))
        self.assertNotEqual(capture_state_key("event-1", "H_MINUS_5"),
                            capture_state_key("event-1", "H_MINUS_1"))

    def test_partial_market_state_is_retried(self):
        self.assertFalse(capture_state_complete('{"markets":["1X2"]}'))
        self.assertFalse(capture_state_complete('{"markets":[]}'))
        self.assertFalse(capture_state_complete('{"markets":["1X2","BTTS"]}'))

    def test_market_names_without_all_outcomes_are_not_complete(self):
        from snapshot_scheduler import capture_state_complete
        partial = {"outcomes_by_bookmaker": {
            "betclic_fr": {"1X2": ["1", "X"], "BTTS": ["YES", "NO"]}
        }}
        self.assertFalse(capture_state_complete(__import__("json").dumps(partial)))
        partial["outcomes_by_bookmaker"]["betclic_fr"]["1X2"] = ["1", "X", "2"]
        self.assertTrue(capture_state_complete(__import__("json").dumps(partial)))

    def test_outcomes_from_different_bookmakers_cannot_be_combined(self):
        from snapshot_scheduler import capture_state_complete
        state = {"outcomes_by_bookmaker": {
            "betclic_fr": {"1X2": ["1", "X", "2"]},
            "pinnacle": {"BTTS": ["YES", "NO"]}
        }}
        self.assertFalse(capture_state_complete(__import__("json").dumps(state)))

    def test_legacy_state_without_market_coverage_is_not_assumed_complete(self):
        # Older scheduler versions marked any non-empty response as complete.
        self.assertFalse(capture_state_complete('{"captured_at":"2026-12-04T12:00:00Z","rows":3}'))

    def test_completed_score_requires_both_valid_nonnegative_scores(self):
        event = {
            "completed": True, "home_team": "Home", "away_team": "Away",
            "scores": [{"name": "Home", "score": "2"}, {"name": "Away", "score": "1"}]
        }
        self.assertEqual(parse_final_score(event), (2, 1))
        self.assertIsNone(parse_final_score({**event, "scores": [{"name": "Home", "score": "2"}]}))
        self.assertIsNone(parse_final_score({**event, "scores": [{"name": "Home", "score": "-1"}, {"name": "Away", "score": "0"}]}))
        self.assertIsNone(parse_final_score({**event, "completed": False}))

    def test_naive_datetimes_are_treated_as_utc(self):
        kickoff = datetime(2026, 12, 4, 17, 0)
        now = datetime(2026, 12, 4, 12, 0)
        self.assertEqual(classify_phase(kickoff, now), "H_MINUS_5")

if __name__ == "__main__":
    unittest.main()
