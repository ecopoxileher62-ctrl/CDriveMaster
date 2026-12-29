from __future__ import annotations
import json, os, shutil, subprocess
from datetime import datetime, timezone
from pathlib import Path

from .cleanup_measurement import compare_free_space

CONFIRM_TOKEN = "CLEAN-DEVELOPER-CACHE"
_COMMANDS = {
    "npm cache": ("npm", ["cache", "clean", "--force"]),
    "pip cache": ("pip", ["cache", "purge"]),
    "Yarn cache": ("yarn", ["cache", "clean"]),
    "pnpm store": ("pnpm", ["store", "prune"]),
}

def _free_bytes(path: Path):
    try: return int(shutil.disk_usage(path).free)
    except OSError: return None

def _default_process_checker(app: str):
    if os.name != "nt":
        raise OSError("开发工具缓存执行仅支持 Windows")
    script = ("$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process | "
              "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress")
    cp = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
        capture_output=True,text=True,encoding="utf-8",errors="replace",
        timeout=20,check=False,shell=False)
    if cp.returncode != 0:
        raise RuntimeError("无法可靠读取进程命令行，拒绝清理")
    try: data=json.loads(cp.stdout or "[]")
    except json.JSONDecodeError as exc: raise RuntimeError("进程检查结果无法解析，拒绝清理") from exc
    if isinstance(data,dict): data=[data]
    needles={
        "npm cache":("npm-cli.js","npm.cjs","npm cache"),
        "pip cache":("pip._internal","pip cache","pip.exe"),
        "Yarn cache":("yarn.js","yarn.cjs","yarn cache"),
        "pnpm store":("pnpm.cjs","pnpm store"),
    }[app]
    matches=[]
    for item in data:
        cmd=str(item.get("CommandLine") or "").casefold()
        if any(token in cmd for token in needles):
            matches.append({"pid":item.get("ProcessId"),"name":item.get("Name"),"command_line":cmd[:500]})
    return matches

def _profile_path(profile):
    app=str(profile.get("application",""))
    if app not in _COMMANDS: raise ValueError("不支持的开发工具缓存类型")
    if profile.get("category")!="developer_package_cache": raise ValueError("目标不是已识别的开发工具缓存")
    raw=str(profile.get("path","")).strip()
    if not raw: raise ValueError("缓存路径为空")
    path=Path(raw).expanduser().resolve(strict=True)
    if not path.is_dir() or path.is_symlink(): raise ValueError("缓存路径不是普通目录")
    return path

def preview_developer_cache(profile):
    app=str(profile.get("application",""))
    if app not in _COMMANDS: raise ValueError("不支持的开发工具缓存类型")
    path=_profile_path(profile)
    total=count=0
    rejected=[]
    stack=[path]
    while stack:
        current=stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    item=Path(entry.path)
                    try:
                        if entry.is_symlink() or item.is_symlink(): rejected.append(str(item))
                        elif entry.is_dir(follow_symlinks=False): stack.append(item)
                        elif entry.is_file(follow_symlinks=False):
                            total+=int(entry.stat(follow_symlinks=False).st_size); count+=1
                        else: rejected.append(str(item))
                    except OSError: rejected.append(str(item))
        except OSError: rejected.append(str(current))
    executable,args=_COMMANDS[app]
    return {"schema":"cdrivemaster.developer-cache-preview.v1","application":app,
        "path":str(path),"file_count":count,"logical_bytes":total,
        "rejected_count":len(rejected),"rejected_paths":rejected[:100],
        "command":[executable,*args],"execution_performed":False,
        "notice":"只读统计。真正清理由对应包管理器官方命令执行，不直接删除缓存目录。"}

def build_command_argv(binary: str, args: list[str], *, is_windows: bool) -> list[str]:
    """Build a no-shell argv, including Windows command-shim handling."""
    if is_windows and Path(binary).suffix.casefold() in {".cmd", ".bat"}:
        comspec = os.environ.get("COMSPEC", r"C:\\Windows\\System32\\cmd.exe")
        command_line = subprocess.list2cmdline([binary, *args])
        return [comspec, "/d", "/s", "/c", f'"{command_line}"']
    return [binary, *args]


