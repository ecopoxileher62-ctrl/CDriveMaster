import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.analysis.environment_check import run_environment_self_check


class EnvironmentSelfCheckTests(unittest.TestCase):
    def test_self_check_is_read_only_and_has_required_sections(self):
        report=run_environment_self_check("/")
        self.assertEqual(report["schema"],"cdrivemaster.environment-self-check.v1")
        self.assertTrue(report["read_only"])
        self.assertFalse(report["execution_performed"])
        names={item["name"] for item in report["checks"]}
        self.assertTrue({"操作系统","Python 版本","桌面界面依赖","目标卷访问","核心程序文件"} <= names)
        core=next(item for item in report["checks"] if item["name"]=="核心程序文件")
        self.assertEqual(core["status"],"PASS")

    def test_unavailable_required_disk_blocks_readiness(self):
        with patch("cdrivemaster.analysis.environment_check.shutil.disk_usage",
                   side_effect=OSError("denied")):
            report=run_environment_self_check("Z:/")
        disk=next(item for item in report["checks"] if item["name"]=="目标卷访问")
        self.assertEqual(disk["status"],"FAIL")
        self.assertEqual(report["status"],"BLOCKED")
        self.assertGreater(report["required_failure_count"],0)

    def test_missing_optional_command_is_warning_not_blocker(self):
        with patch("cdrivemaster.analysis.environment_check.platform.system",return_value="Windows"), \
             patch("cdrivemaster.analysis.environment_check.shutil.which",return_value=None):
            report=run_environment_self_check("/")
        command=next(item for item in report["checks"] if item["name"]=="Windows 管理命令")
        self.assertEqual(command["status"],"WARNING")
        self.assertEqual(report["required_failure_count"],0)

    def test_cli_self_check_writes_json(self):
        from cdrivemaster.__main__ import main
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"self-check.json"
            with patch.object(sys,"argv",["cdrivemaster","--self-check","--root",tmp,"--output",str(output)]):
                main()
            payload=json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"],"cdrivemaster.environment-self-check.v1")


if __name__=="__main__":
    unittest.main()
