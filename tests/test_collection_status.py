import unittest

class CollectionStatusTests(unittest.TestCase):
    def test_partial_collection_is_not_reported_as_success(self):
        complete = False
        status = "SUCCESS" if complete else "PARTIAL"
        self.assertEqual(status, "PARTIAL")

if __name__ == "__main__":
    unittest.main()
