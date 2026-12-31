import unittest
from cdrivemaster.gui import CDriveMasterApp


class RecoveryCapacityFormattingTests(unittest.TestCase):
    def format(self, restore, vss=None):
        app = CDriveMasterApp.__new__(CDriveMasterApp)
        return app._format_recovery_capacity({
            "restore": restore,
            "vss": vss or {"volumes": []},
        })

    def test_disabled_system_protection_is_not_reported_as_empty_restore_points(self):
        result = self.format({
            "supported": True, "protection_enabled": False, "count": 0, "restore_points": [],
        })
        self.assertIn("系统保护未启用", result)
        self.assertNotIn("当前没有可读取的还原点", result)

    def test_unknown_system_protection_state_is_explicit(self):
        result = self.format({
            "supported": True, "protection_enabled": None, "count": 0, "restore_points": [],
        })
        self.assertIn("系统保护状态无法确认", result)
        self.assertIn("不要据此清理", result)

    def test_unknown_partition_inventory_is_not_presented_as_verified_protection(self):
        result = self.format(
            {"supported": True, "protection_enabled": True, "count": 0, "restore_points": []},
            {"volumes": [{
                "drive": "C:", "protected": True, "protection_status": "UNKNOWN",
                "reclaimable": False, "used_bytes": 1024, "maximum_bytes": 2048,
            }]},
        )
        self.assertIn("分区保护状态未知", result)
        self.assertIn("暂不列为可回收", result)
        self.assertNotIn("恢复分区（已识别并保护", result)

    def test_unknown_recovery_partition_inventory_is_explicit_even_without_vss_volumes(self):
        result = self.format(
            {"supported": True, "protection_enabled": True, "count": 0, "restore_points": []},
            {"volumes": [], "recovery_protection": {"inventory_status": "UNKNOWN"}},
        )
        self.assertIn("未能核实分区表", result)
        self.assertIn("暂不列为可回收", result)

    def test_verified_recovery_partition_is_labelled_as_protected(self):
        result = self.format(
            {"supported": True, "protection_enabled": True, "count": 0, "restore_points": []},
            {"volumes": [{
                "drive": "D:", "protected": True, "recovery_partition": True,
                "protection_status": "VERIFIED", "reclaimable": False,
            }]},
        )
        self.assertIn("恢复分区（已识别并保护", result)


if __name__ == "__main__":
    unittest.main()
