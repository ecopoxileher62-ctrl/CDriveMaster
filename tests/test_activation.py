import tempfile, unittest
from pathlib import Path
from cdrivemaster.migration.staging import build_migration_plan, execute_staging_copy
from cdrivemaster.migration.activation import build_activation_plan, activate_with_provider
class ActivationTests(unittest.TestCase):
 def test_requires_verified_copy(self):
  with self.assertRaises(ValueError): build_activation_plan({'status':'COPY_FAILED'})
 def test_plan_revalidates_copy(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t); src=root/'src'; dst=root/'dst'; src.mkdir(); dst.mkdir(); (src/'a.txt').write_text('ok')
   plan=build_migration_plan(str(src),str(dst),min_free_margin_bytes=0); copied=execute_staging_copy(plan,confirm=True)
   activation=build_activation_plan(copied); self.assertFalse(activation['activation_enabled']); self.assertTrue(src.exists()); self.assertTrue(Path(activation['target']).exists())
 def test_confirmation_required(self):
  with self.assertRaises(PermissionError): activate_with_provider({},lambda a,b:None,confirm=False)
 def test_missing_restart_manager_check_fails_closed(self):
  with self.assertRaises(RuntimeError):
   activate_with_provider({"schema":"cdrivemaster.activation-plan.v1"},lambda a,b:None,confirm=True)
 def test_missing_application_health_check_fails_closed(self):
  with self.assertRaises(RuntimeError):
   activate_with_provider({"schema":"cdrivemaster.activation-plan.v1"},lambda a,b:None,
                          process_check=lambda _:{"safe_to_switch":True},confirm=True)
if __name__=='__main__': unittest.main()
