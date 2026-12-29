import unittest
from cdrivemaster.migration.cache_cleanup import _space_delta

class SpaceDeltaTests(unittest.TestCase):
    def test_positive_net_free_space_change(self):
        result = _space_delta(1000, 1600)
        self.assertEqual(result["net_free_delta_bytes"], 600)
        self.assertEqual(result["net_free_increase_bytes"], 600)
        self.assertEqual(result["net_free_decrease_bytes"], 0)

    def test_negative_change_is_preserved_not_clamped_to_zero(self):
        result = _space_delta(1600, 1000)
        self.assertEqual(result["net_free_delta_bytes"], -600)
        self.assertEqual(result["net_free_increase_bytes"], 0)
        self.assertEqual(result["net_free_decrease_bytes"], 600)

    def test_no_change(self):
        result = _space_delta(1000, 1000)
        self.assertEqual(result["net_free_delta_bytes"], 0)

if __name__ == "__main__":
    unittest.main()
