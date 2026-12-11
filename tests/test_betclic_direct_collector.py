import unittest
import sqlite3
import json
from datetime import datetime, timezone, timedelta

from betclic_direct_collector import _final_status, filter_due_fixtures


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

    def test_completed_and_cooling_fixtures_do_not_consume_batch_slots(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.execute('CREATE TABLE sync_state(state_key TEXT PRIMARY KEY,state_value TEXT,updated_at TEXT)')
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        due = []
        for i in range(12):
            fixture = {'fixture_id': i + 1, 'provider_event_id': f'event-{i}', 'betclic_match_id': None}
            due.append((now + timedelta(minutes=i), fixture, 'H_MINUS_1'))
        conn.execute('INSERT INTO sync_state VALUES(?,?,?)', ('snapshot:event-0:H_MINUS_1',
            json.dumps({'outcomes_by_bookmaker': {'betclic_fr|betclic_public_api':
                {'1X2': ['1', 'X', '2'], 'BTTS': ['YES', 'NO']}}}), now.isoformat()))
        conn.execute('INSERT INTO sync_state VALUES(?,?,?)', ('betclic_direct_attempt:2:H_MINUS_1',
            json.dumps({'last_attempt_at': now.isoformat(), 'status': 'MATCH_NOT_FOUND'}), now.isoformat()))
        eligible, complete, deferred = filter_due_fixtures(conn, due, now)
        self.assertEqual(complete, 1)
        self.assertEqual(deferred, 1)
        self.assertEqual(len(eligible), 10)
        self.assertEqual([item[1]['fixture_id'] for item in eligible], list(range(3, 13)))
        conn.close()

    def test_partial_capture_or_match_lookup_failure_is_partial(self):
        self.assertEqual(_final_status(report(fixtures_due=1, captures_partial=1)),
                         "PARTIAL")
        self.assertEqual(_final_status(report(fixtures_due=1, match_not_found=1)),
                         "PARTIAL")


if __name__ == "__main__":
    unittest.main()
