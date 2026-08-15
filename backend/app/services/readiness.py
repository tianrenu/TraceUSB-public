from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_action_policy_status, get_minimax_status
from app.core.paths import RuntimePaths
from app.services.registry_toolpack import inspect_registry_toolpack
from app.services.tshark_toolpack import inspect_tshark_toolpack
from app.services.yara_x_toolpack import inspect_yara_x_toolpack


READINESS_SCHEMA_VERSION = "traceusb.readiness.v1"

SIDE_EFFECTS_READINESS = {
    "writes_files": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}

ALLOWED_CONFIG_FILES = {"local.env.example", "local.env", "runtime_settings.json"}


def build_readiness_report(runtime: RuntimePaths) -> dict[str, Any]:
    runtime_info = classify_python_runtime(runtime, Path(sys.executable))
    manifest = verify_package_manifest(runtime)
    config = inspect_config_hygiene(runtime)
    admin = {"is_admin": is_admin()}
    minimax = get_minimax_status(config_dir=runtime.config_dir)
    action_policy = get_action_policy_status(config_dir=runtime.config_dir)
    tshark_protocol_analysis = inspect_tshark_toolpack(runtime).as_dict()
    registry_hive_analysis = inspect_registry_toolpack(runtime).as_dict()
    yara_x_scan = inspect_yara_x_toolpack(runtime).as_dict()
    backend = {
        "status": "pass",
        "service": "TraceUSB",
        "health_endpoint": "/api/health",
    }
    checklist = build_checklist(runtime, runtime_info, manifest, config, admin)
    operator_guidance = build_operator_guidance(
        runtime_info,
        manifest,
        config,
        admin,
        minimax,
    )

    return {
        "schema_version": READINESS_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall_status([runtime_info, manifest, config]),
        "traceusb_home_abs": str(runtime.traceusb_home.resolve()),
        "traceusb_home_rel": ".",
        "cases_root_abs": str(runtime.cases_root.resolve()),
        "cases_root_rel": "cases",
        "backend": backend,
        "runtime": runtime_info,
        "manifest": manifest,
        "config": config,
        "minimax": minimax,
        "action_policy": action_policy,
        "tshark_protocol_analysis": tshark_protocol_analysis,
        "registry_hive_analysis": registry_hive_analysis,
        "yara_x_scan": yara_x_scan,
        "admin": {
            "is_admin": admin["is_admin"],
            "status": "pass" if admin["is_admin"] else "warning",
        },
        "checklist": checklist,
        "operator_guidance": operator_guidance,
        "side_effects": dict(SIDE_EFFECTS_READINESS),
    }


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def classify_python_runtime(
    runtime: RuntimePaths,
    python_executable: Path | None,
) -> dict[str, Any]:
    if python_executable is None:
        return {
            "status": "warning",
            "python_abs_path": "",
            "python_rel_path": "",
            "runtime_kind": "current_python",
            "python_under_home": False,
            "is_embedded": False,
            "runtime_info_rel_path": "",
            "runtime_info_valid": False,
            "warnings": ["runtime_python_unknown"],
        }

    home = runtime.traceusb_home.resolve()
    python_path = python_executable.resolve()
    under_home = _is_relative_to(python_path, home)
    rel_path = python_path.relative_to(home).as_posix() if under_home else ""
    rel_lower = rel_path.lower()
    runtime_kind = "external"
    is_embedded = False
    runtime_info_rel = ""
    runtime_info_valid = False
    warnings: list[str] = []

    if under_home and rel_lower == "runtime/python/python.exe":
        runtime_kind = "portable_python"
        runtime_info_path = python_path.parent / "TRACEUSB_RUNTIME_INFO.json"
        runtime_info_rel = runtime.rel_to_home(runtime_info_path).as_posix()
        try:
            payload = json.loads(runtime_info_path.read_text(encoding="utf-8"))
            runtime_info_valid = True
            if payload.get("runtime_kind") == "embedded":
                runtime_kind = "embedded"
                is_embedded = True
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            warnings.append("runtime_info_missing_or_invalid")
    elif under_home and rel_lower == "runtime/python/scripts/python.exe":
        runtime_kind = "venv"
        warnings.append("runtime_is_venv_not_embedded")
    else:
        warnings.append("runtime_python_outside_traceusb_home")

    return {
        "status": "pass" if is_embedded else "warning",
        "python_abs_path": str(python_path),
        "python_rel_path": rel_path,
        "runtime_kind": runtime_kind,
        "python_under_home": under_home,
        "is_embedded": is_embedded,
        "runtime_info_rel_path": runtime_info_rel,
        "runtime_info_valid": runtime_info_valid,
        "warnings": warnings,
    }


