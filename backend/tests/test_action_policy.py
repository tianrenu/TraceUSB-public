from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.core.config import (
    ACTION_POLICY_PROFILE_ENV,
    ActionPolicyProfile,
    get_action_policy_profile,
    get_action_policy_status,
)
from app.services.action_policy import (
    ActionRiskCategory,
    ActionRiskTier,
    VETTED_COLLECTION_DIGESTS,
    VETTED_INTERNAL_COLLECTION_DIGESTS,
    VettedCollectionIntegrityError,
    assess_windows_command,
    requires_action_approval,
    verify_vetted_internal_collection,
)
from app.services.evtx_events import EVTX_CONVERSION_SCRIPT, EVTX_CONVERTER_NAME
from app.services.playbooks.windows_quick_triage import WINDOWS_QUICK_TRIAGE_STEPS
from app.services.windows_host_collection_profile import (
    WINDOWS_HOST_COLLECTOR_PROFILES,
)
from app.services.windows_persistence_collection_profile import (
    WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
)


ROOT = Path(__file__).resolve().parents[2]


def test_action_policy_profile_defaults_and_is_closed(tmp_path):
    assert (
        get_action_policy_profile(config_dir=tmp_path, environment={})
        is ActionPolicyProfile.PROTOTYPE_FULL_ACCESS
    )
    assert (
        get_action_policy_profile(
            config_dir=tmp_path,
            environment={ACTION_POLICY_PROFILE_ENV: "commercial_5a"},
        )
        is ActionPolicyProfile.COMMERCIAL_5A
    )
    with pytest.raises(ValueError, match=ACTION_POLICY_PROFILE_ENV):
        get_action_policy_profile(
            config_dir=tmp_path,
            environment={ACTION_POLICY_PROFILE_ENV: "unsafe_fallback"},
        )


def test_action_policy_profile_uses_portable_fallback_and_env_precedence(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "local.env").write_text(
        f"{ACTION_POLICY_PROFILE_ENV}=commercial_5a\n",
        encoding="utf-8",
    )

    assert (
        get_action_policy_profile(config_dir=config_dir, environment={})
        is ActionPolicyProfile.COMMERCIAL_5A
    )
    status = get_action_policy_status(
        config_dir=config_dir,
        environment={ACTION_POLICY_PROFILE_ENV: "prototype_full_access"},
    )
    assert status == {
        "policy_version": "traceusb.action_policy.5a.v1",
        "profile": "prototype_full_access",
        "commercial_5a_enabled": False,
    }


@pytest.mark.parametrize(
    ("shell_type", "command_text"),
    [
        ("powershell", "Get-Process"),
        (
            "powershell",
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,Name | ConvertTo-Json -Depth 3",
        ),
        ("cmd", "hostname & ver & whoami /all & systeminfo"),
        (
            "cmd",
            'reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /s',
        ),
        ("cmd", "ipconfig /all & route print & netsh interface ip show dnsservers"),
        ("cmd", "schtasks /query /fo CSV /v"),
    ],
)
def test_read_only_collection_is_automatic(shell_type, command_text):
    assessment = assess_windows_command(command_text, shell_type)

    assert assessment.risk_tier is ActionRiskTier.AUTO_COLLECT
    assert assessment.automatic_allowed is True
    assert assessment.risk_categories == ()
    assert (
        requires_action_approval(
            ActionPolicyProfile.COMMERCIAL_5A,
            assessment,
        )
        is False
    )


def test_every_quick_triage_command_is_versioned_vetted_collection():
    for step in WINDOWS_QUICK_TRIAGE_STEPS:
        assessment = assess_windows_command(step.command_text, step.shell_type)
        assert assessment.risk_tier is ActionRiskTier.AUTO_COLLECT
        assert assessment.vetted_collection_id.startswith("quick_triage.")
        assert assessment.classifier_rule == "vetted_collection_digest"
        assert assessment.command_sha256

    assert len(VETTED_COLLECTION_DIGESTS) == (
        len(WINDOWS_QUICK_TRIAGE_STEPS)
        + len(WINDOWS_HOST_COLLECTOR_PROFILES)
        + len(WINDOWS_PERSISTENCE_COLLECTOR_PROFILES)
    )


