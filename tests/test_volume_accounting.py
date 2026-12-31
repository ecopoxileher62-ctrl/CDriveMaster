import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.analysis.space_ledger import record_space_event, summarize_space_ledger
from cdrivemaster.analysis.space_measurement import compare_volume_snapshots
from cdrivemaster.analysis.cleanup_history import build_history_view
from cdrivemaster.migration.cache_cleanup import build_cache_cleanup_plan, execute_cache_cleanup
from cdrivemaster.gui import build_cleanup_history_dashboard


def snapshot(path, drive, device, free):
    return {'status': 'SUCCEEDED', 'path': str(path), 'volume_drive': drive,
            'volume_device': device, 'total_bytes': 100_000_000, 'free_bytes': free}


def measurement(drive, delta):
    return compare_volume_snapshots(snapshot(drive+'/', drive, 1, 10000),
                                    snapshot(drive+'/', drive, 1, 10000+delta))


class VolumeAccountingTests(unittest.TestCase):
    def test_c_dashboard_excludes_other_volumes_and_includes_backup_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'ledger.json'
            for i, source, backup in [(1, ('C:', 4000), ('D:', -4200)),
                                      (2, ('D:', 9000), ('C:', -9500))]:
                result = {'status': 'CACHE_EVACUATED_BACKUP_RETAINED', 'journal': str(i),
                          'measured_volume_free_delta': source[1],
                          'space_measurement': measurement(*source),
                          'backup_space_measurement': measurement(*backup)}
                record_space_event(result, ledger_path=path)
                self.assertTrue(record_space_event(result, ledger_path=path)['duplicate'])
            record_space_event({'status': 'SUCCEEDED', 'measured_net_free_delta_bytes': 99999}, ledger_path=path)
            summary = summarize_space_ledger(path)
            self.assertEqual(summary['successful_net_free_delta_by_volume'], {'C:': -5500, 'D:': 4800})
            self.assertEqual(summary['unattributed_successful_measurement_count'], 1)
            self.assertEqual(build_cleanup_history_dashboard(summary)['verified_net_free_delta_bytes'], -5500)
            rows = build_history_view(path)['display_events']
            self.assertEqual(rows[1]['measured_volume'], 'D:')
            self.assertEqual(rows[1]['backup_measured_delta_bytes'], -9500)

    def test_legacy_unscoped_history_is_not_c_reclaim(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'ledger.json'
            record_space_event({'status': 'SUCCEEDED', 'source': 'C:/old',
                                'measured_net_free_delta_bytes': 123}, ledger_path=path)
            self.assertIsNone(build_cleanup_history_dashboard(summarize_space_ledger(path))['verified_net_free_delta_bytes'])

    def test_measurement_drive_disagreement_not_attributed(self):
        before = snapshot('C:/Cache', 'C:', 1, 100)
        after = dict(before, volume_drive='D:', free_bytes=200)
        self.assertIsNone(compare_volume_snapshots(before, after).get('volume_drive'))

    def test_cross_volume_cleanup_records_both_sides_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cache, target = root/'Cache', root/'Backup'
            cache.mkdir(); target.mkdir()
            data = b'cache' * 100
            (cache/'a').write_bytes(data)
            vol = lambda p: 'C:' if p == cache else 'D:'
            check = lambda _: {'safe_to_switch': True}
            plan = build_cache_cleanup_plan({'application': 'Test', 'category': 'browser_rebuildable_cache',
                'path': str(cache), 'migration_candidate': True}, str(target), process_check=check,
                volume_id=vol, min_free_margin_bytes=0)
            def capture(path):
                path = Path(path)
                if path == cache:
                    return snapshot(path, 'C:', 1, 10000 if (cache/'a').exists() else 10500)
                return snapshot(path, 'D:', 2, 20000 if not list(target.iterdir()) else 19400)
            with patch('cdrivemaster.migration.cache_cleanup.IS_WINDOWS', True), \
                 patch('cdrivemaster.migration.cache_cleanup.capture_volume_snapshot', side_effect=capture):
                result = execute_cache_cleanup(plan, process_check=check, confirm=True, volume_id=vol)
            self.assertEqual(result['status'], 'CACHE_EVACUATED_BACKUP_RETAINED')
            self.assertEqual(result['measured_volume_free_delta'], 500)
            self.assertEqual(result['backup_space_measurement']['verified_free_space_delta_bytes'], -600)
            self.assertEqual(result['space_measurement']['volume_drive'], 'C:')
            self.assertEqual((Path(result['backup_directory'])/'a').read_bytes(), data)
            self.assertFalse((cache/'a').exists())
            journal = json.loads(Path(result['journal']).read_text(encoding='utf-8'))
            self.assertEqual(journal['backup_space_measurement'], result['backup_space_measurement'])

    def test_actual_distinct_filesystems_measurement_and_restore_copy(self):
        import os
        import hashlib
        from cdrivemaster.migration.cache_cleanup import restore_cache_cleanup_backup
        other = Path('/dev/shm')
        if not other.is_dir() or not os.access(other, os.W_OK):
            self.skipTest('second writable filesystem unavailable')
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory(dir=other) as b:
            cache, target = Path(a).resolve(), Path(b).resolve()
            if cache.stat().st_dev == target.stat().st_dev:
                self.skipTest('distinct volumes unavailable')
            data = os.urandom(2*1024*1024)
            file = cache/'cache.bin'
            file.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            check = lambda _: {'safe_to_switch': True}
            plan = build_cache_cleanup_plan({'application': 'Test', 'category': 'browser_rebuildable_cache',
                'path': str(cache), 'migration_candidate': True}, str(target), process_check=check,
                min_free_margin_bytes=0)
            with patch('cdrivemaster.migration.cache_cleanup.IS_WINDOWS', True):
                result = execute_cache_cleanup(plan, process_check=check, confirm=True)
            self.assertEqual(result['status'], 'CACHE_EVACUATED_BACKUP_RETAINED')
            self.assertEqual(result['space_measurement']['status'], 'MEASURED')
            self.assertEqual(result['backup_space_measurement']['status'], 'MEASURED')
            self.assertNotEqual(result['space_measurement']['before']['volume_device'],
                                result['backup_space_measurement']['before']['volume_device'])
            self.assertFalse(file.exists())
            self.assertEqual(hashlib.sha256((Path(result['backup_directory'])/'cache.bin').read_bytes()).hexdigest(), digest)
            restored = restore_cache_cleanup_backup(result['journal'], confirm=True)
            self.assertEqual(restored['status'], 'RESTORED')
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), digest)
            print('real filesystem source delta:', result['measured_volume_free_delta'],
                  'backup delta:', result['backup_space_measurement']['verified_free_space_delta_bytes'])

    def test_same_actual_volume_is_rejected_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cache, target = root/'Cache', root/'Backup'
            cache.mkdir(); target.mkdir()
            with self.assertRaises(ValueError):
                build_cache_cleanup_plan({'application': 'Test', 'category': 'browser_rebuildable_cache',
                    'path': str(cache), 'migration_candidate': True}, str(target),
                    process_check=lambda _: {'safe_to_switch': True}, min_free_margin_bytes=0)

    def test_after_read_failure_does_not_misreport_completed_cleanup_as_aborted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cache, target = root/'Cache', root/'Backup'
            cache.mkdir(); target.mkdir()
            (cache/'a').write_bytes(b'cache')
            vol = lambda p: 'C:' if p == cache else 'D:'
            check = lambda _: {'safe_to_switch': True}
            plan = build_cache_cleanup_plan({'application': 'Test', 'category': 'browser_rebuildable_cache',
                'path': str(cache), 'migration_candidate': True}, str(target), process_check=check,
                volume_id=vol, min_free_margin_bytes=0)
            def capture(path):
                path = Path(path)
                if path == cache and not (cache/'a').exists():
                    return {'status': 'FAILED', 'path': str(path)}
                return snapshot(path, 'C:' if path == cache else 'D:', 1 if path == cache else 2, 10000)
            with patch('cdrivemaster.migration.cache_cleanup.IS_WINDOWS', True), \
                 patch('cdrivemaster.migration.cache_cleanup.capture_volume_snapshot', side_effect=capture):
                result = execute_cache_cleanup(plan, process_check=check, confirm=True, volume_id=vol)
            self.assertEqual(result['status'], 'CACHE_EVACUATED_BACKUP_RETAINED')
            self.assertIsNone(result['measured_volume_free_delta'])
            self.assertEqual(result['space_measurement']['status'], 'UNVERIFIED')
            self.assertEqual((Path(result['backup_directory'])/'a').read_bytes(), b'cache')
