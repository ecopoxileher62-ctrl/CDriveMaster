"""Regression tests for the vssadmin output parsing.

The English output of ``vssadmin list shadowstorage`` starts the per volume
block with ``For volume: (C:)`` while the Chinese output uses ``卷: (C:)``.
Only the second wording used to be recognised, so an English Windows
installation reported no volumes at all and the shadow copy quota could not
be inspected or changed.
"""

from __future__ import annotations

import unittest

from cdrivemaster.analysis.vss_storage import parse_shadowstorage_output


ENGLISH_OUTPUT = (
    "vssadmin 1.1 - Volume Shadow Copy Service administrative command-line tool\r\n"
    "(C) Copyright 2001-2013 Microsoft Corp.\r\n"
    "\r\n"
    "Shadow Copy Storage association\r\n"
    "   For volume: (C:)\\\\?\\Volume{53ebea8c-a069-4a67-b3e0-ad94e7e433ee}\\\r\n"
    "   Shadow Copy Storage volume: (C:)\\\\?\\Volume{53ebea8c-a069-4a67-b3e0-ad94e7e433ee}\\\r\n"
    "   Used Shadow Copy Storage space: 2.02 MB (0%)\r\n"
    "   Allocated Shadow Copy Storage space: 320 MB (0%)\r\n"
    "   Maximum Shadow Copy Storage space: 3.99 GB (5%)\r\n"
)

CHINESE_OUTPUT = (
    "vssadmin 1.1 - 卷影复制服务管理命令行工具\r\n"
    "(C) 版权所有 2001-2013 Microsoft Corp.\r\n"
    "\r\n"
    "卷影副本存储关联\r\n"
    "   卷: (C:)\\\\?\\Volume{53ebea8c-a069-4a67-b3e0-ad94e7e433ee}\\\r\n"
    "   已用卷影副本存储空间: 2.02 MB (0%)\r\n"
    "   分配 的卷影副本存储空间: 320 MB (0%)\r\n"
    "   最大卷影副本存储空间: 3.99 GB (5%)\r\n"
)


class ShadowStorageParsingTests(unittest.TestCase):
    def test_english_volume_header_is_recognised(self):
        records = parse_shadowstorage_output(ENGLISH_OUTPUT)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["drive"], "C:")
        self.assertEqual(records[0]["maximum_bytes"], 4284229877)
        self.assertEqual(records[0]["used_bytes"], 2118123)
        self.assertEqual(records[0]["allocated_bytes"], 335544320)

    def test_chinese_output_is_still_recognised(self):
        records = parse_shadowstorage_output(CHINESE_OUTPUT)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["drive"], "C:")
        self.assertEqual(records[0]["maximum_bytes"], 4284229877)

    def test_empty_output_yields_no_records(self):
        self.assertEqual(parse_shadowstorage_output(""), [])
        self.assertEqual(
            parse_shadowstorage_output("No items found that satisfy the query."), []
        )


if __name__ == "__main__":
    unittest.main()