def test_fixed_evtx_converter_is_versioned_vetted_collection():
    actual = verify_vetted_internal_collection(
        EVTX_CONVERTER_NAME,
        EVTX_CONVERSION_SCRIPT,
    )

    assert actual == VETTED_INTERNAL_COLLECTION_DIGESTS[EVTX_CONVERTER_NAME]
    with pytest.raises(VettedCollectionIntegrityError, match="does not match"):
        verify_vetted_internal_collection(
            EVTX_CONVERTER_NAME,
            f"{EVTX_CONVERSION_SCRIPT}\n# drift",
        )
    with pytest.raises(VettedCollectionIntegrityError, match="not authorized"):
        verify_vetted_internal_collection(
            "unreviewed_converter_v1",
            EVTX_CONVERSION_SCRIPT,
        )


@pytest.mark.parametrize(
    ("command_text", "category"),
    [
        ("Stop-Process -Id 1234", ActionRiskCategory.PROCESS_TERMINATION),
        ("taskkill /PID 1234 /F", ActionRiskCategory.PROCESS_TERMINATION),
        (
            "Invoke-Command -ComputerName HOST-B -ScriptBlock { Get-Process }",
            ActionRiskCategory.LATERAL_MOVEMENT,
        ),
        ("Disable-NetAdapter -Name Ethernet", ActionRiskCategory.HOST_ISOLATION),
        ("Remove-Item C:\\temp\\x -Recurse", ActionRiskCategory.DESTRUCTIVE_WRITE),
        ("shutdown /s /t 0", ActionRiskCategory.AVAILABILITY_IMPACT),
        (
            "Set-MpPreference -DisableRealtimeMonitoring $true",
            ActionRiskCategory.SECURITY_CONTROL_CHANGE,
        ),
        (
            "cmdkey /add:HOST-B /user:example /pass:placeholder",
            ActionRiskCategory.CREDENTIAL_USE,
        ),
    ],
)
def test_critical_categories_require_itemized_approval(command_text, category):
    assessment = assess_windows_command(command_text)

    assert assessment.risk_tier is ActionRiskTier.CRITICAL
    assert category in assessment.risk_categories
    assert assessment.automatic_allowed is False
    assert requires_action_approval(ActionPolicyProfile.COMMERCIAL_5A, assessment)
    assert not requires_action_approval(
        ActionPolicyProfile.PROTOTYPE_FULL_ACCESS,
        assessment,
    )


@pytest.mark.parametrize(
    "command_text",
    [
        "Get-Content .\\payload.ps1 | iex",
        "Get-Process | Out-File .\\processes.txt",
        "powershell -EncodedCommand ZgBvAG8A",
        "$x = Get-Process",
        "custom-security-tool --scan",
        "Get-Process; Write-Output done",
        "Invoke-WebRequest https://example.invalid/",
    ],
)
def test_dynamic_write_and_unknown_commands_fail_closed(command_text):
    assessment = assess_windows_command(command_text)

    assert assessment.risk_tier is ActionRiskTier.STATE_CHANGE
    assert assessment.risk_categories == (
        ActionRiskCategory.UNCLASSIFIED_MUTATION,
    )
    assert requires_action_approval(ActionPolicyProfile.COMMERCIAL_5A, assessment)


def test_critical_marker_wins_inside_apparently_read_only_pipeline():
    assessment = assess_windows_command(
        "Get-Process | Where-Object Id -eq 1234 | Stop-Process"
    )

    assert assessment.risk_tier is ActionRiskTier.CRITICAL
    assert ActionRiskCategory.PROCESS_TERMINATION in assessment.risk_categories


def test_backend_process_creation_inventory_is_closed():
    expected = {
        "services/agent_runtime_process.py": {"asyncio.create_subprocess_exec"},
        "services/command_executor.py": {"subprocess.run"},
        "services/command_process.py": {"subprocess.Popen"},
        "services/evtx_events.py": {"subprocess.run"},
        "services/bounded_process.py": {"subprocess.Popen"},
    }
    observed: dict[str, set[str]] = {}
    app_root = ROOT / "backend" / "app"
    for path in app_root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            call_name = _call_name(node.func)
            if call_name not in {
                "asyncio.create_subprocess_exec",
                "asyncio.create_subprocess_shell",
                "os.system",
                "subprocess.Popen",
                "subprocess.call",
                "subprocess.check_call",
                "subprocess.check_output",
                "subprocess.run",
            }:
                continue
            rel = path.relative_to(app_root).as_posix()
            observed.setdefault(rel, set()).add(call_name)

    assert observed == expected


def _call_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""
