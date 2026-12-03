import unittest
from main import collection_status

class CollectionStatusTests(unittest.TestCase):
    def test_all_leagues_and_scores_complete_is_success(self):
        self.assertEqual(collection_status(True, True), "SUCCESS")

    def test_partial_league_collection_is_partial(self):
        self.assertEqual(collection_status(False, True), "PARTIAL")

    def test_incomplete_score_sync_is_partial(self):
        self.assertEqual(collection_status(True, False), "PARTIAL")

if __name__ == "__main__":
    unittest.main()
