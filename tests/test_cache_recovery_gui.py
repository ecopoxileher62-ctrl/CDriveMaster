import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.gui import CDriveMasterApp

class FakeWidget:
    def __init__(self): self.state=None
    def configure(self,**kwargs): self.state=kwargs.get("state",self.state)
class FakeMessageBox:
    def __init__(self,answer=True): self.answer=answer; self.messages=[]
    def askyesno(self,*args): self.messages.append(args); return self.answer
    def showwarning(self,*args): self.messages.append(args)
    def showinfo(self,*args): self.messages.append(args)

class CacheRecoveryGuiWorkflowTests(unittest.TestCase):
    def app(self):
        app=SimpleNamespace(scanning=False,scan_button=FakeWidget(),
            cache_recovery_preview_button=FakeWidget(),cache_recovery_execute_button=FakeWidget(),
            messagebox=FakeMessageBox(),events_items=[])
        app.events=SimpleNamespace(put=lambda x: app.events_items.append(x))
        app.status=SimpleNamespace(set=lambda x: None)
        return app
    def test_preview_worker_emits_event(self):
        app=self.app(); expected={"ready_for_recovery":False}
        with patch("cdrivemaster.gui.build_cache_interruption_recovery_plan",return_value=expected):
            CDriveMasterApp._cache_recovery_preview_worker(app,"journal.json")
        self.assertEqual(app.events_items,[("cache_recovery_preview_success",expected)])
    def test_cancel_confirmation_does_not_start_worker(self):
        app=self.app(); app.cache_recovery_plan={"ready_for_recovery":True,
            "missing_files":[{"relative_path":"x"}],"recovery_bytes":1}
        app.messagebox=FakeMessageBox(answer=False)
        CDriveMasterApp.start_cache_recovery_execute(app)
        self.assertFalse(app.scanning)
    def test_execute_worker_requires_explicit_confirm(self):
        app=self.app(); plan={"schema":"test"}; expected={"status":"RESTORED_AND_VERIFIED"}
        with patch("cdrivemaster.gui.execute_cache_interruption_recovery",return_value=expected) as fn:
            CDriveMasterApp._cache_recovery_execute_worker(app,plan)
        fn.assert_called_once_with(plan,confirm=True)
        self.assertEqual(app.events_items,[("cache_recovery_execute_success",expected)])
if __name__=="__main__": unittest.main()