def verify_package_manifest(runtime: RuntimePaths) -> dict[str, Any]:
    script_path = runtime.traceusb_home / "scripts" / "verify_package_manifest.py"
    if not script_path.is_file():
        script_path = Path(__file__).resolve().parents[3] / "scripts" / "verify_package_manifest.py"
    if not script_path.is_file():
        return {
            "status": "warning",
            "verified": False,
            "file_count": 0,
            "missing_count": 0,
            "mismatch_count": 0,
            "unexpected_count": 0,
            "error": "manifest_verifier_missing",
        }

    spec = importlib.util.spec_from_file_location("verify_package_manifest", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    result = module.verify_manifest(runtime.traceusb_home)
    error = str(result.error or "")
    status = "pass" if result.verified else ("warning" if error == "missing_manifest" else "error")
    return {
        "status": status,
        "verified": bool(result.verified),
        "file_count": int(result.file_count),
        "missing_count": len(result.missing),
        "mismatch_count": len(result.mismatched),
        "unexpected_count": len(result.unexpected),
        "error": error,
    }


def inspect_config_hygiene(runtime: RuntimePaths) -> dict[str, Any]:
    config_dir = runtime.config_dir
    file_names = (
        sorted(path.name for path in config_dir.iterdir() if path.is_file())
        if config_dir.is_dir()
        else []
    )
    unexpected = [name for name in file_names if name not in ALLOWED_CONFIG_FILES]
    warnings = [f"unexpected_config_file:{name}" for name in unexpected]
    return {
        "status": "warning" if unexpected else "pass",
        "config_dir_abs": str(config_dir.resolve()),
        "config_dir_rel": "config",
        "file_names": file_names,
        "local_env_example_present": "local.env.example" in file_names,
        "local_env_present": "local.env" in file_names,
        "runtime_settings_present": "runtime_settings.json" in file_names,
        "warnings": warnings,
    }


def build_checklist(
    runtime: RuntimePaths,
    runtime_info: dict[str, Any],
    manifest: dict[str, Any],
    config: dict[str, Any],
    admin: dict[str, Any],
) -> list[dict[str, str]]:
    cases_under_home = _is_relative_to(runtime.cases_root, runtime.traceusb_home)
    return [
        _check(
            "manifest_verified",
            "Package Manifest verified",
            "pass" if manifest.get("verified") is True else str(manifest.get("status") or "warning"),
            "manifests/package_manifest.sha256 校验结果。",
        ),
        _check(
            "runtime_embedded",
            "Runtime is embedded",
            "pass" if runtime_info.get("is_embedded") is True else "warning",
            "Release 包应使用 embedded Python runtime。",
        ),
        _check(
            "traceusb_home_resolved",
            "TRACEUSB_HOME resolved",
            "pass",
            "TRACEUSB_HOME 来自当前运行目录。",
        ),
        _check(
            "cases_under_home",
            "Cases under TRACEUSB_HOME",
            "pass" if cases_under_home else "error",
            "P0/P1 固定使用 TRACEUSB_HOME/cases。",
        ),
        _check(
            "config_hygiene",
            "Config hygiene",
            str(config.get("status") or "warning"),
            "只展示 config 文件名，不读取或显示密钥内容。",
        ),
        _check(
            "minimax_bool_only",
            "MiniMax bool-only",
            "pass",
            "MiniMax 只显示 configured 布尔状态。",
        ),
        _check(
            "admin_reviewed",
            "Admin status reviewed",
            "pass" if admin.get("is_admin") is True else "warning",
            "普通权限不阻断，但高权限取证能力可能受限。",
        ),
    ]


def build_operator_guidance(
    runtime_info: dict[str, Any],
    manifest: dict[str, Any],
    config: dict[str, Any],
    admin: dict[str, Any],
    minimax: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        _guidance(
            "package_manifest",
            "Package Manifest",
            (
                "pass"
                if manifest.get("verified") is True
                else str(manifest.get("status") or "warning")
            ),
            "readiness_manifest_verified",
            (
                "Package Manifest 已 verified，保存 Settings readiness 截图或 API 输出。"
                if manifest.get("verified") is True
                else "重新复制 release 目录或重新生成发布包，再运行 package manifest verification。"
            ),
        ),
        _guidance(
            "embedded_runtime",
            "Embedded runtime",
            "pass" if runtime_info.get("is_embedded") is True else "warning",
            "readiness_runtime_is_embedded",
            (
                "Embedded Python runtime 已识别，可继续 release handoff 检查。"
                if runtime_info.get("is_embedded") is True
                else "不要把开发 Python 或 venv 当作跨主机 release evidence；请使用 embedded runtime 发布包。"
            ),
        ),
        _guidance(
            "config_hygiene",
            "Config hygiene",
            str(config.get("status") or "warning"),
            "readiness_config_hygiene",
            (
                "Config hygiene 正常；API 只返回文件名和配置状态。"
                if config.get("status") == "pass"
                else "检查 config 目录，只保留 local env example、local env 或 runtime settings。"
            ),
        ),
        _guidance(
            "minimax_configuration",
            "MiniMax configuration",
            "pass" if minimax.get("configured") is True else "warning",
            "readiness_minimax_configured_bool_only",
            (
                "MiniMax 已配置；需要云端 AI 的 Recommendations 或 Direct Command Loop 可以继续。"
                if minimax.get("configured") is True
                else "本地 deterministic 功能可继续；需要云端 AI 前先配置 MiniMax system variable 或便携 local env。"
            ),
        ),
        _guidance(
            "admin_permission",
            "Admin permission",
            "pass" if admin.get("is_admin") is True else "warning",
            "readiness_admin_status",
            (
                "管理员权限已确认，可执行需要高权限的 Windows triage。"
                if admin.get("is_admin") is True
                else "普通权限不阻断使用；需要高权限取证或主机命令时，以管理员方式重启 TraceUSB。"
            ),
        ),
        _guidance(
            "real_ssd_handoff_evidence",
            "Real SSD handoff evidence",
            "manual_check",
            "media_verify_status=pass",
            "真实 SSD / 跨主机 handoff 仍需按 docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md 保存 verify_release_on_media.ps1 OutputPath。",
        ),
        _guidance(
            "operator_workflow_next",
            "Operator workflow next",
            "next",
            "operator_checklist",
            "完成 First-Run Readiness 后，进入 Notebook 查看 Operator Workflow Checklist，再创建或选择 Active Case 并导入 Evidence。",
        ),
    ]


def overall_status(items: list[dict[str, Any]]) -> str:
    statuses = {str(item.get("status", "")) for item in items}
    if "error" in statuses:
        return "error"
    if "warning" in statuses:
        return "warning"
    return "ready"


def _check(
    check_id: str,
    label: str,
    status: str,
    description: str,
) -> dict[str, str]:
    return {
        "id": check_id,
        "label": label,
        "status": status,
        "description": description,
    }


def _guidance(
    guidance_id: str,
    title: str,
    status: str,
    evidence_key: str,
    action: str,
) -> dict[str, Any]:
    return {
        "id": guidance_id,
        "title": title,
        "status": status,
        "evidence_key": evidence_key,
        "action": action,
        "confirmed_fact": False,
    }


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False
