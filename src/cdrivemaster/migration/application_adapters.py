from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HEALTH_SCHEMA = "cdrivemaster.application-health.v1"
ADAPTER_ID = "chromium-isolated-cache-io-smoke.v2"
CACHE_PROBE_MARKER = "CDM_LOCAL_CACHE_IO_PROBE_V2"


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _nonempty_files(root: Path) -> list[Path]:
    found = []
    if not root.exists() or _is_reparse(root):
        return found
    for current, dirs, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirs[:] = [d for d in dirs if not _is_reparse(current_path / d)]
        for name in files:
            path = current_path / name
            try:
                if not _is_reparse(path) and path.is_file() and path.stat().st_size > 0:
                    found.append(path)
            except OSError:
                continue
    return found


def run_chromium_isolated_cache_smoke(
    staging_result: dict,
    executable: str,
    *,
    runner=None,
    platform_is_windows=None,
    timeout_seconds: int = 35,
) -> dict:
    """
    Exercise Chromium's disk-cache argument against a local-only HTTP fixture.

    The user's real profile is never opened. The test writes only to a uniquely
    named disposable probe directory inside the verified staging directory.
    The probe is removed afterwards. Result is always PARTIAL: it does not
    validate the migrated production cache contents or authorize source release.
    """
    is_windows = (os.name == "nt") if platform_is_windows is None else platform_is_windows
    if not is_windows:
        raise OSError("浏览器隔离缓存 I/O 适配器仅支持 Windows")
    if staging_result.get("status") != "STAGED_AND_VERIFIED":
        raise ValueError("必须先完成迁移暂存和首次 SHA-256 校验")

    source = Path(staging_result["source"]).resolve(strict=True)
    target = Path(staging_result["staging_directory"]).resolve(strict=True)
    if not source.is_dir() or not target.is_dir() or _is_reparse(source) or _is_reparse(target):
        raise ValueError("源目录或暂存目标无效/为重解析点")

    exe = Path(executable).resolve(strict=True)
    if not exe.is_file() or exe.name.casefold() not in {"chrome.exe", "msedge.exe"}:
        raise ValueError("目前只支持 Chrome 或 Microsoft Edge 可执行文件")

    run = runner or subprocess.run
    app_id = "google-chrome" if exe.name.casefold() == "chrome.exe" else "microsoft-edge"
    version = run(
        [str(exe), "--version"], capture_output=True, text=True,
        timeout=timeout_seconds, check=False, shell=False
    )
    version_text = (version.stdout or version.stderr or "").strip()
    if version.returncode != 0 or not version_text:
        raise RuntimeError(f"无法读取浏览器版本：{version_text or version.returncode}")

    probe = target / f".cdm-cache-io-probe-{os.getpid()}-{next(tempfile._get_candidate_names())}"
    user_profile = None
    server = None
    server_thread = None
    checks = []
    network_accessed = False
    try:
        probe.mkdir()
        user_profile = tempfile.TemporaryDirectory(prefix="cdm-chromium-profile-")

        class FixtureHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                if self.path == "/":
                    body = (
                        "<!doctype html><html><head><title>CDM local probe</title></head>"
                        "<body><div id='result'>" + CACHE_PROBE_MARKER + "</div>"
                        "<script src='/probe.js'></script></body></html>"
                    ).encode("utf-8")
                    content_type = "text/html; charset=utf-8"
                elif self.path == "/probe.js":
                    body = ("document.body.dataset.cdmProbe='loaded';" * 2000).encode("utf-8")
                    content_type = "application/javascript"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        server.daemon_threads = True
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"

        args = [
            str(exe),
            "--headless=new",
            "--disable-gpu",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=OptimizationHints,MediaRouter",
            f"--user-data-dir={user_profile.name}",
            f"--disk-cache-dir={probe}",
            "--dump-dom",
            url,
        ]
        launched = run(
            args, capture_output=True, text=True, timeout=timeout_seconds,
            check=False, shell=False
        )
        output = (launched.stdout or "") + "\n" + (launched.stderr or "")
        if launched.returncode != 0:
            raise RuntimeError(
                f"浏览器本地隔离缓存测试启动失败：{(launched.stderr or launched.stdout or '').strip()}"
            )
        if CACHE_PROBE_MARKER not in output:
            raise RuntimeError("浏览器未返回本地测试页面标记，无法确认页面加载完成")
        cache_files = _nonempty_files(probe)
        if not cache_files:
            raise RuntimeError("浏览器虽启动成功，但未在指定 disk-cache-dir 中产生非空缓存文件")

        checks.extend([
            {
                "name": "browser_version_query",
                "status": "PASS",
                "evidence": version_text[:300],
            },
            {
                "name": "isolated_local_fixture_load",
                "status": "PASS",
                "evidence": "浏览器通过 127.0.0.1 加载本地测试页面并返回唯一标记；未访问外网或用户真实配置。",
            },
            {
                "name": "chromium_disk_cache_write",
                "status": "PASS",
                "evidence": f"指定的临时 disk-cache-dir 中产生 {len(cache_files)} 个非空文件。",
            },
        ])
        return {
            "schema": HEALTH_SCHEMA,
            "status": "PARTIAL",
            "application_id": app_id,
            "adapter_id": ADAPTER_ID,
            "application_version": version_text[:300],
            "source": str(source),
            "tested_target": str(target),
            "checks": checks,
            "scope": "ISOLATED_LOCAL_HTTP_CACHE_IO_ONLY",
            "production_data_validation": False,
            "real_profile_tested": False,
            "network_accessed": False,
            "source_modified": False,
            "staging_probe_removed": True,
            "cache_io_evidence": {
                "probe_directory": str(probe),
                "nonempty_cache_file_count": len(cache_files),
                "total_probe_bytes": sum(p.stat().st_size for p in cache_files),
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
            "limitations": [
                "只验证浏览器能够将本地测试页面资源写入指定 disk-cache-dir。",
                "未加载用户真实浏览器配置、Cookie、密码、扩展、书签或历史记录。",
                "未验证迁移前缓存内容是否可被生产配置复用；缓存通常可再生成。",
                "未证明真实浏览器工作负载已切换到迁移目录。",
                "报告状态固定为 PARTIAL，不能作为源缓存删除或释放空间的依据。",
            ],
            "notice": "本检查仅证明隔离环境下浏览器缓存 I/O 路径可用；不授权切换生产路径或删除源数据。",
        }
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if server_thread is not None:
            server_thread.join(timeout=3)
        if probe.exists() and not _is_reparse(probe):
            shutil.rmtree(probe, ignore_errors=True)
        if user_profile is not None:
            user_profile.cleanup()
