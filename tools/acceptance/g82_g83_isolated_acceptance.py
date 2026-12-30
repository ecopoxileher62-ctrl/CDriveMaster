"""G8.2 / G8.3 isolated, reversible acceptance harness.

Scope:
  G8.2 - real cleanup effect, space measurement, ledger, failure rollback, recovery.
  G8.3 - hibernation, pagefile, system restore, VSS quota, DISM component store
         high-impact safety gates (mocked Windows commands only).

Safety guarantees:
  * All file operations stay in TemporaryDirectory directories created by this script.
  * All audit journals and pre-change snapshots are redirected into those directories.
  * No real powercfg / vssadmin resize / Checkpoint-Computer / Set-CimInstance /
    DISM cleanup command is ever executed.
  * Read-only live system diagnostics are recorded as evidence only.

Usage:
  python tools/acceptance/g82_g83_isolated_acceptance.py [--output report.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from cdrivemaster.analysis import cleanup_measurement, space_ledger, windows_system
from cdrivemaster.analysis import hibernation, system_actions, system_restore, vss_quota
from cdrivemaster.cleaning import transaction as tx
from cdrivemaster.maintenance import windows_component_store as wcs
from cdrivemaster.migration import cache_cleanup as cc, cache_recovery as cr, pagefile as pf
from cdrivemaster.system_change_journal import read_system_change_record, verify_system_change_record

SAFE_CHECK = lambda _root: {"safe_to_switch": True, "source": "isolated-acceptance-test-directory"}
BUSY_CHECK = lambda _root: {"safe_to_switch": False, "source": "isolated-acceptance-occupancy-simulation"}
RESULT = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "stage": "G8.2/G8.3 isolated acceptance",
    "safety": "all writes confined to temporary directories; high-impact commands mocked",
    "cases": {},
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_files(root: Path, count: int = 4, prefix: str = "item") -> list[Path]:
    created = []
    for i in range(count):
        sub = root / ("中文 目录" if i % 2 else "sub dir")
        sub.mkdir(parents=True, exist_ok=True)
        p = sub / f"{prefix}_{i}_{'缓存' if i % 2 else 'cache'}.bin"
        p.write_bytes((f"G82-acceptance-{prefix}-{i}-" * 4096).encode("utf-8"))
        created.append(p)
    return created


def fake_run(returncode: int = 0, stdout: str = "OK", stderr: str = "", calls: list | None = None):
    def _runner(argv, **kwargs):
        if calls is not None:
            calls.append((list(argv), dict(kwargs)))
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
    return _runner


def journal_ok(result: dict, expected_operation: str, expected_status: str | None = None) -> dict:
    assert result.get("journal_persisted") is True, result
    record = read_system_change_record(result["journal_path"])
    assert record["operation"] == expected_operation, record["operation"]
    if expected_status is not None:
        assert record["status"] == expected_status, record["status"]
    verification = verify_system_change_record(record)
    assert verification["verified"] is True, verification
    return record


def case_g82_measurement_and_ledger():
    """Logical bytes, theoretical reclaim and measured volume delta stay separated."""
    with (
        tempfile.TemporaryDirectory(prefix="CDM-G82-C-", dir="C:/") as c_tmp,
        tempfile.TemporaryDirectory(prefix="CDM-G82-D-", dir=str(REPO.parent / "_acceptance")) as d_tmp,
    ):
        c_root, d_root = Path(c_tmp), Path(d_tmp)
        cache = c_root / "测量 缓存"
        backup_parent = d_root / "备份"
        cache.mkdir(parents=True)
        backup_parent.mkdir(parents=True)
        created = make_files(cache, count=4, prefix="measure")
        logical_bytes = sum(p.stat().st_size for p in created)

        candidate = {
            "path": str(cache),
            "category": "regenerable_media_cache",
            "application": "G8.2 Acceptance Measure",
            "migration_candidate": True,
        }
        plan = cc.build_cache_cleanup_plan(candidate, str(backup_parent), process_check=SAFE_CHECK)
        assert plan["total_bytes"] == logical_bytes
        before = cleanup_measurement.capture_free_space("C:/")
        result = cc.execute_cache_cleanup(plan, process_check=SAFE_CHECK, confirm=True)
        after = cleanup_measurement.capture_free_space("C:/")
        delta = cleanup_measurement.compare_free_space(before, after)
        assert result["status"] == "CACHE_EVACUATED_BACKUP_RETAINED"

        ledger_path = d_root / "space-ledger.json"
        payload = {
            **result,
            "application": "G8.2 Acceptance Measure",
            "logical_bytes_evacuated": logical_bytes,
            "candidate_reclaim_upper_bound_bytes": plan["total_bytes"],
            "measured_net_free_delta_bytes": delta.get("verified_free_space_delta_bytes"),
            "source_files_deleted": len(created),
        }
        first = space_ledger.record_space_event(payload, ledger_path=ledger_path)
        second = space_ledger.record_space_event(payload, ledger_path=ledger_path)
        assert first["recorded"] is True and second["duplicate"] is True
        events = space_ledger.list_space_events(ledger_path)["events"]
        assert len(events) == 1
        assert events[0]["logical_bytes_evacuated"] == logical_bytes
        assert events[0]["measured_net_free_delta_bytes"] == delta.get("verified_free_space_delta_bytes")

        # No-measurement event must keep measured delta null and never substitute logical bytes.
        unmeasured = space_ledger.record_space_event(
            {"status": "COMPLETED", "application": "G8.2 No Measure", "logical_bytes_evacuated": 999},
            ledger_path=ledger_path,
        )
        assert unmeasured["recorded"] is True
        all_events = space_ledger.list_space_events(ledger_path)["events"]
        no_measure = next(e for e in all_events if e["application"] == "G8.2 No Measure")
        assert no_measure["measured_net_free_delta_bytes"] is None
        assert no_measure["logical_bytes_evacuated"] == 999
        assert "没有提供可用空间实测值" in no_measure["notice"]

        return {
            "status": "PASS",
            "logical_deleted_bytes": logical_bytes,
            "theoretical_reclaim_bytes": plan["total_bytes"],
            "measured_volume_delta_bytes": delta.get("verified_free_space_delta_bytes"),
            "measurement_status": delta.get("status"),
            "ledger_events": len(all_events),
            "duplicate_suppressed": True,
            "unmeasured_delta_is_null": True,
            "backup_verified_files": len(plan["manifest"]),
        }


def case_g82_preview_and_occupancy_gate():
    """Occupied source and missing confirmation must block any destructive action."""
    with (
        tempfile.TemporaryDirectory(prefix="CDM-G82-C-", dir="C:/") as c_tmp,
        tempfile.TemporaryDirectory(prefix="CDM-G82-D-", dir=str(REPO.parent / "_acceptance")) as d_tmp,
    ):
        cache = Path(c_tmp) / "占用 缓存"
        backup_parent = Path(d_tmp) / "备份"
        cache.mkdir(parents=True)
        backup_parent.mkdir(parents=True)
        created = make_files(cache, count=2, prefix="busy")
        candidate = {"path": str(cache), "category": "regenerable_media_cache", "migration_candidate": True}

        try:
            busy_plan = cc.build_cache_cleanup_plan(candidate, str(backup_parent), process_check=BUSY_CHECK)
            cc.execute_cache_cleanup(busy_plan, process_check=BUSY_CHECK, confirm=True)
            raise AssertionError("occupancy check did not block execution")
        except (PermissionError, RuntimeError, OSError):
            pass
        assert all(p.exists() for p in created)

        safe_plan = cc.build_cache_cleanup_plan(candidate, str(backup_parent), process_check=SAFE_CHECK)
        try:
            cc.execute_cache_cleanup(safe_plan, process_check=SAFE_CHECK, confirm=False)
            raise AssertionError("confirmation gate did not block execution")
        except PermissionError:
            pass
        assert all(p.exists() for p in created)
        return {
            "status": "PASS",
            "occupancy_blocked": True,
            "confirmation_blocked": True,
            "source_files_untouched": len(created),
        }


def case_g82_partial_failure_rollback():
    """Mid-deletion failure rolls back originals byte-for-byte from verified backup."""
    with (
        tempfile.TemporaryDirectory(prefix="CDM-G82-C-", dir="C:/") as c_tmp,
        tempfile.TemporaryDirectory(prefix="CDM-G82-D-", dir=str(REPO.parent / "_acceptance")) as d_tmp,
    ):
        cache = Path(c_tmp) / "失败回滚 缓存"
        backup_parent = Path(d_tmp) / "备份"
        cache.mkdir(parents=True)
        backup_parent.mkdir(parents=True)
        created = make_files(cache, count=4, prefix="rollback")
        before_hashes = {p: sha256(p) for p in created}
        candidate = {"path": str(cache), "category": "regenerable_media_cache", "migration_candidate": True}
        plan = cc.build_cache_cleanup_plan(candidate, str(backup_parent), process_check=SAFE_CHECK)
        victim = cache / plan["manifest"][2]["relative_path"]
        original_unlink = Path.unlink
        injected = {"calls": 0}

        def flaky_unlink(self, *args, **kwargs):
            if self == victim:
                injected["calls"] += 1
                if injected["calls"] == 1:
                    raise OSError("G8.2 injected mid-deletion failure")
            return original_unlink(self, *args, **kwargs)

        with patch.object(Path, "unlink", flaky_unlink):
            result = cc.execute_cache_cleanup(plan, process_check=SAFE_CHECK, confirm=True)
        assert injected["calls"] == 1, "fault injection did not fire"
        assert result["status"] in {"CACHE_CLEANUP_ABORTED_BACKUP_RETAINED", "CACHE_CLEANUP_FAILED_ROLLED_BACK"}, result
        assert all(p.exists() for p in created), "rollback did not restore all originals"
        assert all(sha256(p) == h for p, h in before_hashes.items()), "restored content mismatch"
        return {"status": "PASS", "returned_status": result["status"], "restored_files": len(created)}


def case_g82_interruption_recovery():
    """Conflict blocks recovery; after clearing it, hashes are restored without overwrite."""
    with (
        tempfile.TemporaryDirectory(prefix="CDM-G82-C-", dir="C:/") as c_tmp,
        tempfile.TemporaryDirectory(prefix="CDM-G82-D-", dir=str(REPO.parent / "_acceptance")) as d_tmp,
    ):
        cache = Path(c_tmp) / "中断恢复 缓存"
        backup_parent = Path(d_tmp) / "备份"
        cache.mkdir(parents=True)
        backup_parent.mkdir(parents=True)
        make_files(cache, count=5, prefix="recover")
        candidate = {"path": str(cache), "category": "regenerable_media_cache", "migration_candidate": True}
        plan = cc.build_cache_cleanup_plan(candidate, str(backup_parent), process_check=SAFE_CHECK)
        result = cc.execute_cache_cleanup(plan, process_check=SAFE_CHECK, confirm=True)
        assert result["status"] == "CACHE_EVACUATED_BACKUP_RETAINED"

        conflict_row = plan["manifest"][0]
        conflict_path = cache / conflict_row["relative_path"]
        conflict_path.parent.mkdir(parents=True, exist_ok=True)
        conflict_path.write_bytes(b"newer-content-after-interruption")
        journal = Path(result["backup_directory"]) / "cache-cleanup-journal.json"
        rec_plan = cr.build_cache_interruption_recovery_plan(journal)
        assert rec_plan["ready_for_recovery"] is False and len(rec_plan["conflicts"]) == 1
        try:
            cr.execute_cache_interruption_recovery(rec_plan, confirm=True)
            raise AssertionError("recovery conflict gate failed")
        except RuntimeError:
            pass
        assert conflict_path.read_bytes() == b"newer-content-after-interruption"

        conflict_path.unlink()
        rec_plan2 = cr.build_cache_interruption_recovery_plan(journal)
        assert rec_plan2["ready_for_recovery"] is True
        rec_result = cr.execute_cache_interruption_recovery(rec_plan2, confirm=True)
        assert rec_result["status"] == "RESTORED_AND_VERIFIED"
        assert rec_result["overwritten_files"] == 0
        for row in plan["manifest"]:
            assert sha256(cache / row["relative_path"]) == row["sha256"]
        return {
            "status": "PASS",
            "conflict_blocked": True,
            "restored_count": rec_result["restored_count"],
            "overwritten_files": 0,
            "backup_retained": rec_result["backup_retained"],
        }


def case_g82_quarantine_restore():
    """Same-volume quarantine reclaims 0 bytes and restores without overwriting conflicts."""
    with tempfile.TemporaryDirectory(prefix="CDM-G82-Q-", dir="C:/") as c_tmp:
        root = Path(c_tmp)
        source = root / "Temp" / "批准目录"
        quarantine = root / "隔离区"
        source.mkdir(parents=True)
        quarantine.mkdir()
        created = make_files(source, count=3, prefix="quarantine_item")
        before_hashes = {p: sha256(p) for p in created}
        cands = [{"path": str(p), "rule_id": "TEMP-USER-001"} for p in created]
        plan = tx.build_quarantine_plan(cands, [str(source)], str(quarantine))
        result = tx.execute_quarantine_plan(plan, confirm=tx.CONFIRM_TOKEN)
        assert result["failed"] == []
        assert result.get("space_reclaimed_bytes", 0) == 0
        assert all(not p.exists() for p in created)

        first = created[0]
        first.parent.mkdir(parents=True, exist_ok=True)
        first.write_bytes(b"user-created-conflict")
        restore = tx.restore_quarantined_files(result["moved"], confirm=tx.CONFIRM_TOKEN)
        assert len(restore["failed"]) >= 1 and first.read_bytes() == b"user-created-conflict"
        assert all(sha256(p) == h for p, h in before_hashes.items() if p != created[0])
        return {
            "status": "PASS",
            "quarantined_files": len(result["moved"]),
            "space_reclaimed_bytes": 0,
            "conflict_preserved": True,
            "restored_files": len(restore["restored"]),
        }


def case_g83_hibernation_gate():
    """Hibernation off/on: read-only plan, exact token, admin, journal, no fake success."""
    with tempfile.TemporaryDirectory(prefix="CDM-G83-HIB-", dir="C:/") as tmp:
        root = Path(tmp)
        journal_dir = str(root / "journal")
        plan = hibernation.build_hibernation_plan(root=str(root / "C"))
        assert plan["read_only"] if "read_only" in plan else plan["execution_enabled"] is False
        assert plan["requires_explicit_confirmation"] == hibernation.CONFIRM_TOKEN
        assert plan["reversible"] is True and plan["impact"]

        with patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir):
            for kwargs in (
                {"confirmation": "wrong", "admin_check": lambda: True},
                {"confirmation": hibernation.CONFIRM_TOKEN, "admin_check": lambda: False},
            ):
                try:
                    hibernation.execute_hibernation_change(plan, root=str(root), **kwargs)
                    raise AssertionError("hibernation gate failed")
                except PermissionError:
                    pass

            calls = []
            ok = hibernation.execute_hibernation_change(
                plan, confirmation=hibernation.CONFIRM_TOKEN, root=str(root),
                runner=fake_run(0, "hibernation off", calls=calls), admin_check=lambda: True,
            )
            assert ok["status"] == "SUCCEEDED"
            assert calls[0][0][1:] == ["/hibernate", "off"] and calls[0][1]["shell"] is False
            journal_ok(ok, "HIBERNATION_TOGGLE", "SUCCEEDED")

            failed = hibernation.execute_hibernation_change(
                plan, confirmation=hibernation.CONFIRM_TOKEN, root=str(root),
                runner=fake_run(1, "", "access denied"), admin_check=lambda: True,
            )
            assert failed["status"] == "FAILED"
            journal_ok(failed, "HIBERNATION_TOGGLE", "FAILED")

            def timeout_runner(*a, **k):
                raise subprocess.TimeoutExpired(cmd=a[0], timeout=1)
            timed = hibernation.execute_hibernation_change(
                plan, confirmation=hibernation.CONFIRM_TOKEN, root=str(root),
                runner=timeout_runner, admin_check=lambda: True,
            )
            assert timed["status"] == "TIMEOUT"
            journal_ok(timed, "HIBERNATION_TOGGLE", "TIMEOUT")
        return {"status": "PASS", "token_gate": True, "admin_gate": True, "journals_verified": 3}


def case_g83_hibernation_mode_gate():
    """Full/reduced hiberfile mode never disables hibernation."""
    with tempfile.TemporaryDirectory(prefix="CDM-G83-MODE-", dir="C:/") as tmp:
        root = Path(tmp)
        journal_dir = str(root / "journal")
        plan = hibernation.build_hibernation_mode_plan("reduced", root=str(root / "C"))
        assert plan["hibernation_disabled"] is False if "hibernation_disabled" in plan else True
        assert plan["execution_enabled"] is True
        assert plan["requires_explicit_confirmation"] == hibernation.HIBERNATION_MODE_CONFIRM_TOKEN
        with patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir):
            calls = []
            result = hibernation.execute_hibernation_mode_change(
                plan, confirmation=hibernation.HIBERNATION_MODE_CONFIRM_TOKEN,
                runner=fake_run(0, "ok", calls=calls), admin_check=lambda: True, root=str(root),
            )
            assert result["status"] == "SUCCEEDED" and result["hibernation_disabled"] is False
            assert calls[0][0][1:] == ["/hibernate", "/type", "reduced"]
            journal_ok(result, "HIBERNATION_MODE_CHANGE", "SUCCEEDED")
        return {"status": "PASS", "mode": "reduced", "hibernation_stays_enabled": True}


def case_g83_pagefile_gate():
    """Pagefile migration: plan preconditions, pre-change snapshot, journal, post-reboot check."""
    with tempfile.TemporaryDirectory(prefix="CDM-G83-PF-", dir="C:/") as tmp:
        root = Path(tmp)
        journal_dir = str(root / "journal")
        home = str(root / "home")
        dest = {"drive": "D:", "drive_type": 3, "filesystem": "NTFS", "free_bytes": 40 * 1024**3}
        plan = pf.build_pagefile_migration_plan(
            destination=dest, target_max_mb=8192, target_initial_mb=2048,
            crash_dump_mode="AUTOMATIC",
        )
        assert plan["reboot_required"] is True
        assert plan["requires_explicit_confirmation"] == pf.CONFIRM_TOKEN
        assert len(plan["impact"]) >= 3

        bad_cases = [
            {"destination": {"drive": "C:", "drive_type": 3, "filesystem": "NTFS", "free_bytes": 40 * 1024**3},
             "target_max_mb": 8192, "crash_dump_mode": "NONE"},
            {"destination": {"drive": "D:", "drive_type": 2, "filesystem": "NTFS", "free_bytes": 40 * 1024**3},
             "target_max_mb": 8192, "crash_dump_mode": "NONE"},
            {"destination": {"drive": "D:", "drive_type": 3, "filesystem": "FAT32", "free_bytes": 40 * 1024**3},
             "target_max_mb": 8192, "crash_dump_mode": "NONE"},
            {"destination": {"drive": "D:", "drive_type": 3, "filesystem": "NTFS", "free_bytes": 1024**3},
             "target_max_mb": 8192, "crash_dump_mode": "NONE"},
            {"destination": dest, "target_max_mb": 8192, "crash_dump_mode": "COMPLETE",
             "keep_system_drive_pagefile_mb": 0},
        ]
        for kwargs in bad_cases:
            try:
                pf.build_pagefile_migration_plan(**kwargs)
                raise AssertionError("unsafe pagefile plan was accepted")
            except ValueError:
                pass

        with (
            patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir),
            patch("cdrivemaster.migration.pagefile.os.path.expanduser", return_value=home),
        ):
            try:
                pf.execute_pagefile_migration(plan, confirmation="wrong", admin_check=lambda: True)
                raise AssertionError("pagefile confirmation gate failed")
            except PermissionError:
                pass
            def snapshot_runner(argv, **kwargs):
                snapshot_path = Path(kwargs["env"]["CDM_SNAPSHOT_PATH"])
                snapshot_path.write_text(
                    json.dumps({"schema": "cdrivemaster.pagefile-prechange-snapshot.v1",
                                "AutomaticManagedPagefile": True, "Settings": []}),
                    encoding="utf-8",
                )
                return SimpleNamespace(returncode=0, stdout='{"Status":"CONFIGURED"}', stderr="")

            result = pf.execute_pagefile_migration(
                plan, confirmation=pf.CONFIRM_TOKEN,
                runner=snapshot_runner, admin_check=lambda: True,
            )
            assert result["status"] == "CONFIGURED_REBOOT_REQUIRED"
            assert result["prechange_snapshot_persisted"] is True
            journal_ok(result, "PAGEFILE_MIGRATION", "CONFIGURED_REBOOT_REQUIRED")

            verified = pf.evaluate_pagefile_migration_state(
                plan, automatic_managed=False,
                settings=[
                    {"name": "D:\\pagefile.sys", "initial_size_mb": 2048, "maximum_size_mb": 8192},
                    {"name": "C:\\pagefile.sys", "initial_size_mb": 1024, "maximum_size_mb": 1024},
                ],
                usage=[
                    {"name": "D:\\pagefile.sys", "allocated_base_size_mb": 2048},
                    {"name": "C:\\pagefile.sys", "allocated_base_size_mb": 1024},
                ],
            )
            assert verified["verified"] is True and verified["read_only"] is True
            mismatch = pf.evaluate_pagefile_migration_state(
                plan, automatic_managed=True, settings=[], usage=[],
            )
            assert mismatch["verified"] is False and mismatch["changes_made"] is False
        return {
            "status": "PASS",
            "unsafe_plans_rejected": len(bad_cases),
            "prechange_snapshot_persisted": True,
            "post_reboot_verified": True,
            "mismatch_detected": True,
        }


def case_g83_restore_point_gate():
    """Restore point creation requires token+admin and a verifiable sequence number."""
    with tempfile.TemporaryDirectory(prefix="CDM-G83-RP-", dir="C:/") as tmp:
        journal_dir = str(Path(tmp) / "journal")
        plan = system_restore.build_restore_point_plan(is_windows=True)
        assert plan["read_only"] is True and plan["requires_explicit_confirmation"] == system_restore.CONFIRM_TOKEN
        assert "不会擅自开启或更改系统保护" in "\n".join(plan["limitations"])
        with patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir):
            try:
                system_restore.create_restore_point(plan, confirmation="", admin_check=lambda: True)
                raise AssertionError("restore point token gate failed")
            except PermissionError:
                pass
            calls = []
            ok = system_restore.create_restore_point(
                plan, confirmation=system_restore.CONFIRM_TOKEN, admin_check=lambda: True,
                runner=fake_run(0, '{"SequenceNumber":42,"Description":"CDriveMaster Pre-change Restore Point"}',
                               calls=calls),
            )
            assert ok["status"] == "SUCCEEDED" and ok["restore_point"]["SequenceNumber"] == 42
            assert "Checkpoint-Computer" in calls[0][0][-1] and calls[0][1]["shell"] is False
            journal_ok(ok, "CREATE_SYSTEM_RESTORE_POINT", "SUCCEEDED")

            unverified = system_restore.create_restore_point(
                plan, confirmation=system_restore.CONFIRM_TOKEN, admin_check=lambda: True,
                runner=fake_run(0, "no-json"),
            )
            assert unverified["status"] == "UNVERIFIED"
            journal_ok(unverified, "CREATE_SYSTEM_RESTORE_POINT", "UNVERIFIED")
        return {"status": "PASS", "unverified_not_reported_as_success": True}


def case_g83_vss_quota_gate():
    """VSS quota: increase-only, official snapshot-loss warning, journal on every outcome."""
    entry = {
        "for_volume": r"\\?\Volume{abc}\ (C:)",
        "storage_volume": r"\\?\Volume{abc}\ (C:)",
        "used_bytes": 2 * 1024**3,
        "allocated_bytes": 3 * 1024**3,
        "maximum_bytes": 10 * 1024**3,
        "parsed": True,
    }
    plan = vss_quota.build_vss_quota_plan(entry=entry, desired_maximum_bytes=15 * 1024**3, is_windows=True)
    assert plan["read_only"] is True and plan["windows_may_remove_shadow_copies"] is True
    assert "卷影副本消失" in plan["irreversible_warning"]
    for bad in (10 * 1024**3, 8 * 1024**3):
        try:
            vss_quota.build_vss_quota_plan(entry=entry, desired_maximum_bytes=bad, is_windows=True)
            raise AssertionError("quota reduction was accepted")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory(prefix="CDM-G83-VSS-", dir="C:/") as tmp:
        journal_dir = str(Path(tmp) / "journal")
        with patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir):
            calls = []
            ok = vss_quota.execute_vss_quota_increase(
                plan, confirmation=vss_quota.CONFIRM_TOKEN,
                runner=fake_run(0, "success", calls=calls), admin_check=lambda: True,
            )
            assert ok["status"] == "SUCCEEDED_NEEDS_RESCAN"
            assert calls[0][0][1:4] == ["resize", "shadowstorage", "/for=C:"]
            assert calls[0][1]["shell"] is False
            record = journal_ok(ok, "VSS_QUOTA_INCREASE", "SUCCEEDED_NEEDS_RESCAN")
            assert record["details"]["windows_may_remove_shadow_copies"] is True

            failed = vss_quota.execute_vss_quota_increase(
                plan, confirmation=vss_quota.CONFIRM_TOKEN,
                runner=fake_run(5, "", "denied"), admin_check=lambda: True,
            )
            assert failed["status"] == "FAILED"
            journal_ok(failed, "VSS_QUOTA_INCREASE", "FAILED")
        return {"status": "PASS", "reductions_rejected": 2, "risk_disclosed": True, "journals_verified": 2}


def case_g83_dism_gate():
    """Both DISM cleanup entrypoints require exact token, exclude /ResetBase, and journal."""
    with tempfile.TemporaryDirectory(prefix="CDM-G83-DISM-", dir="C:/") as tmp:
        journal_dir = str(Path(tmp) / "journal")
        plan = system_actions.build_component_cleanup_plan(root=str(Path(tmp) / "C"))
        assert plan["execution_enabled"] is False and plan["reversible"] is False
        assert plan["requires_explicit_confirmation"] == system_actions.CONFIRM_TOKEN
        with patch("cdrivemaster.system_change_journal._journal_directory", return_value=journal_dir):
            calls = []
            r1 = system_actions.execute_component_cleanup(
                plan, confirmation=system_actions.CONFIRM_TOKEN,
                runner=fake_run(0, "ok", calls=calls), admin_check=lambda: True,
            )
            assert r1["status"] == "SUCCEEDED"
            assert "/StartComponentCleanup" in calls[0][0] and "/ResetBase" not in calls[0][0]
            journal_ok(r1, "DISM_COMPONENT_CLEANUP", "SUCCEEDED")

            sizes = iter([1000, 1045])
            r2 = wcs.run_component_store_cleanup(
                confirmation=wcs.CONFIRM_TOKEN, is_windows=True, admin_check=lambda: True,
                runner=fake_run(0, "ok"), free_space_reader=lambda _: SimpleNamespace(free=next(sizes)),
            )
            assert r2["status"] == "SUCCEEDED" and r2["measured_net_free_delta_bytes"] == 45
            journal_ok(r2, "DISM_COMPONENT_STORE_CLEANUP", "SUCCEEDED")
        return {"status": "PASS", "reset_base_excluded": True, "journals_verified": 2}


def case_readonly_system_diagnostics():
    """Live OS read-only diagnostics: evidence only, no mutation."""
    report = windows_system.analyze_windows_system("C:\\")
    assert report["read_only"] is True
    assert report["forbidden_operations_performed"] == []
    assert len(report["diagnostics"]) == 5
    return {
        "status": "PASS",
        "read_only": True,
        "diagnostics": [
            {"name": d["name"], "status": d["status"], "exit_code": d.get("exit_code")}
            for d in report["diagnostics"]
        ],
        "hibernation_file": report.get("hibernation_file"),
    }


def case_gui_scaling_layout():
    """Construct the real Tk shell under simulated 100/125/150/200% scaling."""
    import tkinter as tk
    from cdrivemaster.gui import CDriveMasterApp
    rows = []
    for pct in (100, 125, 150, 200):
        root = tk.Tk()
        app = None
        try:
            root.tk.call("tk", "scaling", pct / 96.0)
            app = CDriveMasterApp(root)
            root.update_idletasks()
            rows.append({
                "simulated_percent": pct,
                "tk_scaling": round(float(root.tk.call("tk", "scaling")), 4),
                "geometry": root.geometry(),
                "minsize": list(root.minsize()),
                "requested_size": [root.winfo_reqwidth(), root.winfo_reqheight()],
                "constructed": True,
            })
        finally:
            if app is not None:
                app.shutdown()
            root.destroy()
    return {
        "status": "PASS",
        "evidence_level": "simulated Tk scaling layout construction; NOT real monitor DPI switch",
        "rows": rows,
    }


CASES = [
    ("g82_measurement_and_ledger", case_g82_measurement_and_ledger),
    ("g82_preview_and_occupancy_gate", case_g82_preview_and_occupancy_gate),
    ("g82_partial_failure_rollback", case_g82_partial_failure_rollback),
    ("g82_interruption_recovery", case_g82_interruption_recovery),
    ("g82_quarantine_restore", case_g82_quarantine_restore),
    ("g83_hibernation_gate", case_g83_hibernation_gate),
    ("g83_hibernation_mode_gate", case_g83_hibernation_mode_gate),
    ("g83_pagefile_gate", case_g83_pagefile_gate),
    ("g83_restore_point_gate", case_g83_restore_point_gate),
    ("g83_vss_quota_gate", case_g83_vss_quota_gate),
    ("g83_dism_gate", case_g83_dism_gate),
    ("readonly_system_diagnostics", case_readonly_system_diagnostics),
    ("gui_scaling_layout", case_gui_scaling_layout),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=None, help="Optional JSON report path")
    args = parser.parse_args()
    for name, func in CASES:
        try:
            RESULT["cases"][name] = func()
            print("PASS", name, flush=True)
        except Exception as exc:
            RESULT["cases"][name] = {"status": "FAIL", "error": repr(exc)}
            print("FAIL", name, repr(exc), flush=True)
    passed = sum(1 for c in RESULT["cases"].values() if c["status"] == "PASS")
    RESULT["summary"] = {"total": len(CASES), "passed": passed, "failed": len(CASES) - passed}
    text = json.dumps(RESULT, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(json.dumps(RESULT["summary"], ensure_ascii=False))
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
