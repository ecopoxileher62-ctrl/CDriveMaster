import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.cleaning.preview import preview_cleanup_candidates
from cdrivemaster.analysis.opportunities import build_opportunity_report
from cdrivemaster.analysis.action_queue import build_action_queue
from cdrivemaster.analysis.one_click_plan import build_one_click_slimming_plan


class SlimmingPriorityTests(unittest.TestCase):
    def fixture(self, tmp):
        root = Path(tmp).resolve()
        browser, temp = root / 'Cache', root / 'Temp'
        browser.mkdir()
        temp.mkdir()
        now = 1_800_000_000
        for i in range(30):
            path = browser / f'{i}.cache'
            path.write_bytes(b'x' * 100)
            os.utime(path, (now - 30*86400, now - 30*86400))
        large = temp / 'large.tmp'
        large.write_bytes(b'x' * 10000)
        os.utime(large, (now - 30*86400, now - 30*86400))
        roots = [(browser, 'BROWSER-CACHE-002', 'Chrome缓存', '中', 7),
                 (temp, 'TEMP-USER-001', '用户临时文件', '低', 7)]
        return roots, large, now

    def test_largest_candidate_is_retained_even_after_report_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots, large, now = self.fixture(tmp)
            with patch('cdrivemaster.cleaning.preview.MAX_REPORTED_CANDIDATES', 3):
                report = preview_cleanup_candidates(roots, now=now)
            self.assertEqual(report['candidate_count'], 31)
            self.assertEqual(report['candidate_bytes'], 13000)
            self.assertEqual(len(report['candidates']), 3)
            self.assertTrue(report['candidate_list_truncated'])
            self.assertEqual(report['candidates'][0]['path'], str(large))

    def test_priority_list_uses_complete_root_groups_and_routes_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots, large, now = self.fixture(tmp)
            with patch('cdrivemaster.cleaning.preview.MAX_REPORTED_CANDIDATES', 3):
                report = preview_cleanup_candidates(roots, now=now)
            opp = build_opportunity_report(report, hibernation_plan={
                'hiberfil_exists': True, 'hiberfil_size_bytes': 2*1024**3})
            queue = build_action_queue(opp)
            plan = build_one_click_slimming_plan({'action_queue': queue})
            self.assertEqual(opp['opportunity_count'], 3)
            self.assertEqual(opp['totals']['candidate_logical_bytes'], 13000)
            by_category = {row['category']: row for row in plan['items']}
            self.assertEqual(by_category['CACHE_REVIEW']['candidate_upper_bound_bytes'], 3000)
            self.assertEqual(by_category['TEMP_REVIEW']['candidate_upper_bound_bytes'], 10000)
            self.assertEqual(by_category['SYSTEM_DECISION']['candidate_upper_bound_bytes'], 2*1024**3)
            self.assertFalse(plan['execution_authorized'])
            self.assertIsNone(plan['candidate_upper_bound_sum_bytes'])
            self.assertTrue(large.exists())

    def test_legacy_temp_candidate_routes_to_temp_not_cache(self):
        report = build_opportunity_report({'candidates': [
            {'path': 'C:/Temp/a.tmp', 'category': '用户临时文件', 'risk': '低',
             'rule_id': 'TEMP-USER-001', 'size_bytes': 100}]})
        plan = build_one_click_slimming_plan({'action_queue': build_action_queue(report)})
        self.assertEqual(plan['items'][0]['category'], 'TEMP_REVIEW')
