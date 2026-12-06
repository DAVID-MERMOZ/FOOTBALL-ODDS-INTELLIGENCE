import unittest

from betclic_direct_collector import _final_status


def report(**overrides):
    value = {
        "captures_complete": 0,
        "captures_partial": 0,
        "errors": [],
        "match_not_found": 0,
        "fixtures_due": 0,
        "already_complete": 0,
        "retry_skipped": 0,
    }
    value.update(overrides)
    return value


class BetclicDirectCollectorStatusTests(unittest.TestCase):
    def test_new_complete_capture_is_completed(self):
        self.assertEqual(_final_status(report(captures_complete=1, fixtures_due=1)),
                         "COMPLETED")

    def test_all_due_captures_already_complete_is_not_reported_as_failure(self):
        self.assertEqual(_final_status(report(fixtures_due=2, already_complete=2)),
                         "ALREADY_COMPLETE")

    def test_no_fixtures_due(self):
        self.assertEqual(_final_status(report()), "NO_ELIGIBLE_FIXTURES")

    def test_all_remaining_fixtures_in_cooldown(self):
        self.assertEqual(_final_status(report(fixtures_due=3, already_complete=1,
                                              retry_skipped=2)),
                         "RETRY_DEFERRED")

    def test_partial_capture_or_match_lookup_failure_is_partial(self):
        self.assertEqual(_final_status(report(fixtures_due=1, captures_partial=1)),
                         "PARTIAL")
        self.assertEqual(_final_status(report(fixtures_due=1, match_not_found=1)),
                         "PARTIAL")


if __name__ == "__main__":
    unittest.main()
