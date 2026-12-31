import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from cdrivemaster.analysis import hibernation as h


class HibernationTransactions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.plan = h.build_hibernation_plan(self.root)
        self.mode = h.build_hibernation_mode_plan('reduced', self.root)
        self.runner = Mock(return_value=SimpleNamespace(returncode=0, stdout='ok', stderr=''))
        for name, value in [('_is_windows', True), ('_execution_root', self.root)]:
            p = patch.object(h, name, return_value=value)
            p.start(); self.addCleanup(p.stop)
        self.before = {'status':'SUCCEEDED','path':self.root,'volume_device':1,
                       'volume_drive':'C:','total_bytes':10000,'free_bytes':1000}
        self.after = dict(self.before, free_bytes=3000)
        self.journal = {'persisted':True,'record_id':'test','journal_path':'test.json'}

    def call(self, mode=False):
        kwargs = dict(root=self.root, runner=self.runner, admin_check=lambda:True)
        if mode:
            return h.execute_hibernation_mode_change(self.mode, confirmation=h.HIBERNATION_MODE_CONFIRM_TOKEN, **kwargs)
        return h.execute_hibernation_change(self.plan, confirmation=h.CONFIRM_TOKEN, **kwargs)

    def test_missing_prepared_journal_blocks_both_commands(self):
        for mode in (False, True):
            with self.subTest(mode=mode), patch.object(h,'capture_volume_snapshot',return_value=self.before), \
                 patch.object(h,'persist_system_change_record',return_value={'persisted':False}):
                with self.assertRaises(OSError): self.call(mode)
        self.runner.assert_not_called()

    def test_post_read_failure_preserves_command_outcome(self):
        for mode in (False, True):
            with self.subTest(mode=mode), patch.object(h,'capture_volume_snapshot',side_effect=[self.before,{'status':'FAILED'}]), \
                 patch.object(h,'persist_system_change_record',return_value=self.journal):
                result = self.call(mode)
                self.assertEqual(result['status'],'SUCCEEDED')
                self.assertIsNone(result['actual_free_space_delta_bytes'])
                self.assertEqual(result['space_measurement']['status'],'UNVERIFIED')

    def test_final_journal_failure_preserves_outcome_and_measurement(self):
        with patch.object(h,'capture_volume_snapshot',side_effect=[self.before,self.after]), \
             patch.object(h,'persist_system_change_record',side_effect=[self.journal,OSError('disk full')]):
            result = self.call(True)
        self.assertEqual(result['status'],'SUCCEEDED')
        self.assertFalse(result['journal_persisted'])
        self.assertEqual(result['measured_net_free_delta_bytes'],2000)
        self.assertEqual(result['space_measurement']['volume_drive'],'C:')

    def test_changed_device_not_counted(self):
        with patch.object(h,'capture_volume_snapshot',side_effect=[self.before,dict(self.after,volume_device=2)]), \
             patch.object(h,'persist_system_change_record',return_value=self.journal):
            result = self.call()
        self.assertIsNone(result['actual_free_space_delta_bytes'])

    def test_failed_command_notice_not_success(self):
        self.runner.return_value.returncode=1
        with patch.object(h,'capture_volume_snapshot',side_effect=[self.before,self.after]), \
             patch.object(h,'persist_system_change_record',return_value=self.journal):
            result=self.call()
        self.assertEqual(result['status'],'FAILED')
        self.assertIn('未确认成功',result['notice'])

    def test_wrong_plan_root_rejected(self):
        # Exercise the real validator without changing global os.name (pathlib uses it).
        self.assertRaises(ValueError, REAL_EXECUTION_ROOT, self.root, {'hiberfil':str(Path(self.root)/'other'/'hiberfil.sys')})


REAL_EXECUTION_ROOT = h._execution_root