def clean_developer_cache(profile,confirmation="",*,process_checker=None,runner=subprocess.run,
                          free_space_reader=_free_bytes,timeout_seconds=1800):
    if confirmation!=CONFIRM_TOKEN: raise PermissionError(f"必须明确确认短语 {CONFIRM_TOKEN}")
    preview=preview_developer_cache(profile)
    if preview["rejected_count"]: raise RuntimeError("缓存目录存在链接或无法枚举对象，拒绝执行")
    app=preview["application"]
    executable,args=_COMMANDS[app]
    binary=shutil.which(executable)
    if not binary: raise FileNotFoundError(f"未找到 {executable}，请确认对应开发工具已安装并加入 PATH")
    checker=process_checker or (lambda:_default_process_checker(app))
    active=checker()
    if active: raise RuntimeError("检测到对应包管理器任务仍在运行，拒绝清理："+repr(active[:5]))
    path=Path(preview["path"])
    before=free_space_reader(path)
    # npm/yarn/pnpm are commonly exposed as .cmd shims on Windows. Launch the
    # command processor explicitly with a fixed, quoted command; never use shell=True.
    argv = build_command_argv(binary, args, is_windows=(os.name == "nt"))
    started=datetime.now(timezone.utc).isoformat()
    try:
        cp=runner(argv,capture_output=True,text=True,encoding="utf-8",errors="replace",
                  timeout=timeout_seconds,check=False,shell=False)
        after=free_space_reader(path)
        space_measurement = compare_free_space(
            {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": None if before is None else 0,
             "free_bytes": before, "captured_at": None},
            {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": None if after is None else 0,
             "free_bytes": after, "captured_at": None},
        ) if before is not None and after is not None else {
            "schema": "cdrivemaster.cleanup-space-measurement.v1",
            "status": "UNVERIFIED", "verified_free_space_delta_bytes": None,
            "notice": "清理前或清理后无法读取卷空间，实际变化未能核实。",
        }
        return {"schema":"cdrivemaster.developer-cache-result.v1",
            "status":"SUCCEEDED" if cp.returncode==0 else "FAILED","application":app,
            "path":str(path),"command":argv,"started_at":started,
            "completed_at":datetime.now(timezone.utc).isoformat(),"exit_code":cp.returncode,
            "stdout":(cp.stdout or "")[-12000:],"stderr":(cp.stderr or "")[-6000:],
            "free_before_bytes":before,"free_after_bytes":after,
            "actual_free_space_delta_bytes":after-before if before is not None and after is not None else None,
            "space_measurement": space_measurement,
            "reversible":False,
            "notice":"使用包管理器官方清理命令；后续构建可能需要重新下载依赖。实际空间变化包含同期系统活动影响。"}
    except subprocess.TimeoutExpired as exc:
        timeout_after = free_space_reader(path)
        timeout_measurement = compare_free_space(
            {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": 0,
             "free_bytes": before, "captured_at": None},
            {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": 0,
             "free_bytes": timeout_after, "captured_at": None},
        ) if before is not None and timeout_after is not None else {
            "schema": "cdrivemaster.cleanup-space-measurement.v1",
            "status": "UNVERIFIED", "verified_free_space_delta_bytes": None,
            "notice": "超时点无法读取卷空间；最终空间变化未能核实。",
        }
        return {"schema":"cdrivemaster.developer-cache-result.v1","status":"TIMEOUT_OR_STILL_RUNNING",
            "application":app,"path":str(path),"command":argv,"started_at":started,
            "error":repr(exc),"free_before_bytes":before,"free_after_bytes":timeout_after,
            "space_measurement_at_timeout": timeout_measurement,
            "reversible":False,"notice":"命令超时，进程可能仍在运行；此处仅为超时点测量，不代表最终结果。不要重复执行；先检查进程及日志。"}
    except OSError as exc:
        return {"schema":"cdrivemaster.developer-cache-result.v1","status":"LAUNCH_FAILED",
            "application":app,"path":str(path),"command":argv,"started_at":started,
            "error":repr(exc),"reversible":False}



_DEFAULT_CACHE_QUERIES = (
    ("npm", "npm", ["config", "get", "cache"], "npm cache"),
    ("pip", "pip", ["cache", "dir"], "pip cache"),
    ("pnpm", "pnpm", ["store", "path"], "pnpm store"),
    ("Yarn", "yarn", ["cache", "dir"], "Yarn cache"),
)


