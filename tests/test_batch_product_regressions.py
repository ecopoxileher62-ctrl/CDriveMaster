import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.migration.cache_batch import build_cache_cleanup_batch_plan, execute_cache_cleanup_batch
from cdrivemaster.cleaner_center import CacheCleanupCenter


class BatchProductTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.target = self.root / 'backup'
        self.target.mkdir()
        self.a = self.root / 'a'
        self.b = self.root / 'b'
        self.a.mkdir(); self.b.mkdir()

    def builder(self, candidate, target):
        source = Path(candidate['path'])
        return {'schema': 'cdrivemaster.cache-cleanup-plan.v1', 'source': str(source),
                'application': source.name, 'backup_parent': target,
                'backup_directory': str(Path(target) / ('backup-' + source.name)),
                'backup_volume': 2, 'source_volume': 1, 'capacity_ok': True,
                'rejected': [], 'file_count': 1, 'total_bytes': 60,
                'required_backup_free_bytes': 70, 'backup_free_bytes': 1000}

    def plan(self, paths=None, free=1000):
        with patch('shutil.disk_usage', return_value=SimpleNamespace(free=free)):
            return build_cache_cleanup_batch_plan([{'path': str(p)} for p in (paths or [self.a,self.b])],
                                                  str(self.target), plan_builder=self.builder)

    def test_total_capacity_blocks_before_any_execution(self):
        plan = self.plan(free=100)
        self.assertFalse(plan['ready'])
        self.assertEqual(plan['required_backup_free_bytes'], 130)
        self.assertTrue(plan['errors'])

    def test_nested_sources_block(self):
        child = self.a / 'child'; child.mkdir()
        self.assertFalse(self.plan([self.a,child])['ready'])

    def test_real_success_status_continues(self):
        calls = []
        def execute(plan, confirm):
            calls.append(plan['source'])
            return {'status': 'CACHE_EVACUATED_BACKUP_RETAINED'}
        result = execute_cache_cleanup_batch(self.plan(), confirm=True, executor=execute)
        self.assertEqual(calls, [str(self.a),str(self.b)])
        self.assertEqual(result['succeeded_count'], 2)
        self.assertEqual(result['status'], 'SUCCEEDED')

    def test_capacity_rechecked_before_first_execution(self):
        plan = self.plan()
        with patch('shutil.disk_usage', return_value=SimpleNamespace(free=100)):
            with self.assertRaises(RuntimeError):
                execute_cache_cleanup_batch(plan, confirm=True, executor=lambda *a: self.fail('must not execute'))

    def test_worker_records_each_result_not_batch_aggregate(self):
        plan = self.plan()
        events = []; records = []
        center = SimpleNamespace(events=SimpleNamespace(put=events.append),
                                 _record_space_result=lambda p,a: records.append((p,a)) or 'recorded')
        with patch('cdrivemaster.cleaner_center.execute_windows_cache_cleanup',
                   side_effect=lambda p,confirm: {'status':'CACHE_EVACUATED_BACKUP_RETAINED','source':p['source']}):
            CacheCleanupCenter._execute_worker(center,plan)
        self.assertEqual([p['source'] for p,a in records], [str(self.a),str(self.b)])
        self.assertEqual(events[0][0], 'execute')
        self.assertEqual(events[0][1]['succeeded_count'], 2)

    def test_real_batch_across_filesystems_and_restore(self):
        import os
        from cdrivemaster.migration.cache_cleanup import (
            build_cache_cleanup_plan, execute_cache_cleanup, restore_cache_cleanup_backup)
        other = Path('/dev/shm')
        if not other.is_dir() or not os.access(other, os.W_OK):
            self.skipTest('second writable filesystem unavailable')
        with tempfile.TemporaryDirectory(dir=other) as tmp:
            target = Path(tmp).resolve()
            if target.stat().st_dev == self.a.stat().st_dev:
                self.skipTest('distinct volumes unavailable')
            data = [b'a' * 4096, b'b' * 8192]
            for source, content in zip([self.a,self.b],data):
                (source/'cache.bin').write_bytes(content)
            check = lambda _: {'safe_to_switch': True}
            candidates = [{'path': str(source), 'application': source.name,
                           'category': 'browser_rebuildable_cache', 'migration_candidate': True}
                          for source in [self.a,self.b]]
            plan = build_cache_cleanup_batch_plan(candidates,str(target),plan_builder=lambda c,t:
                build_cache_cleanup_plan(c,t,process_check=check,min_free_margin_bytes=0))
            self.assertTrue(plan['ready'])
            with patch('cdrivemaster.migration.cache_cleanup.IS_WINDOWS', True):
                result = execute_cache_cleanup_batch(plan,confirm=True,executor=lambda p,c:
                    execute_cache_cleanup(p,process_check=check,confirm=c))
            self.assertEqual(result['succeeded_count'],2)
            for source, content, row in zip([self.a,self.b],data,result['results']):
                outcome = row['result']
                self.assertFalse((source/'cache.bin').exists())
                self.assertEqual((Path(outcome['backup_directory'])/'cache.bin').read_bytes(),content)
                self.assertEqual(restore_cache_cleanup_backup(outcome['journal'],confirm=True)['status'],'RESTORED')
                self.assertEqual((source/'cache.bin').read_bytes(),content)
