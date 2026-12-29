import unittest
from cdrivemaster.gui import build_directory_inventory_view


class DirectoryInventoryViewTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"category":"用户缓存","path":"C:/Users/A/AppData/Local/Cache",
             "bytes":300,"files":20,"directories":3,"risk":"中"},
            {"category":"个人文档","path":"C:/Users/A/Documents",
             "bytes":900,"files":8,"directories":1,"risk":"高"},
            {"category":"系统临时目录","path":"C:/Windows/Temp",
             "bytes":100,"files":40,"directories":5,"risk":"中"},
            {"category":"应用日志","path":"C:/ProgramData/App/Logs",
             "bytes":200,"files":60,"directories":7,"risk":"未知"},
        ]

    def test_default_sort_is_largest_first(self):
        result=build_directory_inventory_view(self.rows)
        self.assertEqual([row["bytes"] for row in result],[900,300,200,100])

    def test_search_matches_path_and_category_case_insensitively(self):
        result=build_directory_inventory_view(self.rows,query="appdata")
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["category"],"用户缓存")

    def test_sort_by_file_count(self):
        result=build_directory_inventory_view(self.rows,sort_by="文件数")
        self.assertEqual(result[0]["files"],60)

    def test_ascending_sort_supported(self):
        result=build_directory_inventory_view(self.rows,descending=False)
        self.assertEqual(result[0]["bytes"],100)

    def test_limit_is_bounded_and_source_rows_unchanged(self):
        before=[dict(row) for row in self.rows]
        result=build_directory_inventory_view(self.rows,limit=0)
        self.assertEqual(len(result),1)
        self.assertEqual(self.rows,before)

    def test_unknown_sort_falls_back_to_size(self):
        result=build_directory_inventory_view(self.rows,sort_by="nonsense")
        self.assertEqual(result[0]["bytes"],900)


if __name__=="__main__":
    unittest.main()