def _query_default_cache_path(tool: str, executable: str, args: list[str], application: str, *,
                              which=shutil.which, runner=subprocess.run) -> dict:
    """Ask the package manager itself for its effective cache path; read-only."""
    binary = which(executable)
    if not binary:
        return {"tool": tool, "application": application,
                "path": None, "discovery_state": "TOOL_NOT_INSTALLED",
                "discovery_command": [executable, *args]}
    argv = build_command_argv(binary, args, is_windows=(os.name == "nt"))
    try:
        cp = runner(argv, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=8, check=False, shell=False)
        output = (cp.stdout or "").strip().splitlines()
        raw = output[-1].strip().strip('"') if output else ""
        if cp.returncode != 0 or not raw or raw.lower() in {"undefined", "null", "none"}:
            return {"tool": tool, "application": application,
                    "path": None, "discovery_state": "QUERY_FAILED",
                    "discovery_command": argv, "detail": (cp.stderr or cp.stdout or "")[-1500:]}
        path = Path(raw).expanduser()
        if not path.is_absolute():
            return {"tool": tool, "application": application,
                    "path": None, "discovery_state": "INVALID_NON_ABSOLUTE_PATH",
                    "discovery_command": argv, "reported_path": raw}
        return {"tool": tool, "application": application,
                "path": str(path), "discovery_state": "DISCOVERED",
                "discovery_command": argv}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"tool": tool, "application": application,
                "path": None, "discovery_state": "QUERY_ERROR",
                "discovery_command": argv, "detail": repr(exc)}


def build_developer_cache_report(env: dict | None = None, *, discover_defaults: bool = True,
                                 which=shutil.which, runner=subprocess.run) -> dict:
    """Read-only inventory; optionally asks installed package managers for their own cache paths."""
    env = dict(os.environ if env is None else env)
    definitions = [
        ("pip", "PIP_CACHE_DIR", "pip cache"),
        ("npm", "NPM_CONFIG_CACHE", "npm cache"),
        ("pnpm", "PNPM_STORE_DIR", "pnpm store"),
        ("Yarn", "YARN_CACHE_FOLDER", "Yarn cache"),
    ]
    rows = []
    for tool, variable, application in definitions:
        raw = env.get(variable)
        row = {
            "tool": tool, "application": application, "path": raw,
            "path_state": "未配置" if not raw else "待检查",
            "discovery_state": "ENV_CONFIGURED" if raw else "NOT_CONFIGURED",
            "measurement": {"files": 0, "directories": 0, "logical_bytes": 0},
            "warning": "只读统计；清理须通过对应包管理器官方命令并确认任务已停止。",
        }
        if not raw and discover_defaults:
            query = next(x for x in _DEFAULT_CACHE_QUERIES if x[0] == tool)
            found = _query_default_cache_path(*query, which=which, runner=runner)
            row["discovery_state"] = found["discovery_state"]
            row["discovery_command"] = found.get("discovery_command")
            if found.get("detail"):
                row["discovery_detail"] = found["detail"]
            raw = found.get("path")
            row["path"] = raw
        if raw:
            path = Path(raw).expanduser()
            try:
                if not path.exists() or not path.is_dir():
                    row["path_state"] = "路径不存在或不可访问"
                else:
                    resolved = path.resolve(strict=True)
                    total = files = directories = errors = 0
                    stack = [resolved]
                    while stack:
                        current = stack.pop()
                        try:
                            with os.scandir(current) as entries:
                                for entry in entries:
                                    try:
                                        if entry.is_symlink():
                                            errors += 1
                                        elif entry.is_dir(follow_symlinks=False):
                                            directories += 1
                                            stack.append(Path(entry.path))
                                        elif entry.is_file(follow_symlinks=False):
                                            files += 1
                                            total += int(entry.stat(follow_symlinks=False).st_size)
                                        else:
                                            errors += 1
                                    except OSError:
                                        errors += 1
                        except OSError:
                            errors += 1
                    row["path"] = str(resolved)
                    row["measurement"] = {
                        "files": files, "directories": directories,
                        "logical_bytes": total, "error_count": errors,
                    }
                    row["path_state"] = "可访问" if errors == 0 else f"部分不可读（{errors}）"
            except (OSError, RuntimeError):
                row["path_state"] = "路径解析失败"
        rows.append(row)
    return {
        "schema": "cdrivemaster.developer-cache-inventory.v2",
        "read_only": True,
        "package_managers": rows,
        "discovery_performed": bool(discover_defaults),
        "notice": "默认缓存路径由各包管理器自身的只读查询命令返回；未执行清理命令，不猜测路径。",
    }
