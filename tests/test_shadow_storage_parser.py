import unittest
from cdrivemaster.analysis.system_storage import parse_shadow_storage_output

SAMPLE = """
For volume: (C:)\\\\?\\Volume{abc}\\
Shadow Copy Storage volume: (C:)\\\\?\\Volume{abc}\\
Used Shadow Copy Storage space: 2.50 GB
Allocated Shadow Copy Storage space: 3.00 GB
Maximum Shadow Copy Storage space: 10.0 GB
"""

class ShadowStorageParserTests(unittest.TestCase):
    def test_parses_shadow_storage_sizes_to_bytes(self):
        result=parse_shadow_storage_output(SAMPLE)
        self.assertEqual(result["status"],"PARSED")
        row=result["entries"][0]
        self.assertEqual(row["used_bytes"],int(2.5*1024**3))
        self.assertEqual(row["allocated_bytes"],3*1024**3)
        self.assertEqual(row["maximum_bytes"],10*1024**3)
        self.assertTrue(result["read_only"])

    def test_unknown_localized_output_is_not_guessed(self):
        result=parse_shadow_storage_output("卷影副本存储空间：未知")
        self.assertEqual(result["status"],"UNPARSED")
        self.assertEqual(result["entries"],[])

    def test_partial_output_preserves_unknown_fields(self):
        result=parse_shadow_storage_output(
            "For volume: (C:)\\nUsed Shadow Copy Storage space: 2 GB"
        )
        self.assertEqual(result["status"],"PARTIAL")
        self.assertIn("maximum_bytes",result["entries"][0]["unknown_fields"])

    def test_empty_output_is_unparsed(self):
        self.assertEqual(parse_shadow_storage_output("")["status"],"UNPARSED")

if __name__=="__main__": unittest.main()
