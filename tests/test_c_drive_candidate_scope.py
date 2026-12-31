import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.cleaning.preview import preview_cleanup_candidates
from cdrivemaster.analysis.application_cache import build_application_cache_report
from cdrivemaster.analysis.opportunities import build_opportunity_report


class CandidateScopeTests(unittest.TestCase):
    now = 1_800_000_000

    def old_file(self, root, name='old.tmp', size=100):
        root.mkdir(parents=True, exist_ok=True)
        file = root / name
        file.write_bytes(b'x' * size)
        os.utime(file, (self.now - 30*86400, self.now - 30*86400))
        return file

    def rule(self, root, category='用户临时文件'):
        return (root, 'TEMP-USER-001', category, '低', 7)

    def test_other_volume_excluded_from_candidate_totals(self):
        shared = Path('/dev/shm')
        if not shared.is_dir() or not os.access(shared, os.W_OK):
            self.skipTest('second writable filesystem unavailable')
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory(dir=shared) as b:
            local, other = Path(a).resolve(), Path(b).resolve()
            if local.stat().st_dev == other.stat().st_dev:
                self.skipTest('distinct volumes unavailable')
            self.old_file(local, size=100)
            external = self.old_file(other, size=900)
            report = preview_cleanup_candidates([self.rule(local), self.rule(other)],
                                                now=self.now, target_volume=local)
            self.assertEqual(report['candidate_bytes'], 100)
            self.assertEqual(report['excluded_other_volume_paths'], 1)
            self.assertEqual(build_opportunity_report(report)['totals']['candidate_logical_bytes'], 100)
            self.assertTrue(external.exists())

    def test_unavailable_target_does_not_fall_back_to_all_volumes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            self.old_file(root)
            report = preview_cleanup_candidates([self.rule(root)], now=self.now,
                                                target_volume=root / 'missing')
            self.assertEqual(report['candidate_count'], 0)
            self.assertEqual(report['volume_scope_status'], 'UNAVAILABLE')
            self.assertTrue(report['issues'])

    def test_link_in_root_ancestor_is_not_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            outside = root / 'outside'
            file = self.old_file(outside / 'Temp')
            link = root / 'link'
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest('directory links unavailable')
            report = preview_cleanup_candidates([self.rule(link / 'Temp')], now=self.now)
            self.assertEqual(report['candidate_count'], 0)
            self.assertEqual(report['skipped_reparse_points'], 1)
            self.assertTrue(file.exists())

    def test_truncated_file_list_does_not_hide_app_cache_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            edge, chrome = root / 'Edge', root / 'Chrome'
            self.old_file(edge, 'a', 100)
            self.old_file(edge, 'b', 200)
            self.old_file(chrome, 'c', 50)
            with patch('cdrivemaster.cleaning.preview.MAX_REPORTED_CANDIDATES', 1):
                report = preview_cleanup_candidates([self.rule(edge, 'EdgeHTTP缓存'),
                                                     self.rule(chrome, 'Chrome代码缓存')], now=self.now)
            result = build_application_cache_report(report, process_probe=lambda: {
                'supported': True, 'running': [], 'error': None})
            by_app = {x['application']: x for x in result['applications']}
            self.assertEqual(result['total_candidate_logical_bytes'], 350)
            self.assertEqual(by_app['Edge']['candidate_files'], 2)
            self.assertEqual(by_app['Chrome']['candidate_logical_bytes'], 50)
            self.assertEqual(result['inventory_precision'], 'CATEGORY_TOTALS_PARTIAL_PATHS')
            self.assertTrue(by_app['Chrome']['categories'][0]['path_list_truncated'])
            self.assertEqual(by_app['Chrome']['categories'][0]['candidate_paths'], [])
            self.assertFalse(result['execution_performed'])
