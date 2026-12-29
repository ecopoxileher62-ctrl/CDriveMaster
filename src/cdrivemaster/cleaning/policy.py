from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass, asdict

# Strong exclusions: names/extensions that may contain irreplaceable user data,
# credentials, application state, or recovery material.
PROTECTED_EXTENSIONS = {
    ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".p12", ".pfx",
    ".kdbx", ".ost", ".pst", ".vhd", ".vhdx", ".wsl",
}
PROTECTED_NAME_PARTS = {
    "cookies", "login data", "web data", "history", "bookmarks",
    "chat", "message", "msg", "contact", "account", "credential",
    "password", "wallet", "token", "profile", "backup", "save",
}
PROTECTED_PATH_PARTS = {
    "\\windows\\", "\\program files\\", "\\program files (x86)\\",
    "\\programdata\\", "\\system volume information\\",
    "\\windows\\winsxs\\", "\\windows\\installer\\",
    "\\wechat files\\", "\\xwechat_files\\", "\\tencent files\\",
    "\\documents\\", "\\desktop\\", "\\downloads\\",
    "\\onedrive\\", "\\dropbox\\",
}

CACHE_PATH_MARKERS = (
    "\\cache\\", "\\cache2\\", "\\code cache\\", "\\gpucache\\",
    "\\media cache files\\", "\\httpcache\\",
)
TEMP_PATH_MARKERS = ("\\windows\\temp\\", "\\appdata\\local\\temp\\", "\\temp\\")

@dataclass
class PolicyResult:
    path: str
    size_bytes: int
    decision: str
    risk: str
    reason: str
    requires_app_closed: bool
    rule_id: str


def classify_candidate(path_text: str, size_bytes: int, rule_id: str = "") -> PolicyResult:
    p = str(path_text).replace("/", "\\").lower()
    name = Path(path_text).name.lower()
    ext = Path(path_text).suffix.lower()

    if ext in PROTECTED_EXTENSIONS or any(x in name for x in PROTECTED_NAME_PARTS):
        return PolicyResult(path_text, size_bytes, "PROTECTED", "极高",
                            "文件类型或名称可能包含数据库、凭据、配置或用户状态，禁止自动清理",
                            False, "POLICY-PROTECT-001")

    if any(marker in p for marker in PROTECTED_PATH_PARTS):
        return PolicyResult(path_text, size_bytes, "PROTECTED", "极高",
                            "位于系统核心目录或个人资料目录，禁止自动清理",
                            False, "POLICY-PROTECT-002")

    if any(marker in p for marker in CACHE_PATH_MARKERS):
        return PolicyResult(path_text, size_bytes, "REVIEW_CACHE", "中",
                            "路径符合缓存目录特征，但仍需核验应用版本、占用状态及缓存可重建性",
                            True, "POLICY-CACHE-001")

    if any(marker in p for marker in TEMP_PATH_MARKERS):
        return PolicyResult(path_text, size_bytes, "REVIEW_TEMP", "低至中",
                            "位于临时目录；需检查文件占用、创建来源和系统/应用状态",
                            True, "POLICY-TEMP-001")

    return PolicyResult(path_text, size_bytes, "MANUAL_REVIEW", "高",
                        "无法仅凭路径确认用途，必须人工复核，不得自动删除",
                        False, "POLICY-UNKNOWN-001")


def review_candidate_report(candidate_report: dict) -> dict:
    """
    Transform a read-only candidate report into a conservative policy review.
    This function does not delete, move, rename, or open file contents.
    """
    rows = candidate_report.get("candidates", [])
    results = [classify_candidate(x.get("path", ""), int(x.get("size_bytes", 0)),
                                  x.get("rule_id", "")) for x in rows]
    summary = {}
    for item in results:
        row = summary.setdefault(item.decision, {"files": 0, "bytes": 0})
        row["files"] += 1
        row["bytes"] += item.size_bytes

    return {
        "stage": "G1.4-cleanup-policy-review",
        "read_only": True,
        "deletion_performed": False,
        "reviewed_count": len(results),
        "summary": summary,
        "items": [asdict(x) for x in results],
        "policy": {
            "PROTECTED": "禁止自动清理",
            "REVIEW_CACHE": "需关闭应用并复核后才能考虑清理",
            "REVIEW_TEMP": "需检查文件占用及用途后才能考虑清理",
            "MANUAL_REVIEW": "仅人工判断",
        },
        "notice": "所有分类均不是删除授权。本版本不提供自动删除执行接口。",
    }
