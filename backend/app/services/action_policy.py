from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from app.core.config import (
    ACTION_POLICY_VERSION,
    ActionPolicyProfile,
)
from app.services.windows_host_collection_profile import (
    WINDOWS_HOST_COLLECTOR_PROFILES,
)
from app.services.windows_persistence_collection_profile import (
    WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
)


class ActionRiskTier(StrEnum):
    AUTO_COLLECT = "auto_collect"
    STATE_CHANGE = "state_change"
    CRITICAL = "critical"


class ActionRiskCategory(StrEnum):
    CREDENTIAL_USE = "credential_use"
    LATERAL_MOVEMENT = "lateral_movement"
    HOST_ISOLATION = "host_isolation"
    PROCESS_TERMINATION = "process_termination"
    DESTRUCTIVE_WRITE = "destructive_write"
    AVAILABILITY_IMPACT = "availability_impact"
    SECURITY_CONTROL_CHANGE = "security_control_change"
    UNCLASSIFIED_MUTATION = "unclassified_mutation"


@dataclass(frozen=True, slots=True)
class ActionRiskAssessment:
    policy_version: str
    risk_tier: ActionRiskTier
    risk_categories: tuple[ActionRiskCategory, ...]
    automatic_allowed: bool
    classifier_rule: str
    risk_summary: str
    command_sha256: str
    vetted_collection_id: str = ""

    def model_dump(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["risk_tier"] = self.risk_tier.value
        payload["risk_categories"] = [
            item.value for item in self.risk_categories
        ]
        return payload


_CRITICAL_PATTERNS: tuple[tuple[ActionRiskCategory, re.Pattern[str]], ...] = (
    (
        ActionRiskCategory.CREDENTIAL_USE,
        re.compile(
            r"(?is)(?:\bcmdkey(?:\.exe)?\b|\brunas(?:\.exe)?\b|"
            r"\s-credential\b|\bpscredential\b|"
            r"\bnet(?:\.exe)?\s+use\b.*?/user:)"
        ),
    ),
    (
        ActionRiskCategory.LATERAL_MOVEMENT,
        re.compile(
            r"(?is)(?:\binvoke-command\b|\benter-pssession\b|"
            r"\bnew-pssession\b|\bwinrs(?:\.exe)?\b|\bpsexec(?:64)?(?:\.exe)?\b|"
            r"\bsc(?:\.exe)?\s+\\\\|\bschtasks(?:\.exe)?\b.*?\s/s\s+)"
        ),
    ),
    (
        ActionRiskCategory.HOST_ISOLATION,
        re.compile(
            r"(?is)(?:\bdisable-netadapter\b|\benable-netadapter\b|"
            r"\b(?:new|set|remove)-netfirewallrule\b|"
            r"\bnetsh(?:\.exe)?\s+advfirewall\b|"
            r"\bnetsh(?:\.exe)?\s+interface\b.*?\b(?:set|delete|add)\b)"
        ),
    ),
    (
        ActionRiskCategory.PROCESS_TERMINATION,
        re.compile(
            r"(?is)(?:\bstop-process\b|\btaskkill(?:\.exe)?\b|"
            r"\bwmic(?:\.exe)?\b.*?\bprocess\b.*?\bcall\s+terminate\b)"
        ),
    ),
    (
        ActionRiskCategory.DESTRUCTIVE_WRITE,
        re.compile(
            r"(?is)(?:\bremove-item\b|\bclear-content\b|"
            r"(?:^|[;&|\s])(?:del|erase|rmdir|rd|format)(?:\.exe)?(?:\s|$)|"
            r"\bdiskpart(?:\.exe)?\b|\bcipher(?:\.exe)?\s+/w\b|"
            r"\breg(?:\.exe)?\s+(?:delete|restore|load|unload)\b)"
        ),
    ),
    (
        ActionRiskCategory.AVAILABILITY_IMPACT,
        re.compile(
            r"(?is)(?:\bshutdown(?:\.exe)?\b|\brestart-computer\b|"
            r"\bstop-computer\b|\bstop-service\b|\bset-service\b|"
            r"\bsc(?:\.exe)?\s+(?:stop|config|delete)\b)"
        ),
    ),
    (
        ActionRiskCategory.SECURITY_CONTROL_CHANGE,
        re.compile(
            r"(?is)(?:\b(?:set|add|remove)-mppreference\b|"
            r"\bset-netfirewallprofile\b|\bwevtutil(?:\.exe)?\s+cl\b|"
            r"\bset-executionpolicy\b|\bdisable-windowsoptionalfeature\b)"
        ),
    ),
)

_MUTATING_POWERSHELL_VERB = re.compile(
    r"(?i)(?:^|[|;\r\n]\s*)"
    r"(?:set|new|remove|add|clear|enable|disable|start|stop|restart|"
    r"register|unregister|install|uninstall|mount|dismount|rename|move|"
    r"copy|write|export|import)-[a-z0-9]"
)
_MUTATING_CMD = re.compile(
    r"(?is)(?:^|[&|;\r\n]\s*)"
    r"(?:copy|move|del|erase|md|mkdir|rd|rmdir|ren|rename|attrib|icacls|"
    r"takeown)(?:\.exe)?(?:\s|$)|"
    r"\breg(?:\.exe)?\s+(?:add|delete|import|restore|load|unload)\b|"
    r"\bschtasks(?:\.exe)?\s+/(?:create|change|delete|run|end)\b|"
    r"\broute(?:\.exe)?\s+(?:add|delete|change)\b|"
    r"\bipconfig(?:\.exe)?\s+/(?:release|renew|flushdns|registerdns)\b"
)
_DYNAMIC_OR_WRITE_MARKERS = re.compile(
    r"(?is)(?:"
    r"\binvoke-expression\b|\biex\b|\s-encodedcommand\b|"
    r"\bout-file\b|\bset-content\b|\badd-content\b|\bclear-content\b|"
    r"\bstart-process\b|\binvoke-webrequest\b|"
    r"\bcurl(?:\.exe)?\b|\bwget(?:\.exe)?\b|"
    r"\$\(|`|>>|(?<![|])>(?![|])|&&|\|\||"
    r"(?:^|[|;\r\n]\s*)\$[a-z_][a-z0-9_:]*\s*=)"
)

_SAFE_POWERSHELL_EXACT = frozenset(
    {
        "compare-object",
        "convertto-csv",
        "convertto-json",
        "format-list",
        "format-table",
        "format-wide",
        "group-object",
        "measure-object",
        "out-string",
        "select-object",
        "sort-object",
        "where-object",
        "write-host",
        "write-output",
    }
)
_SAFE_POWERSHELL_PREFIXES = ("get-", "test-")


_VETTED_COLLECTIONS: tuple[tuple[str, str, str], ...] = (
    (
        "quick_triage.host_info.v1",
        "cmd",
        "hostname & ver & whoami /all & systeminfo",
    ),
    (
        "quick_triage.network_config.v1",
        "cmd",
        "ipconfig /all & route print & netsh interface ip show dnsservers",
    ),
    (
        "quick_triage.tcp_connections.v1",
        "powershell",
        "Get-NetTCPConnection | "
        "Select-Object LocalAddress,LocalPort,RemoteAddress,RemotePort,State,OwningProcess | "
        "ConvertTo-Json -Depth 3",
    ),
    ("quick_triage.listening_ports.v1", "cmd", "netstat -ano"),
    (
        "quick_triage.processes.v1",
        "powershell",
        "Get-CimInstance Win32_Process | "
        "Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine | "
        "ConvertTo-Json -Depth 4",
    ),
    (
        "quick_triage.services.v1",
        "powershell",
        "Get-CimInstance Win32_Service | "
        "Select-Object Name,DisplayName,State,StartMode,PathName,StartName | "
        "ConvertTo-Json -Depth 4",
    ),
    (
        "quick_triage.startup_commands.v1",
        "powershell",
        "Get-CimInstance Win32_StartupCommand | "
        "Select-Object Name,Command,Location,User | ConvertTo-Json -Depth 4",
    ),
    (
        "quick_triage.run_keys.v1",
        "cmd",
        'reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /s & '
        'reg query "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /s & '
        'reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /s & '
        'reg query "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /s',
    ),
    (
        "quick_triage.scheduled_tasks.v1",
        "cmd",
        "schtasks /query /fo CSV /v",
    ),
    (
        "quick_triage.security_log_summary.v1",
        "powershell",
        "Get-WinEvent -FilterHashtable @{LogName='Security'} -MaxEvents 80 | "
        "Select-Object TimeCreated,Id,ProviderName,LevelDisplayName,Message | "
        "ConvertTo-Json -Depth 4",
    ),
) + tuple(
    (
        profile.collection_id,
        "powershell",
        profile.command_text,
    )
    for profile in WINDOWS_HOST_COLLECTOR_PROFILES
) + tuple(
    (
        profile.collection_id,
        "powershell",
        profile.command_text,
    )
    for profile in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
)


def _vetted_key(shell_type: str, command_text: str) -> str:
    return hashlib.sha256(
        f"{shell_type.lower()}\0{command_text}".encode("utf-8")
    ).hexdigest()


VETTED_COLLECTION_DIGESTS = {
    _vetted_key(shell_type, command_text): collection_id
    for collection_id, shell_type, command_text in _VETTED_COLLECTIONS
}

VETTED_INTERNAL_COLLECTION_DIGESTS = {
    "windows_evtx_get_winevent_v2": (
        "21ced9a6e7ed2ef973b636e48248f07f034c0ccf00ebf42e6fd8886247ce5bed"
    ),
}


class VettedCollectionIntegrityError(RuntimeError):
    """A fixed internal collector no longer matches its reviewed payload."""


def verify_vetted_internal_collection(
    collection_id: str,
    payload: str | bytes,
) -> str:
    expected = VETTED_INTERNAL_COLLECTION_DIGESTS.get(collection_id)
    if expected is None:
        raise VettedCollectionIntegrityError(
            "Internal collection is not authorized by the current Action Policy."
        )
    payload_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
    actual = hashlib.sha256(payload_bytes).hexdigest()
    if not hmac.compare_digest(actual, expected):
        raise VettedCollectionIntegrityError(
            "Internal collection payload does not match its reviewed Action Policy digest."
        )
    return actual


def assess_windows_command(
    command_text: str,
    shell_type: str = "powershell",
) -> ActionRiskAssessment:
    if not isinstance(command_text, str) or not command_text.strip():
        raise ValueError("command_text must be a non-empty string.")
    normalized_shell = shell_type.lower()
    if normalized_shell not in {"powershell", "cmd"}:
        raise ValueError("shell_type must be powershell or cmd.")

    command_sha256 = hashlib.sha256(command_text.encode("utf-8")).hexdigest()
    critical_categories = tuple(
        category
        for category, pattern in _CRITICAL_PATTERNS
        if pattern.search(command_text)
    )
    if critical_categories:
        return _assessment(
            ActionRiskTier.CRITICAL,
            critical_categories,
            "critical_marker",
            "Command matches one or more high-risk 5A categories.",
            command_sha256,
        )

    vetted_id = VETTED_COLLECTION_DIGESTS.get(
        _vetted_key(normalized_shell, command_text)
    )
    if vetted_id:
        return _assessment(
            ActionRiskTier.AUTO_COLLECT,
            (),
            "vetted_collection_digest",
            "Versioned built-in collection command is eligible for automatic execution.",
            command_sha256,
            vetted_collection_id=vetted_id,
        )

    if (
        _DYNAMIC_OR_WRITE_MARKERS.search(command_text)
        or _MUTATING_POWERSHELL_VERB.search(command_text)
        or _MUTATING_CMD.search(command_text)
    ):
        return _state_change(
            command_sha256,
            "mutation_or_dynamic_marker",
            "Command contains mutation, dynamic execution, network, or write markers.",
        )

    automatic_allowed = (
        _is_safe_powershell(command_text)
        if normalized_shell == "powershell"
        else _is_safe_cmd(command_text)
    )
    if automatic_allowed:
        return _assessment(
            ActionRiskTier.AUTO_COLLECT,
            (),
            "read_only_grammar",
            "Every command segment is in the bounded read-only collection grammar.",
            command_sha256,
        )
    return _state_change(
        command_sha256,
        "unknown_command_semantics",
        "Command semantics are not proven read-only and require explicit approval.",
    )


def requires_action_approval(
    profile: ActionPolicyProfile,
    assessment: ActionRiskAssessment,
) -> bool:
    return (
        profile is ActionPolicyProfile.COMMERCIAL_5A
        and assessment.risk_tier is not ActionRiskTier.AUTO_COLLECT
    )


def _assessment(
    tier: ActionRiskTier,
    categories: tuple[ActionRiskCategory, ...],
    rule: str,
    summary: str,
    command_sha256: str,
    *,
    vetted_collection_id: str = "",
) -> ActionRiskAssessment:
    return ActionRiskAssessment(
        policy_version=ACTION_POLICY_VERSION,
        risk_tier=tier,
        risk_categories=tuple(dict.fromkeys(categories)),
        automatic_allowed=tier is ActionRiskTier.AUTO_COLLECT,
        classifier_rule=rule,
        risk_summary=summary,
        command_sha256=command_sha256,
        vetted_collection_id=vetted_collection_id,
    )


def _state_change(
    command_sha256: str,
    rule: str,
    summary: str,
) -> ActionRiskAssessment:
    return _assessment(
        ActionRiskTier.STATE_CHANGE,
        (ActionRiskCategory.UNCLASSIFIED_MUTATION,),
        rule,
        summary,
        command_sha256,
    )


def _is_safe_powershell(command_text: str) -> bool:
    if any(marker in command_text for marker in (";", "\r", "\n", "&")):
        return False
    segments = [segment.strip() for segment in command_text.split("|")]
    if not segments or any(not segment for segment in segments):
        return False
    return all(_safe_powershell_segment(segment) for segment in segments)


def _safe_powershell_segment(segment: str) -> bool:
    match = re.match(r"(?i)^([a-z][a-z0-9-]*)\b", segment)
    if match is None:
        return False
    command = match.group(1).lower()
    return command in _SAFE_POWERSHELL_EXACT or command.startswith(
        _SAFE_POWERSHELL_PREFIXES
    )


def _is_safe_cmd(command_text: str) -> bool:
    if any(marker in command_text for marker in (";", "\r", "\n", "|")):
        return False
    if "&&" in command_text or "||" in command_text:
        return False
    segments = [segment.strip() for segment in command_text.split("&")]
    if not segments or any(not segment for segment in segments):
        return False
    return all(_safe_cmd_segment(segment) for segment in segments)


def _safe_cmd_segment(segment: str) -> bool:
    lowered = segment.lower().strip()
    match = re.match(r'^"?([a-z0-9_.-]+)"?(?:\s|$)', lowered)
    if match is None:
        return False
    executable = match.group(1).removesuffix(".exe")
    arguments = lowered[match.end() :].strip()

    if executable in {
        "hostname",
        "ver",
        "whoami",
        "systeminfo",
        "netstat",
        "tasklist",
        "driverquery",
        "dir",
        "tree",
    }:
        return True
    if executable == "ipconfig":
        return not re.search(
            r"(?i)/(?:release|renew|flushdns|registerdns)\b",
            arguments,
        )
    if executable == "route":
        return arguments == "print" or arguments.startswith("print ")
    if executable == "arp":
        return arguments == "-a" or arguments.startswith("-a ")
    if executable == "reg":
        return arguments == "query" or arguments.startswith("query ")
    if executable == "schtasks":
        return arguments == "/query" or arguments.startswith("/query ")
    if executable == "sc":
        return any(
            arguments == verb or arguments.startswith(f"{verb} ")
            for verb in ("query", "queryex", "qc", "qdescription")
        )
    if executable == "netsh":
        return bool(re.search(r"(?i)(?:^|\s)show(?:\s|$)", arguments))
    if executable == "wevtutil":
        return any(
            arguments == verb or arguments.startswith(f"{verb} ")
            for verb in ("qe", "gl", "el", "gli")
        )
    return False


__all__ = [
    "ActionRiskAssessment",
    "ActionRiskCategory",
    "ActionRiskTier",
    "VETTED_COLLECTION_DIGESTS",
    "VETTED_INTERNAL_COLLECTION_DIGESTS",
    "VettedCollectionIntegrityError",
    "assess_windows_command",
    "requires_action_approval",
    "verify_vetted_internal_collection",
]
