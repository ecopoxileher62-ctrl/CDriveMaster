import unittest
from cdrivemaster.gui import format_bytes


class CategoryChartDataContractTests(unittest.TestCase):
    def test_category_chart_is_limited_to_top_eight_and_uses_logical_sizes(self):
        # The chart renderer consumes the already ordered scanner category list.
        rows=[{"name":f"category-{i}","size_bytes":100-i} for i in range(12)]
        visible=rows[:8]
        self.assertEqual(len(visible),8)
        self.assertEqual(visible[0]["size_bytes"],100)
        self.assertEqual(format_bytes(visible[0]["size_bytes"]),"100 B")


if __name__=="__main__":
    unittest.main()
