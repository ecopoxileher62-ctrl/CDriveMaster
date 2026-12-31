import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.maintenance import delivery_optimization as delivery
from cdrivemaster.maintenance import windows_component_store as dism
from cdrivemaster.system_change_journal import read_system_change_record, verify_system_change_record


class SystemCleanupTransactionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal_dir = Path(tmp.name) / 'journal'
        p = patch('cdrivemaster.system_change_journal._journal_directory', return_value=str(self.journal_dir))
        p.start(); self.addCleanup(p.stop)

    def run_cleanup(self, module, runner=None, **kwargs):
        extra = {'executable': 'powershell.exe'} if module is delivery else {}
        fn = delivery.clear_delivery_optimization_cache if module is delivery else dism.run_component_store_cleanup
        return fn(confirmation=module.CONFIRM_TOKEN, is_windows=True, admin_check=lambda: True,
                  runner=runner or self.success, **extra, **kwargs)

    @staticmethod
    def success(*args, **kwargs):
        return SimpleNamespace(returncode=0, stdout='DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED', stderr='')

    def test_after_read_failure_preserves_command_success(self):
        for module in (delivery, dism):
            with self.subTest(module=module.__name__):
                reads = iter([SimpleNamespace(free=100), OSError('read failed')])
                def reader(_):
                    value = next(reads)
                    if isinstance(value, Exception):
                        raise value
                    return value
                result = self.run_cleanup(module, free_space_reader=reader)
                self.assertEqual(result['status'], 'SUCCEEDED')
                self.assertIsNone(result['measured_net_free_delta_bytes'])
                self.assertEqual(result['space_measurement']['status'], 'UNVERIFIED')
                self.assertTrue(verify_system_change_record(read_system_change_record(result['journal_path']))['verified'])

    def test_delivery_timeout_retains_journal(self):
        def runner(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1)
        result = self.run_cleanup(delivery, runner, free_space_reader=lambda _: SimpleNamespace(free=100))
        self.assertEqual(result['status'], 'TIMEOUT_OR_STILL_RUNNING')
        self.assertIsNone(result['measured_net_free_delta_bytes'])
        record = read_system_change_record(result['journal_path'])
        self.assertEqual(record['phase'], 'INTERRUPTED')
        self.assertTrue(verify_system_change_record(record)['verified'])

    def test_prepared_journal_failure_blocks_both_commands(self):
        for module in (delivery, dism):
            with self.subTest(module=module.__name__), patch('cdrivemaster.maintenance.system_cleanup.persist_system_change_record', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    self.run_cleanup(module, lambda *a, **k: self.fail('command must not run'),
                                     free_space_reader=lambda _: SimpleNamespace(free=100))

    def test_final_journal_failure_does_not_claim_launch_failed(self):
        from cdrivemaster.system_change_journal import persist_system_change_record
        def persist(**kwargs):
            if kwargs['phase'] != 'PREPARED':
                raise OSError('disk full')
            return persist_system_change_record(**kwargs)
        for module in (delivery, dism):
            with self.subTest(module=module.__name__), patch('cdrivemaster.maintenance.system_cleanup.persist_system_change_record', side_effect=persist):
                result = self.run_cleanup(module, free_space_reader=lambda _: SimpleNamespace(free=100))
                self.assertEqual(result['status'], 'SUCCEEDED')
                self.assertFalse(result['journal_persisted'])
                self.assertIn('disk full', result['journal_error'])
                self.assertEqual(read_system_change_record(result['journal_path'])['phase'], 'PREPARED')

    def test_default_measurement_tracks_observed_drive_not_hardcoded_c(self):
        def snapshot(free):
            return {'status': 'SUCCEEDED', 'path': 'D:/', 'volume_device': 7,
                    'volume_drive': 'D:', 'total_bytes': 1000, 'free_bytes': free}
        for module in (delivery, dism):
            with self.subTest(module=module.__name__), patch.dict(os.environ, {'SystemRoot': 'D:\\Windows'}), patch(
                    'cdrivemaster.maintenance.system_cleanup.capture_volume_snapshot', side_effect=[snapshot(100), snapshot(160)]) as reader:
                result = self.run_cleanup(module)
                self.assertEqual([call.args[0] for call in reader.call_args_list], ['D:\\', 'D:\\'])
                self.assertEqual(result['measured_net_free_delta_bytes'], 60)
                self.assertEqual(result['space_measurement']['volume_drive'], 'D:')

    def test_changed_volume_identity_is_not_counted(self):
        before = {'status': 'SUCCEEDED', 'path': 'C:/', 'volume_device': 1,
                  'volume_drive': 'C:', 'total_bytes': 1000, 'free_bytes': 100}
        after = dict(before, volume_device=2, free_bytes=200)
        with patch('cdrivemaster.maintenance.system_cleanup.capture_volume_snapshot', side_effect=[before, after]):
            result = self.run_cleanup(dism, system_root='C:/')
        self.assertEqual(result['status'], 'SUCCEEDED')
        self.assertIsNone(result['measured_net_free_delta_bytes'])

    def test_delivery_marker_must_be_a_complete_line(self):
        result = self.run_cleanup(delivery, lambda *a, **k: SimpleNamespace(returncode=0,
            stdout='NOT_DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED', stderr=''),
            free_space_reader=lambda _: SimpleNamespace(free=100))
        self.assertEqual(result['status'], 'FAILED')
