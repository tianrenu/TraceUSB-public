from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
from ipaddress import IPv4Address, ip_address, ip_network
from itertools import islice
from pathlib import Path
from threading import Event
from typing import Annotated, Any, Callable, Literal, TypeAlias
from unicodedata import category as unicode_category
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.core.config import get_minimax_api_key_values
from app.domain.investigation_runs import (
    ArtifactRef,
    SideEffects,
    ToolCallStatus,
    ToolCategory,
    ToolManifest,
    ToolOutcome,
    runtime_command_id,
)
from app.domain.investigation_claims import ClaimProposal
from app.domain.field_actions import FieldActionMetadata
from app.services.case_status import build_case_status
from app.services.case_read import list_audit_events, list_evidence
from app.services.case_dossier import build_case_dossier_v2
from app.services.cases import safe_case_dir
from app.services.action_approvals import (
    ActionApprovalBusy,
    ActionApprovalConflict,
    ActionApprovalOrphaned,
    ActionApprovalOutcomeUnknown,
    ActionApprovalValidationError,
)
from app.services.command_executor import (
    CommandActionApprovalRequired,
    CommandExecutionUncertain,
    CommandPolicyContext,
    CommandPolicyContextInvalid,
    CommandPolicyExecutionUnknown,
    execute_command,
)
from app.services.command_output_preview import (
    build_command_output_preview,
    redact_system_secrets,
)
from app.services.cloud_evidence_egress import (
    CLOUD_EVIDENCE_TOOL_NAME,
    CloudEvidenceEgressError,
    CloudEvidenceEgressService,
    MAX_EXCERPT_BYTES,
)
from app.services.evidence_search import search_evidence
from app.services.evidence_gate import EvidenceGate
from app.services.dns_log_analysis import (
    DNS_LOG_SOURCE_TYPE,
    MAX_EVIDENCE_IDS as MAX_DNS_LOG_EVIDENCE_IDS,
    MAX_QUERY_HINTS as MAX_DNS_LOG_QUERY_HINTS,
    DnsLogAnalysisError,
    DnsLogAnalysisNotFound,
    analyze_dns_logs_scoped,
    canonical_dns_domain,
    canonical_dns_ipv4,
)
from app.services.file_sample_analysis import (
    FILE_SAMPLE_ANALYSIS_SCHEMA,
    FILE_SAMPLE_SOURCE_TYPE,
    FileSampleAnalysisError,
    FileSampleAnalysisNotFound,
    analyze_file_sample_scoped,
)
from app.services.image_ocr_analysis import (
    IMAGE_FILE_SOURCE_TYPE,
    ImageOcrAnalysisError,
    ImageOcrEvidenceInvalid,
    analyze_image_ocr_scoped,
)
from app.services.image_ocr_profile import (
    IMAGE_OCR_ANALYSIS_SCHEMA,
    IMAGE_OCR_TOOL_NAME,
)
from app.services.registry_hive_analysis import (
    RegistryHiveAnalysisError,
    RegistryHiveEvidenceInvalid,
    analyze_registry_hive_scoped,
    canonical_registry_key_paths,
)
from app.services.registry_hive_profile import (
    REGISTRY_HIVE_ANALYSIS_SCHEMA,
    REGISTRY_HIVE_ENGINE_COMMIT,
    REGISTRY_HIVE_HELPER_SHA256,
    REGISTRY_HIVE_MAX_KEYS,
    REGISTRY_HIVE_SOURCE_TYPE,
    REGISTRY_HIVE_TOOL_NAME,
)
from app.services.registry_toolpack import (
    RegistryToolPackIntegrityError,
    RegistryToolPackPlatformUnsupported,
    RegistryToolPackUnavailable,
)
from app.services.yara_ruleset_pack import (
    YaraRulesetPackError,
    YaraRulesetPolicyRejected,
)
from app.services.yara_x_analysis import (
    YaraXAnalysisError,
    YaraXEvidenceInvalid,
    analyze_yara_x_scoped,
    canonical_yara_x_evidence_ids,
)
from app.services.yara_x_profile import (
    YARA_RULESET_SOURCE_TYPE,
    YARA_X_SAMPLE_SOURCE_TYPE,
    YARA_X_SCAN_SCHEMA,
    YARA_X_TOOL_NAME,
)
from app.services.yara_x_toolpack import (
    YaraXToolPackIntegrityError,
    YaraXToolPackPlatformUnsupported,
    YaraXToolPackUnavailable,
)
from app.services.safe_archive_inventory import (
    ARCHIVE_FILE_SOURCE_TYPE,
    SAFE_ARCHIVE_SCHEMA_VERSION,
    SAFE_ARCHIVE_TOOL_NAME,
    SafeArchiveInventoryError,
    analyze_safe_archive_inventory_scoped,
)
from app.services.evidence_bundle import (
    EvidenceBundleHygieneError,
    EvidenceBundleLimitError,
    save_case_evidence_bundle,
)
from app.services.evtx_events import (
    EVTX_CONVERTER_NAME,
    EvtxConverterRunner,
    parse_evtx_event_evidence,
)
from app.services.ioc_promotion import IOC_CANDIDATE_TYPES
from app.services.log_import import ALLOWED_SOURCE_TYPES
from app.services.investigation_review import save_investigation_review_artifact
from app.services.investigation_claims import InvestigationClaimService
from app.services.notebook import build_case_notebook
from app.services.nat_trace import NatTraceNotFound, NatTraceOptions, run_nat_trace
from app.services.triage_correlation import (
    RUNTIME_TRIAGE_SOURCE_TYPES,
    TriageCorrelationNotFound,
    correlate_triage_scoped,
)
from app.services.pcap_analysis import (
    MAX_EVIDENCE as MAX_PCAP_EVIDENCE_IDS,
    MAX_FILTERS as MAX_PCAP_FILTERS,
    PCAP_SOURCE_TYPE,
    PcapAnalysisNotFound,
    PcapFormatError,
    analyze_pcap_scoped,
)
from app.services.pcap_protocol_analysis import (
    PCAP_PROTOCOL_MAX_HINTS,
    PCAP_PROTOCOL_MAX_PACKET_INDEX,
    PCAP_PROTOCOL_MAX_PACKET_START,
    PCAP_PROTOCOL_PAGE_SIZE,
    PCAP_PROTOCOL_SCHEMA_VERSION,
    PCAP_PROTOCOL_SENTINEL_PACKET_INDEX,
    PCAP_PROTOCOL_SOURCE_TYPE,
    PcapProtocolAnalysisError,
    PcapProtocolEvidenceInvalid,
    analyze_pcap_protocol_scoped,
    canonical_domain_hints_tuple,
    canonical_ip_hints_tuple,
    canonical_port_hints_tuple,
    validate_packet_start,
)
from app.services.tshark_toolpack import (
    TSHARK_TOOLPACK_VERSION,
    TsharkToolPackIntegrityError,
    TsharkToolPackPlatformUnsupported,
    TsharkToolPackUnavailable,
)
from app.services.linux_triage_analysis import (
    LINUX_TRIAGE_SOURCE_TYPES,
    MAX_RUNTIME_EVIDENCE as MAX_LINUX_TRIAGE_EVIDENCE_IDS,
    LinuxTriageAnalysisNotFound,
    analyze_linux_triage_scoped,
)
from app.services.persistence_analysis import (
    MAX_RUNTIME_EVIDENCE as MAX_PERSISTENCE_EVIDENCE_IDS,
    MAX_RUNTIME_INDICATORS as MAX_PERSISTENCE_INDICATORS,
    PERSISTENCE_SOURCE_TYPES,
    PersistenceAnalysisNotFound,
    analyze_persistence_scoped,
    canonical_persistence_indicator_value,
)
from app.services.web_log_analysis import (
    MAX_RUNTIME_EVIDENCE as MAX_WEB_LOG_EVIDENCE_IDS,
    WEB_LOG_SOURCE_TYPES,
    WebLogAnalysisNotFound,
    analyze_web_logs_scoped,
)
from app.services.windows_events import (
    ABSOLUTE_MAX_EVENTS,
    DEFAULT_MAX_EVENTS,
    MAX_RUNTIME_EVIDENCE as MAX_WINDOWS_EVENT_EVIDENCE_IDS,
    MAX_RUNTIME_EVENT_ID_HINTS as MAX_WINDOWS_EVENT_ID_HINTS,
    WINDOWS_EVENT_SOURCE_TYPE,
    WINDOWS_EVENT_PARSER_NAME,
    WindowsEventEvidenceNotFound,
    WindowsEventParseError,
    analyze_windows_events_scoped,
)
from app.services.windows_authenticode_analysis import (
    WindowsAuthenticodeAnalysisError,
    WindowsAuthenticodeEvidenceInvalid,
    analyze_windows_authenticode_scoped,
)
from app.services.windows_authenticode_profile import (
    WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
    WINDOWS_AUTHENTICODE_TOOL_NAME,
)
from app.services.windows_host_collection import (
    WindowsHostCollectionError,
    WindowsHostCollectionOutcomeUnknown,
    collect_windows_host,
)
from app.services.windows_host_collection_profile import (
    WINDOWS_HOST_COLLECTION_SCHEMA,
    WINDOWS_HOST_COLLECTION_TOOL_NAME,
)
from app.services.windows_persistence_collection import (
    WindowsPersistenceCollectionError,
    WindowsPersistenceCollectionOutcomeUnknown,
    collect_windows_persistence,
)
from app.services.windows_persistence_collection_profile import (
    WINDOWS_PERSISTENCE_COLLECTION_SCHEMA,
    WINDOWS_PERSISTENCE_COLLECTION_TOOL_NAME,
)
from app.services.reports import (
    save_final_report_draft_artifact,
    save_final_report_draft_docx_artifact,
    save_final_report_draft_pdf_artifact,
)
from app.services.request_pack import save_customer_request_pack_artifact
from app.services.runtime_tasks import (
    RuntimeTaskConflict,
    RuntimeTaskService,
    RuntimeTaskValidationError,
)
from app.services.runtime_timeline import (
    TIMELINE_READ_MAX_EVENTS,
    TIMELINE_READ_MAX_EVIDENCE_IDS,
    read_evidence_timeline,
)
from app.services.runtime_traceability import (
    TRACEABILITY_READ_MAX_EVIDENCE_IDS,
    TRACEABILITY_READ_MAX_RELATIONS,
    read_evidence_traceability,
)
from app.services.timeline import ALLOWED_SOURCE_TYPES as TIMELINE_SOURCE_TYPES
from app.services.runtime_attachments import (
    MAX_BATCH_ATTACHMENTS,
    RUNTIME_ATTACHMENT_BATCH_IMPORT,
    RuntimeAttachmentConflict,
    RuntimeAttachmentService,
    RuntimeAttachmentValidationError,
)
from app.services.runtime_graph import (
    RuntimeGraphConflict,
    RuntimeGraphHypothesisService,
    RuntimeGraphValidationError,
)
from app.services.runtime_ioc_promotion import (
    RuntimeIocPromotionConflict,
    RuntimeIocPromotionService,
    RuntimeIocPromotionValidationError,
)
from app.services.runtime_confirmations import (
    CONFIRMATION_REQUEST_TOOL,
    CONFIRMATION_STATUS_READ_TOOL,
    MAX_CONFIRMATION_EVIDENCE_IDS,
    RuntimeConfirmationConflict,
    RuntimeConfirmationService,
    RuntimeConfirmationValidationError,
)


DURABLE_TOOL_VERSION = "1.0.0"
MAX_COLLECTOR_DEPTH = 64
MAX_COLLECTOR_NODES = 10_000
MAX_COLLECTED_REFS = 100
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024
MAX_ARTIFACT_TOTAL_BYTES = 128 * 1024 * 1024
RUNTIME_BUNDLE_MAX_COPIED_BYTES = 48 * 1024 * 1024
RUNTIME_BUNDLE_MAX_ITEM_COUNT = 1_000
RUNTIME_BUNDLE_MAX_MANIFEST_BYTES = 8 * 1024 * 1024
WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS = 180
MODEL_SEARCH_MAX_RESULTS = 8
MODEL_SEARCH_MAX_SNIPPETS = 2
MODEL_SEARCH_MAX_SNIPPET_CHARS = 500
MODEL_NOTEBOOK_MAX_ITEMS = 5
MODEL_DETAIL_TEXT_CHARS = 1_000
MODEL_NAT_TRACE_MAX_MATCHES = 8
MODEL_NAT_TRACE_MAX_BLOCKERS = 20
MODEL_NAT_TRACE_MAX_EVIDENCE_IDS = 20
MODEL_TRIAGE_CORRELATION_MAX_MATCHES = 8
MODEL_TRIAGE_CORRELATION_MAX_BLOCKERS = 20
MODEL_TRIAGE_CORRELATION_MAX_EVIDENCE_IDS = 20
MODEL_TRIAGE_CORRELATION_MAX_IOCS = 20
MODEL_PCAP_MAX_EVIDENCE_IDS = MAX_PCAP_EVIDENCE_IDS
MODEL_PCAP_MAX_FILTERS = MAX_PCAP_FILTERS
MODEL_DNS_LOG_MAX_EVIDENCE_IDS = MAX_DNS_LOG_EVIDENCE_IDS
MODEL_DNS_LOG_MAX_QUERY_HINTS = MAX_DNS_LOG_QUERY_HINTS
MODEL_WEB_LOG_MAX_EVIDENCE_IDS = MAX_WEB_LOG_EVIDENCE_IDS
MODEL_WEB_LOG_MAX_FINDINGS = 16
MODEL_WEB_LOG_MAX_CORRELATIONS = 8
MODEL_WEB_LOG_MAX_EVENT_ANCHORS = 20
MODEL_WEB_LOG_MAX_WARNINGS = 25
MODEL_LINUX_TRIAGE_MAX_EVIDENCE_IDS = MAX_LINUX_TRIAGE_EVIDENCE_IDS
MODEL_LINUX_TRIAGE_MAX_FINDINGS = 24
MODEL_LINUX_TRIAGE_MAX_HYPOTHESES = 24
MODEL_LINUX_TRIAGE_MAX_EVENT_ANCHORS = 20
MODEL_LINUX_TRIAGE_MAX_WARNINGS = 25
MODEL_PERSISTENCE_MAX_EVIDENCE_IDS = MAX_PERSISTENCE_EVIDENCE_IDS
MODEL_PERSISTENCE_MAX_INDICATORS = MAX_PERSISTENCE_INDICATORS
MODEL_PERSISTENCE_MAX_MATCHES = 16
MODEL_PERSISTENCE_MAX_HYPOTHESES = 24
MODEL_PERSISTENCE_MAX_BLOCKERS = 20
MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS = MAX_WINDOWS_EVENT_EVIDENCE_IDS
MODEL_WINDOWS_EVENT_MAX_ID_HINTS = MAX_WINDOWS_EVENT_ID_HINTS
MODEL_WINDOWS_EVENT_MAX_QUERY_MATCHES = 32
MODEL_WINDOWS_EVENT_MAX_SECURITY_OBSERVATIONS = 64
MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS = 64
MODEL_WINDOWS_EVENT_MAX_BLOCKERS = 20
_RUNTIME_AUTHENTICATION_FAILURE_BURST_SCHEMA = (
    "traceusb.windows_authentication_failure_bursts.v1"
)
_RUNTIME_AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS = 300
_RUNTIME_AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT = 3
_RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES = 32
_RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS = 16
_RUNTIME_AUTHENTICATION_TRANSITION_SCHEMA = (
    "traceusb.windows_authentication_failure_then_success_candidates.v1"
)
_RUNTIME_AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS = 300
_RUNTIME_AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT = 3
_RUNTIME_AUTHENTICATION_TRANSITION_MAX_CANDIDATES = 32
_RUNTIME_AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS = 16
_WINDOWS_EVENT_AUTHENTICATION_FIELD_ORDER = (
    "target_user",
    "target_domain",
    "logon_type",
    "source_ip",
    "source_port",
    "workstation_name",
    "authentication_package",
    "status",
    "sub_status",
)
_WINDOWS_EVENT_AUTHENTICATION_TEXT_LIMITS = {
    "target_user": 256,
    "target_domain": 256,
    "workstation_name": 256,
    "authentication_package": 128,
}
_WINDOWS_EVENT_LOGON_TYPE_LABELS = {
    2: "interactive",
    3: "network",
    4: "batch",
    5: "service",
    7: "unlock",
    8: "network_cleartext",
    9: "new_credentials",
    10: "remote_interactive",
    11: "cached_interactive",
    12: "cached_remote_interactive",
    13: "cached_unlock",
}
_WINDOWS_EVENT_AUTHENTICATION_STATUS_SEMANTICS = {
    "0xC000005E": "no_logon_servers_available",
    "0xC0000064": "bad_user_account",
    "0xC000006A": "bad_password",
    "0xC000006D": "bad_username_or_authentication_information",
    "0xC000006F": "outside_authorized_hours",
    "0xC0000070": "unauthorized_workstation",
    "0xC0000072": "account_disabled",
    "0xC000015B": "logon_type_not_granted",
    "0xC0000192": "netlogon_not_started",
    "0xC0000193": "account_expired",
    "0xC0000234": "account_locked_out",
    "0xC0000413": "authentication_firewall_blocked",
}
_PERSISTENCE_BLOCKER_SUMMARY = {
    "persistence_parse_failed": (
        "The requested persistence Evidence could not be parsed safely."
    ),
    "empty_persistence_evidence": (
        "The requested persistence Evidence produced no canonical records."
    ),
    "no_indicator_match": (
        "No requested indicator was observed in the parsed persistence scope."
    ),
}
_WINDOWS_EVENT_BLOCKER_SUMMARY = {
    "unsupported_windows_event_format": (
        "Requested Windows Event Evidence was not a supported JSON/CSV text export."
    ),
    "windows_event_parse_failed": (
        "Requested Windows Event Evidence could not be parsed safely."
    ),
    "empty_windows_event_evidence": (
        "Requested Windows Event Evidence produced no canonical event records."
    ),
    "no_event_id_match": (
        "No requested Event ID was observed in the parsed Windows Event scope."
    ),
}
_LINUX_TRIAGE_REASON_BY_KIND = {
    "linux_suspicious_process_path": (
        "suspicious_process_path",
        "Process metadata matched a temporary, shared-memory, hidden, or deleted "
        "path heuristic.",
    ),
    "linux_suspicious_outbound_connection": (
        "external_established_connection",
        "Network metadata contained an established connection to an external IP.",
    ),
    "linux_suspicious_listener": (
        "high_or_suspicious_listener",
        "Network metadata contained a high-port or suspicious-process listener.",
    ),
    "linux_cron_persistence": (
        "suspicious_cron_command",
        "Cron metadata matched a suspicious persistence command heuristic.",
    ),
    "linux_systemd_persistence": (
        "suspicious_systemd_exec",
        "Systemd metadata matched a suspicious persistence command heuristic.",
    ),
    "linux_auth_failure_burst": (
        "ssh_auth_failure_burst",
        "Authentication metadata contained repeated SSH password failures within "
        "the configured time window.",
    ),
}
RUNTIME_NAT_TRACE_SOURCE_TYPES = frozenset(
    {"firewall_log", "router_nat", "dhcp_inventory"}
)


class ToolRegistryError(RuntimeError):
    """Base class for bounded durable Tool Registry failures."""


class ToolNotFound(ToolRegistryError):
    pass


class ToolInputInvalid(ToolRegistryError):
    pass


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(min_length=1, max_length=512)
    source_type: str | None = Field(default=None, max_length=128)
    limit: int = Field(default=10, ge=1, le=50)


class IocCandidatePromoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)
    ioc_type: Literal["ipv4", "domain", "url", "hash", "email"]
    value: str = Field(min_length=1, max_length=2_048)

    @model_validator(mode="after")
    def validate_canonical_candidate(self):
        if self.value != self.value.strip():
            raise ValueError("IOC candidate value must not be padded")
        if self.ioc_type not in IOC_CANDIDATE_TYPES:
            raise ValueError("IOC candidate type is not supported")
        return self


class EvidenceExcerptShareInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    authorization_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^CEA-[0-9a-f]{32}$",
    )
    evidence_id: str = Field(min_length=1, max_length=256)
    data_category: Literal[
        "security_log",
        "network_capture_text",
        "host_triage_text",
        "event_record_text",
        "configuration_text",
        "customer_note",
        "other_text",
    ]
    byte_start: int = Field(ge=0)
    byte_length: int = Field(ge=1, le=MAX_EXCERPT_BYTES)
    purpose: str = Field(min_length=1, max_length=2_000)


class NatTraceAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_NAT_TRACE_MAX_EVIDENCE_IDS,
    )
    foreign_ioc: str | None = Field(default=None, min_length=1, max_length=256)
    public_egress_ip: str | None = Field(default=None, min_length=1, max_length=128)
    router_interface: str | None = Field(default=None, min_length=1, max_length=128)
    time_window_minutes: int = Field(default=5, ge=0, le=1440)

    @model_validator(mode="after")
    def validate_scope_and_hints(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        hints = (
            self.foreign_ioc,
            self.public_egress_ip,
            self.router_interface,
        )
        if any(
            value is not None and (not value.strip() or value != value.strip())
            for value in hints
        ):
            raise ValueError("NAT Trace hints must not be blank or padded")
        if not any(value is not None for value in hints):
            raise ValueError("nat_trace_analyze requires at least one query hint")
        return self


class TriageCorrelationAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_TRIAGE_CORRELATION_MAX_EVIDENCE_IDS,
    )
    ioc_ipv4s: list[str] = Field(
        min_length=1,
        max_length=MODEL_TRIAGE_CORRELATION_MAX_IOCS,
    )

    @model_validator(mode="after")
    def validate_scope_and_iocs(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        if len(self.ioc_ipv4s) != len(set(self.ioc_ipv4s)):
            raise ValueError("ioc_ipv4s must be unique")
        for value in self.ioc_ipv4s:
            if not value or value != value.strip():
                raise ValueError("ioc_ipv4s must not be blank or padded")
            try:
                parsed = IPv4Address(value)
            except ValueError as exc:
                raise ValueError("ioc_ipv4s must contain canonical IPv4 addresses") from exc
            if str(parsed) != value:
                raise ValueError("ioc_ipv4s must contain canonical IPv4 addresses")
        return self


class PcapFilterInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    filter_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$",
    )
    ip_address: str | None = Field(default=None, min_length=1, max_length=128)
    ip_network: str | None = Field(default=None, min_length=1, max_length=160)
    ip_direction: Literal["any", "source", "destination"] = "any"
    src_port: int | None = Field(default=None, ge=0, le=65535)
    dst_port: int | None = Field(default=None, ge=0, le=65535)
    any_port: int | None = Field(default=None, ge=0, le=65535)
    protocol: Literal["tcp", "udp", "icmp", "icmpv6"] | None = None

    @model_validator(mode="after")
    def validate_filter(self):
        if self.ip_address is not None and self.ip_network is not None:
            raise ValueError("ip_address and ip_network are mutually exclusive")
        if self.ip_address is None and self.ip_network is None:
            if self.ip_direction != "any":
                raise ValueError("ip_direction requires an IP selector")
        if self.ip_address is not None:
            try:
                parsed_address = ip_address(self.ip_address)
            except ValueError as exc:
                raise ValueError("ip_address must be a canonical IP address") from exc
            if str(parsed_address) != self.ip_address:
                raise ValueError("ip_address must be canonical")
        if self.ip_network is not None:
            try:
                parsed_network = ip_network(self.ip_network, strict=True)
            except ValueError as exc:
                raise ValueError("ip_network must be a canonical network") from exc
            if str(parsed_network) != self.ip_network:
                raise ValueError("ip_network must be canonical")
        if self.any_port is not None and (
            self.src_port is not None or self.dst_port is not None
        ):
            raise ValueError(
                "any_port cannot be combined with src_port or dst_port"
            )
        if not any(
            value is not None
            for value in (
                self.ip_address,
                self.ip_network,
                self.src_port,
                self.dst_port,
                self.any_port,
                self.protocol,
            )
        ):
            raise ValueError("PCAP filter requires at least one selector")
        return self


class PcapAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_PCAP_MAX_EVIDENCE_IDS,
    )
    filters: list[PcapFilterInput] = Field(
        min_length=1,
        max_length=MODEL_PCAP_MAX_FILTERS,
    )

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        filter_ids = [item.filter_id for item in self.filters]
        if len(filter_ids) != len(set(filter_ids)):
            raise ValueError("filter_id values must be unique")
        return self


class PcapProtocolAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)
    packet_start: int = Field(
        default=1,
        ge=1,
        le=PCAP_PROTOCOL_MAX_PACKET_START,
    )
    ip_hints: list[str] = Field(
        default_factory=list,
        max_length=PCAP_PROTOCOL_MAX_HINTS,
    )
    domain_hints: list[str] = Field(
        default_factory=list,
        max_length=PCAP_PROTOCOL_MAX_HINTS,
    )
    port_hints: list[int] = Field(
        default_factory=list,
        max_length=PCAP_PROTOCOL_MAX_HINTS,
    )

    @model_validator(mode="after")
    def validate_scope_page_and_hints(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        validate_packet_start(self.packet_start)
        canonical_ip_hints_tuple(self.ip_hints)
        canonical_domain_hints_tuple(self.domain_hints)
        canonical_port_hints_tuple(self.port_hints)
        return self


class FileSampleAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_evidence_id(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        return self


class WindowsAuthenticodeAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_evidence_id(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        return self


class ImageOcrAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_evidence_id(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        return self


class RegistryHiveAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)
    key_paths: list[str] = Field(
        min_length=1,
        max_length=REGISTRY_HIVE_MAX_KEYS,
    )

    @model_validator(mode="after")
    def validate_evidence_and_key_scope(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        canonical_registry_key_paths(self.key_paths)
        return self


class YaraXScanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sample_evidence_id: str = Field(min_length=1, max_length=256)
    ruleset_evidence_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_evidence_scope(self):
        canonical_yara_x_evidence_ids(
            self.sample_evidence_id,
            self.ruleset_evidence_id,
        )
        return self


class SafeArchiveInventoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_evidence_id(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        return self


class DnsQueryHintInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    hint_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$",
    )
    kind: Literal["domain", "ipv4"]
    value: str = Field(min_length=1, max_length=253)

    @model_validator(mode="after")
    def validate_canonical_value(self):
        canonical = (
            canonical_dns_domain(self.value)
            if self.kind == "domain"
            else canonical_dns_ipv4(self.value)
        )
        if canonical != self.value:
            raise ValueError("DNS hint value must be canonical")
        return self


class DnsLogAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_DNS_LOG_MAX_EVIDENCE_IDS,
    )
    query_hints: list[DnsQueryHintInput] = Field(
        default_factory=list,
        max_length=MODEL_DNS_LOG_MAX_QUERY_HINTS,
    )

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        hint_ids = [item.hint_id for item in self.query_hints]
        if len(hint_ids) != len(set(hint_ids)):
            raise ValueError("hint_id values must be unique")
        return self


class WebLogAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_WEB_LOG_MAX_EVIDENCE_IDS,
    )
    assume_year: int | None = Field(default=None, ge=1970, le=2100)

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        return self


class LinuxTriageAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_LINUX_TRIAGE_MAX_EVIDENCE_IDS,
    )
    assume_year: int | None = Field(default=None, ge=1970, le=2100)

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        return self


class PersistenceIndicatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    indicator_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$",
    )
    kind: Literal["ipv4", "domain", "process_name", "sha256"]
    value: str = Field(min_length=1, max_length=253)

    @model_validator(mode="after")
    def validate_canonical_value(self):
        if canonical_persistence_indicator_value(self.kind, self.value) != self.value:
            raise ValueError("indicator value must be canonical")
        return self


class PersistenceAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_PERSISTENCE_MAX_EVIDENCE_IDS,
    )
    indicator_hints: list[PersistenceIndicatorInput] = Field(
        default_factory=list,
        max_length=MODEL_PERSISTENCE_MAX_INDICATORS,
    )

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        indicator_ids = [item.indicator_id for item in self.indicator_hints]
        if len(indicator_ids) != len(set(indicator_ids)):
            raise ValueError("indicator_id values must be unique")
        return self


class WindowsEventAnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS,
    )
    event_id_hints: list[
        Annotated[int, Field(strict=True, ge=0, le=65535)]
    ] = Field(
        default_factory=list,
        max_length=MODEL_WINDOWS_EVENT_MAX_ID_HINTS,
    )

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        if len(self.event_id_hints) != len(set(self.event_id_hints)):
            raise ValueError("event_id_hints must be unique")
        return self


class WindowsEvtxParseInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=256)
    max_events: int = Field(
        default=DEFAULT_MAX_EVENTS,
        strict=True,
        ge=1,
        le=ABSOLUTE_MAX_EVENTS,
    )

    @model_validator(mode="after")
    def validate_evidence_id(self):
        if not self.evidence_id.strip() or self.evidence_id != self.evidence_id.strip():
            raise ValueError("evidence_id must be a bounded nonempty string")
        return self


class FinalReportDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    variant: Literal["full", "brief"] = "brief"


def _parse_timeline_input_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("timeline time must be ISO 8601") from exc
    if parsed.tzinfo is None:
        raise ValueError("timeline time must include a timezone")
    return parsed


class TimelineReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=TIMELINE_READ_MAX_EVIDENCE_IDS,
    )
    source_types: list[Literal[*TIMELINE_SOURCE_TYPES]] = Field(
        default_factory=lambda: list(TIMELINE_SOURCE_TYPES),
        min_length=1,
        max_length=len(TIMELINE_SOURCE_TYPES),
    )
    start_time: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        json_schema_extra={"format": "date-time"},
    )
    end_time: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        json_schema_extra={"format": "date-time"},
    )
    order: Literal["asc", "desc"] = "asc"
    limit: int = Field(default=50, ge=1, le=TIMELINE_READ_MAX_EVENTS)

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        if len(self.source_types) != len(set(self.source_types)):
            raise ValueError("source_types must be unique")
        start_time = _parse_timeline_input_time(self.start_time)
        end_time = _parse_timeline_input_time(self.end_time)
        if (
            start_time is not None
            and end_time is not None
            and start_time > end_time
        ):
            raise ValueError("start_time must not be later than end_time")
        return self


class TraceabilityReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=TRACEABILITY_READ_MAX_EVIDENCE_IDS,
    )
    limit_per_relation: int = Field(
        default=10,
        ge=1,
        le=TRACEABILITY_READ_MAX_RELATIONS,
    )

    @model_validator(mode="after")
    def validate_scope(self):
        if any(
            not value.strip()
            or value != value.strip()
            or len(value) > 256
            for value in self.evidence_ids
        ):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        return self


class FinalReportExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    variant: Literal["full", "brief"] = "brief"
    format: Literal["docx", "pdf"]


class WindowsCommandExecuteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    command_text: str = Field(min_length=1, max_length=16_384)
    shell_type: Literal["powershell", "cmd"] = "powershell"
    timeout_seconds: int = Field(
        default=120,
        ge=1,
        le=WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS,
    )
    target: str = Field(default="", max_length=1_000)
    purpose: str = Field(default="", max_length=2_000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    task_ids: list[str] = Field(default_factory=list, max_length=20)
    policy_approval_id: str | None = Field(
        default=None,
        pattern=r"^APRV-[0-9A-F]{24}$",
    )


class StagedAttachmentListInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    limit: int = Field(default=20, ge=1, le=50)


class EvidenceImportStagedInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    attachment_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^ATT-[0-9A-F]{32}$",
    )
    source_type: Literal[*ALLOWED_SOURCE_TYPES]


class EvidenceImportStagedBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[EvidenceImportStagedInput] = Field(
        min_length=1,
        max_length=MAX_BATCH_ATTACHMENTS,
    )

    @model_validator(mode="after")
    def validate_unique_attachments(self):
        attachment_ids = [item.attachment_id for item in self.items]
        if len(attachment_ids) != len(set(attachment_ids)):
            raise ValueError("batch attachment_id values must be unique")
        return self


class ConfirmationRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str = Field(min_length=1, max_length=1_000)
    context: str = Field(default="", max_length=2_000)
    requested_action: str = Field(min_length=1, max_length=2_000)
    evidence_ids: list[str] = Field(
        default_factory=list,
        max_length=MAX_CONFIRMATION_EVIDENCE_IDS,
    )

    @model_validator(mode="after")
    def validate_unique_evidence(self):
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("confirmation evidence_ids must be unique")
        return self


class ConfirmationStatusReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confirmation_id: str = Field(
        min_length=29,
        max_length=29,
        pattern=r"^CONF-[0-9A-F]{24}$",
    )


class TaskCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1, max_length=1_000)
    priority: int = Field(default=50, ge=0, le=100)
    initial_status: Literal[
        "ready", "blocked", "waiting_customer", "waiting_authorization"
    ] = "ready"
    blocker_reason: str = Field(default="", max_length=2_000)
    related_evidence_id: str | None = Field(default=None, min_length=1, max_length=256)
    field_action: FieldActionMetadata | None = None

    @model_validator(mode="after")
    def validate_blocker(self):
        if self.initial_status != "ready" and not self.blocker_reason.strip():
            raise ValueError("blocking Task requires blocker_reason")
        if self.field_action is not None and self.initial_status == "ready":
            raise ValueError("Field Action requires a blocking initial Task status")
        return self


class TaskBlockInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str = Field(min_length=1, max_length=256)
    to_status: Literal["blocked", "waiting_customer", "waiting_authorization"]
    blocker_reason: str = Field(min_length=1, max_length=2_000)
    note: str = Field(default="", max_length=2_000)


class TaskResumeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str = Field(min_length=1, max_length=256)
    to_status: Literal["ready", "in_progress"] = "ready"
    new_evidence_id: str = Field(min_length=1, max_length=256)
    note: str = Field(default="", max_length=2_000)


class TaskTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str = Field(min_length=1, max_length=256)
    to_status: Literal["in_progress", "completed", "failed", "excluded"]
    reason: str = Field(default="", max_length=2_000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_lifecycle_input(self):
        if any(not item or len(item) > 256 for item in self.evidence_ids):
            raise ValueError("evidence_ids must contain bounded nonempty strings")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence_ids must be unique")
        if self.to_status == "completed" and not self.evidence_ids:
            raise ValueError("completed Task requires evidence_ids")
        if self.to_status in {"failed", "excluded"} and not self.reason.strip():
            raise ValueError(f"{self.to_status} Task requires reason")
        if self.to_status == "excluded" and self.evidence_ids:
            raise ValueError("excluded Task does not accept evidence_ids")
        return self


class GraphHypothesisCommitInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: str = Field(
        min_length=1,
        max_length=256,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$",
    )


ToolInput: TypeAlias = (
    EmptyInput
    | EvidenceSearchInput
    | IocCandidatePromoteInput
    | EvidenceExcerptShareInput
    | NatTraceAnalyzeInput
    | TriageCorrelationAnalyzeInput
    | PcapAnalyzeInput
    | PcapProtocolAnalyzeInput
    | RegistryHiveAnalyzeInput
    | DnsLogAnalyzeInput
    | WebLogAnalyzeInput
    | LinuxTriageAnalyzeInput
    | PersistenceAnalyzeInput
    | WindowsEvtxParseInput
    | WindowsEventAnalyzeInput
    | TimelineReadInput
    | FinalReportDraftInput
    | WindowsCommandExecuteInput
    | StagedAttachmentListInput
    | EvidenceImportStagedInput
    | EvidenceImportStagedBatchInput
    | ConfirmationRequestInput
    | ConfirmationStatusReadInput
    | ClaimProposal
    | TaskCreateInput
    | TaskBlockInput
    | TaskResumeInput
    | TaskTransitionInput
    | GraphHypothesisCommitInput
)


@dataclass(frozen=True)
class _ToolDefinition:
    manifest: ToolManifest
    input_model: type[BaseModel]
    output_model: type[BaseModel]


@dataclass
class _ArtifactBudget:
    hashed_bytes: int = 0
    nodes: int = 0
    refs: int = 0
    hash_cache: dict[Path, str] | None = None
    seen_identities: set[tuple[str, str]] | None = None
    emitted_paths: set[str] | None = None

    def __post_init__(self) -> None:
        if self.hash_cache is None:
            self.hash_cache = {}
        if self.seen_identities is None:
            self.seen_identities = set()
        if self.emitted_paths is None:
            self.emitted_paths = set()


_READ_EFFECTS = SideEffects()
_PCAP_PROTOCOL_EFFECTS = SideEffects(executes_command=True)
_WINDOWS_AUTHENTICODE_EFFECTS = SideEffects(executes_command=True)
_IMAGE_OCR_EFFECTS = SideEffects(executes_command=True)
_REGISTRY_HIVE_EFFECTS = SideEffects(executes_command=True)
_YARA_X_EFFECTS = SideEffects(executes_command=True)
_ARTIFACT_EFFECTS = SideEffects(writes_files=True, writes_audit=True)
_EVTX_PARSE_EFFECTS = SideEffects(
    writes_files=True,
    writes_audit=True,
    executes_command=True,
)
_EVTX_CONVERSION_FAILURE_EFFECTS = SideEffects(executes_command=True)
_COMMAND_EFFECTS = SideEffects(
    writes_case_db=True,
    writes_files=True,
    writes_audit=True,
    executes_command=True,
)
_WINDOWS_HOST_COLLECTION_EFFECTS = _COMMAND_EFFECTS
_WINDOWS_PERSISTENCE_COLLECTION_EFFECTS = _COMMAND_EFFECTS
_POLICY_REQUEST_EFFECTS = SideEffects(
    writes_case_db=True,
    writes_audit=True,
)
_CLAIM_EFFECTS = SideEffects(writes_case_db=True, writes_files=True, writes_audit=True)
_TASK_EFFECTS = SideEffects(writes_case_db=True, writes_files=True, writes_audit=True)
_GRAPH_EFFECTS = SideEffects(writes_case_db=True, writes_files=True, writes_audit=True)
_ATTACHMENT_IMPORT_EFFECTS = SideEffects(
    writes_case_db=True,
    writes_files=True,
    writes_audit=True,
)
_CONFIRMATION_REQUEST_EFFECTS = SideEffects(
    writes_case_db=True,
    writes_files=True,
    writes_audit=True,
)
_CLOUD_EVIDENCE_PREPARE_EFFECTS = SideEffects(
    writes_case_db=True,
    writes_files=True,
    writes_audit=True,
)


class InvestigationToolRegistry:
    """Phase 1 durable registry backed by direct application-service calls."""

    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        command_id_factory: Callable[[], str] | None = None,
        evtx_converter_runner: EvtxConverterRunner | None = None,
        windows_host_command_runner: Callable[..., Any] | None = None,
    ):
        self._runtime = runtime
        self._command_id_factory = command_id_factory or (
            lambda: f"CMD-AGENT-{uuid4().hex[:24]}"
        )
        self._evtx_converter_runner = evtx_converter_runner
        self._windows_host_command_runner = (
            windows_host_command_runner or execute_command
        )
        self._claim_service = InvestigationClaimService(runtime)
        self._task_service = RuntimeTaskService(runtime)
        self._attachment_service = RuntimeAttachmentService(runtime)
        self._graph_service = RuntimeGraphHypothesisService(runtime)
        self._ioc_promotion_service = RuntimeIocPromotionService(runtime)
        self._confirmation_service = RuntimeConfirmationService(runtime)
        self._evidence_gate = EvidenceGate(runtime)
        self._definitions = _build_definitions()

    @property
    def runtime(self) -> RuntimePaths:
        return self._runtime

    def secret_values(self) -> tuple[str, ...]:
        return get_minimax_api_key_values(self._runtime.config_dir)

    def manifest(self) -> list[ToolManifest]:
        return [definition.manifest for definition in self._definitions]

    def validate(
        self,
        tool_name: str,
        tool_version: str,
        arguments: dict[str, Any],
    ) -> BaseModel:
        definition = self._lookup(tool_name, tool_version)
        try:
            return definition.input_model.model_validate(arguments, strict=True)
        except (ValidationError, TypeError, ValueError) as exc:
            raise ToolInputInvalid(
                f"Invalid input for durable tool: {_safe_identifier(tool_name, self.secret_values())}"
            ) from exc

    def execute(
        self,
        tool_name: str,
        tool_version: str,
        case_id: str,
        arguments: BaseModel,
        *,
        runtime_tool_call_id: str | None = None,
        runtime_run_id: str | None = None,
        runtime_secret_values: tuple[str, ...] = (),
        tool_cancellation: Event | None = None,
    ) -> ToolOutcome:
        definition = self._lookup(tool_name, tool_version)
        try:
            normalized = definition.input_model.model_validate(
                arguments.model_dump(mode="python"),
                strict=True,
            )
        except (AttributeError, ValidationError, TypeError, ValueError) as exc:
            raise ToolInputInvalid(
                f"Invalid input for durable tool: {_safe_identifier(tool_name, self.secret_values())}"
            ) from exc

        secret_values = tuple(
            dict.fromkeys(
                (
                    *runtime_secret_values,
                    *self.secret_values(),
                )
            )
        )

        if tool_name == "case_status_read":
            result = build_case_status(self._runtime, case_id)
            counts = result.get("summary_counts", {})
            return _validated_output(definition, _outcome(
                summary=(
                    f"当前 Case 包含 {counts.get('evidence', 0)} Evidence、"
                    f"{counts.get('tasks', 0)} Task、{counts.get('blockers', 0)} blocker。"
                ),
                evidence_refs=_collect_evidence_refs(result),
                effects=_READ_EFFECTS,
            ))

        if tool_name == "evidence_search":
            assert isinstance(normalized, EvidenceSearchInput)
            result = search_evidence(
                self._runtime,
                case_id,
                normalized.query,
                source_type=normalized.source_type,
                limit=normalized.limit,
            )
            return _validated_output(definition, _outcome(
                summary=f"Evidence Search 命中 {result.get('total_matched_evidence', 0)} 条 Evidence。",
                details=_evidence_search_model_details(result, secret_values),
                evidence_refs=_collect_evidence_refs(result),
                effects=_READ_EFFECTS,
            ))

        if tool_name == "ioc_candidate_promote":
            assert isinstance(normalized, IocCandidatePromoteInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "ioc_candidate_promote requires a server-bound durable Runtime ToolCall."
                )
            try:
                result = self._ioc_promotion_service.promote(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                    secret_values=secret_values,
                )
            except RuntimeIocPromotionValidationError as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="IOC candidate promotion was rejected without side effects.",
                        details={
                            "content_type": "ioc_candidate_promotion",
                            "candidate_only": True,
                            "reputation_checked": False,
                            "confirmed_fact": False,
                            "incident_attribution": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except RuntimeIocPromotionConflict:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="IOC candidate promotion conflicts with durable Graph state.",
                        details={
                            "content_type": "ioc_candidate_promotion",
                            "candidate_only": True,
                            "reputation_checked": False,
                            "confirmed_fact": False,
                            "incident_attribution": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="ioc_promotion_conflict",
                    ),
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"IOC candidate {result['ioc_value']} was promoted to "
                        f"Graph node {result['node_id']} as candidate / not confirmed fact."
                    ),
                    details={
                        "content_type": "ioc_candidate_promotion",
                        "schema_version": result["schema_version"],
                        "node_id": result["node_id"],
                        "node_type": result["node_type"],
                        "node_status": result["node_status"],
                        "ioc_type": result["ioc_type"],
                        "ioc_value": result["ioc_value"],
                        "evidence_id": result["evidence_id"],
                        "evidence_id_count": len(result["evidence_ids"]),
                        "candidate_only": True,
                        "reputation_checked": False,
                        "confirmed_fact": False,
                        "incident_attribution": False,
                    },
                    evidence_refs=[result["evidence_id"]],
                    audit_refs=[result["audit_id"]],
                    effects=_GRAPH_EFFECTS,
                ),
            )

        if tool_name == CLOUD_EVIDENCE_TOOL_NAME:
            assert isinstance(normalized, EvidenceExcerptShareInput)
            if not runtime_tool_call_id or not runtime_run_id:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Managed Evidence excerpt sharing requires a durable "
                            "Runtime Run and ToolCall authority."
                        ),
                        details={
                            "content_type": "cloud_evidence_excerpt_rejected",
                            "raw_excerpt_in_outcome": False,
                            "confirmed_fact": False,
                        },
                        effects=_CLOUD_EVIDENCE_PREPARE_EFFECTS,
                        error_code="cloud_evidence_runtime_authority_missing",
                    ),
                )
            try:
                transfer = CloudEvidenceEgressService(
                    self._runtime
                ).prepare_transfer(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    authorization_id=normalized.authorization_id,
                    evidence_id=normalized.evidence_id,
                    data_category=normalized.data_category,
                    byte_start=normalized.byte_start,
                    byte_length=normalized.byte_length,
                    purpose=normalized.purpose,
                )
            except CloudEvidenceEgressError as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Managed Evidence excerpt sharing was rejected before "
                            "provider egress."
                        ),
                        details={
                            "content_type": "cloud_evidence_excerpt_rejected",
                            "raw_excerpt_in_outcome": False,
                            "confirmed_fact": False,
                        },
                        effects=_CLOUD_EVIDENCE_PREPARE_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Managed Evidence excerpt is prepared for one provider "
                        "egress check; raw bytes are not present in this ToolOutcome."
                    ),
                    details={
                        "content_type": "cloud_evidence_excerpt_prepared",
                        "transfer_id": transfer["transfer_id"],
                        "authorization_id": transfer["authorization_id"],
                        "evidence_id": transfer["evidence_id"],
                        "data_category": transfer["data_category"],
                        "byte_start": transfer["byte_start"],
                        "byte_length": transfer["byte_length"],
                        "excerpt_sha256": transfer["excerpt_sha256"],
                        "purpose": transfer["purpose"],
                        "raw_excerpt_in_outcome": False,
                        "confirmed_fact": False,
                    },
                    evidence_refs=[transfer["evidence_id"]],
                    audit_refs=[transfer["prepare_audit_id"]],
                    effects=_CLOUD_EVIDENCE_PREPARE_EFFECTS,
                ),
            )

        if tool_name == "nat_trace_analyze":
            assert isinstance(normalized, NatTraceAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "nat-trace-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "NAT Trace analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "nat_trace_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="nat_trace_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id)
                not in RUNTIME_NAT_TRACE_SOURCE_TYPES
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "NAT Trace analysis only accepts canonical firewall_log, "
                            "router_nat, or dhcp_inventory raw Evidence in v1."
                        ),
                        details={
                            "content_type": "nat_trace_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                        },
                        effects=_READ_EFFECTS,
                        error_code="nat_trace_source_type_invalid",
                    ),
                )
            try:
                result = run_nat_trace(
                    self._runtime,
                    case_id,
                    NatTraceOptions(
                        foreign_ioc=normalized.foreign_ioc,
                        public_egress_ip=normalized.public_egress_ip,
                        router_interface=normalized.router_interface,
                        time_window_minutes=normalized.time_window_minutes,
                        commit=False,
                        evidence_ids=tuple(requested_evidence_ids),
                        include_normalized_mappings=False,
                    ),
                )
            except (NatTraceNotFound, ValueError):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="NAT Trace analysis could not read the requested Case scope.",
                        details={
                            "content_type": "nat_trace_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="nat_trace_analysis_failed",
                    ),
                )
            details = _nat_trace_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            consumed_refs = list(details["consumed_evidence_ids"])
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"NAT Trace 在明确 Evidence scope 内得到 "
                        f"{details['match_count']} 个候选；结果仍需 Evidence-backed Claim。"
                    ),
                    details=details,
                    evidence_refs=consumed_refs,
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "triage_correlation_analyze":
            assert isinstance(normalized, TriageCorrelationAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "triage-correlation-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Triage Correlation analysis was rejected because "
                            "requested Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "triage_correlation_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="triage_correlation_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id)
                not in RUNTIME_TRIAGE_SOURCE_TYPES
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Triage Correlation v1 only accepts canonical "
                            "windows_netstat/windows_process Evidence."
                        ),
                        details={
                            "content_type": "triage_correlation_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                        },
                        effects=_READ_EFFECTS,
                        error_code="triage_correlation_source_type_invalid",
                    ),
                )
            try:
                result = correlate_triage_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    ioc_ipv4s=tuple(normalized.ioc_ipv4s),
                )
            except (TriageCorrelationNotFound, ValueError):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Triage Correlation analysis could not read the "
                            "requested Case scope."
                        ),
                        details={
                            "content_type": "triage_correlation_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="triage_correlation_analysis_failed",
                    ),
                )
            details = _triage_correlation_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Triage Correlation 在明确 Evidence scope 内得到 "
                        f"{details['match_count']} 个候选；IOC值仅是查询条件，"
                        "结果仍需 Evidence-backed Claim。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "pcap_analyze":
            assert isinstance(normalized, PcapAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "pcap-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "PCAP analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "pcap_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="pcap_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id) != PCAP_SOURCE_TYPE
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "PCAP analysis v1 only accepts canonical raw "
                            "packet_capture Evidence."
                        ),
                        details={
                            "content_type": "pcap_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                        },
                        effects=_READ_EFFECTS,
                        error_code="pcap_source_type_invalid",
                    ),
                )
            try:
                result = analyze_pcap_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    filters=tuple(
                        item.model_dump(mode="python")
                        for item in normalized.filters
                    ),
                )
            except (PcapAnalysisNotFound, PcapFormatError, ValueError):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "PCAP analysis could not safely parse the requested "
                            "packet capture scope."
                        ),
                        details={
                            "content_type": "pcap_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="pcap_analysis_failed",
                    ),
                )
            details = _pcap_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "PCAP analysis 在明确 capture Coverage 内得到 "
                        f"{details['match_count']} 个 filter match；"
                        "0-hit 不代表历史通信从未发生。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "pcap_protocol_analyze":
            assert isinstance(normalized, PcapProtocolAnalyzeInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "pcap-protocol-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Deep PCAP protocol analysis was rejected because "
                            "the requested Evidence did not pass the current "
                            "Case integrity gate."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="pcap_protocol_evidence_invalid",
                            gate_warnings=[
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        ),
                        evidence_refs=[],
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="pcap_protocol_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != PCAP_PROTOCOL_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Deep PCAP protocol analysis v1 only accepts one "
                            "canonical packet_capture Evidence."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="pcap_protocol_evidence_invalid",
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="pcap_protocol_evidence_invalid",
                    ),
                )
            try:
                result = analyze_pcap_protocol_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                    packet_start=normalized.packet_start,
                    ip_hints=tuple(normalized.ip_hints),
                    domain_hints=tuple(normalized.domain_hints),
                    port_hints=tuple(normalized.port_hints),
                    source_tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                )
            except TsharkToolPackUnavailable:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "Deep PCAP protocol analysis is blocked because the "
                            "locked local TShark Tool Pack is unavailable."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="tool_pack_unavailable",
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="tool_pack_unavailable",
                    ),
                )
            except TsharkToolPackPlatformUnsupported:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "Deep PCAP protocol analysis is unavailable on this "
                            "operating-system architecture."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="tool_pack_platform_unsupported",
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="tool_pack_platform_unsupported",
                    ),
                )
            except TsharkToolPackIntegrityError:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Deep PCAP protocol analysis failed because the "
                            "locked TShark Tool Pack did not pass integrity "
                            "verification."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="tool_pack_integrity_failed",
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="tool_pack_integrity_failed",
                    ),
                )
            except PcapProtocolAnalysisError as exc:
                status = (
                    ToolCallStatus.TIMED_OUT
                    if exc.code == "tshark_timeout"
                    else ToolCallStatus.CANCELLED
                    if exc.code == "tshark_cancelled"
                    else ToolCallStatus.FAILED
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=status,
                        summary=(
                            "Deep PCAP protocol analysis did not complete; "
                            "partial protocol rows were discarded."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            engine_version=exc.engine_version,
                            pack_manifest_sha256=exc.pack_manifest_sha256,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            partial_rows_discarded=exc.partial_rows_discarded,
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except ValueError:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Deep PCAP protocol analysis returned data outside "
                            "the locked projection contract."
                        ),
                        details=_pcap_protocol_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="tshark_output_invalid",
                        ),
                        effects=_PCAP_PROTOCOL_EFFECTS,
                        error_code="tshark_output_invalid",
                    ),
                )
            details = _bounded_model_value(result, secret_values)
            if not isinstance(details, dict):
                raise ToolRegistryError(
                    "PCAP protocol analysis returned an invalid model projection"
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Deep PCAP protocol analysis completed one bounded page; "
                        "protocol and hint observations are advisory, not malware "
                        "or incident-attribution findings."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_PCAP_PROTOCOL_EFFECTS,
                ),
            )

        if tool_name == "file_sample_analyze":
            assert isinstance(normalized, FileSampleAnalyzeInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "file-sample-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "File-sample analysis was rejected because the "
                            "requested Evidence did not pass the current Case "
                            "integrity gate."
                        ),
                        details={
                            "content_type": "file_sample_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="file_sample_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != FILE_SAMPLE_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "File-sample analysis v2 only accepts canonical "
                            "file_sample Evidence."
                        ),
                        details={
                            "content_type": "file_sample_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                            "unsupported_source_evidence_ids": [
                                normalized.evidence_id
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="file_sample_source_type_invalid",
                    ),
                )
            try:
                result = analyze_file_sample_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                )
            except (
                FileSampleAnalysisNotFound,
                FileSampleAnalysisError,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "File-sample analysis could not safely parse the "
                            "requested Evidence."
                        ),
                        details={
                            "content_type": "file_sample_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                            "sample_executed": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="file_sample_analysis_failed",
                    ),
                )
            details = _file_sample_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "File-sample analysis completed bounded offline static "
                        "inspection; hashes, PE/import/export metadata and IOC "
                        "candidates are not a malware or incident-attribution "
                        "verdict."
                    ),
                    details=details,
                    evidence_refs=[normalized.evidence_id],
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == WINDOWS_AUTHENTICODE_TOOL_NAME:
            assert isinstance(normalized, WindowsAuthenticodeAnalyzeInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "windows-authenticode-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Authenticode analysis was rejected because "
                            "the requested Evidence did not pass the current Case "
                            "integrity gate."
                        ),
                        details=_windows_authenticode_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="authenticode_evidence_invalid",
                            secret_values=secret_values,
                            gate_warnings=list(preflight.warnings),
                        ),
                        effects=_WINDOWS_AUTHENTICODE_EFFECTS,
                        error_code="authenticode_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != FILE_SAMPLE_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Authenticode analysis v1 only accepts "
                            "canonical file_sample Evidence."
                        ),
                        details=_windows_authenticode_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="authenticode_source_type_invalid",
                            secret_values=secret_values,
                        ),
                        effects=_WINDOWS_AUTHENTICODE_EFFECTS,
                        error_code="authenticode_source_type_invalid",
                    ),
                )
            try:
                result = analyze_windows_authenticode_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                    source_tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                )
            except WindowsAuthenticodeEvidenceInvalid as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Authenticode analysis stopped because the "
                            "requested file-sample Evidence changed or failed its "
                            "verified-handle integrity gate."
                        ),
                        details=_windows_authenticode_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_WINDOWS_AUTHENTICODE_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except WindowsAuthenticodeAnalysisError as exc:
                tool_status = ToolCallStatus.FAILED
                if exc.code in {
                    "authenticode_host_unsupported",
                    "authenticode_engine_unavailable",
                }:
                    tool_status = ToolCallStatus.BLOCKED
                elif exc.code == "authenticode_cancelled":
                    tool_status = ToolCallStatus.CANCELLED
                elif exc.code == "authenticode_timed_out":
                    tool_status = ToolCallStatus.TIMED_OUT
                return _validated_output(
                    definition,
                    _outcome(
                        status=tool_status,
                        summary=(
                            "Windows Authenticode analysis did not return a trust "
                            "observation; no partial certificate or trust result "
                            "was accepted."
                        ),
                        details=_windows_authenticode_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_WINDOWS_AUTHENTICODE_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            details = _windows_authenticode_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Windows Authenticode embedded-signature analysis "
                        "completed against the current host trust context; the "
                        "result is advisory and is not a malware or publisher-"
                        "approval verdict."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_WINDOWS_AUTHENTICODE_EFFECTS,
                ),
            )

        if tool_name == IMAGE_OCR_TOOL_NAME:
            assert isinstance(normalized, ImageOcrAnalyzeInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "image-ocr-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Image OCR was rejected because the requested "
                            "Evidence did not pass the current Case integrity "
                            "gate."
                        ),
                        details=_image_ocr_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="image_ocr_evidence_invalid",
                            secret_values=secret_values,
                            gate_warnings=list(preflight.warnings),
                        ),
                        effects=_IMAGE_OCR_EFFECTS,
                        error_code="image_ocr_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != IMAGE_FILE_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Image OCR v1 only accepts canonical image_file "
                            "Evidence."
                        ),
                        details=_image_ocr_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="image_ocr_source_type_invalid",
                            secret_values=secret_values,
                        ),
                        effects=_IMAGE_OCR_EFFECTS,
                        error_code="image_ocr_source_type_invalid",
                    ),
                )
            try:
                result = analyze_image_ocr_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                    source_tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                )
            except ImageOcrEvidenceInvalid as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Image OCR stopped because the requested Evidence "
                            "changed or failed its verified-handle, format, or "
                            "resource gate."
                        ),
                        details=_image_ocr_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            available_languages=exc.available_languages,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_IMAGE_OCR_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except ImageOcrAnalysisError as exc:
                tool_status = ToolCallStatus.FAILED
                if exc.code in {
                    "image_ocr_host_unsupported",
                    "image_ocr_engine_unavailable",
                    "image_ocr_language_unavailable",
                }:
                    tool_status = ToolCallStatus.BLOCKED
                elif exc.code == "image_ocr_cancelled":
                    tool_status = ToolCallStatus.CANCELLED
                elif exc.code == "image_ocr_timed_out":
                    tool_status = ToolCallStatus.TIMED_OUT
                return _validated_output(
                    definition,
                    _outcome(
                        status=tool_status,
                        summary=(
                            "Image OCR did not return a text observation; no "
                            "partial text, region, or IOC candidate was accepted."
                        ),
                        details=_image_ocr_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            available_languages=exc.available_languages,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_IMAGE_OCR_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            details = _image_ocr_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Image OCR completed bounded offline text and region "
                        "extraction; OCR text and IOC candidates are advisory "
                        "and require review against the original image Evidence."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_IMAGE_OCR_EFFECTS,
                ),
            )

        if tool_name == REGISTRY_HIVE_TOOL_NAME:
            assert isinstance(normalized, RegistryHiveAnalyzeInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "registry-hive-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Registry Hive analysis was rejected because the "
                            "requested Evidence did not pass the current Case "
                            "integrity gate."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="registry_hive_evidence_invalid",
                            secret_values=secret_values,
                            gate_warnings=list(preflight.warnings),
                        ),
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code="registry_hive_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != REGISTRY_HIVE_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Registry Hive analysis v1 only accepts canonical "
                            "registry_hive Evidence."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="registry_hive_source_type_invalid",
                            secret_values=secret_values,
                        ),
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code="registry_hive_source_type_invalid",
                    ),
                )
            try:
                result = analyze_registry_hive_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                    key_paths=normalized.key_paths,
                    source_tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                )
            except RegistryToolPackUnavailable as exc:
                error_code = (
                    "registry_tool_pack_unavailable"
                    if exc.code
                    in {
                        "registry_tool_pack_unavailable",
                        "registry_tool_pack_lock_unavailable",
                    }
                    else exc.code
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "Registry Hive analysis is blocked until the pinned "
                            "python-registry Tool Pack is prepared."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code=error_code,
                    ),
                )
            except RegistryToolPackPlatformUnsupported:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "Registry Hive analysis requires the supported "
                            "Windows x64 isolated engine boundary."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="registry_hive_engine_unavailable",
                            secret_values=secret_values,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code="registry_hive_engine_unavailable",
                    ),
                )
            except RegistryToolPackIntegrityError:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Registry Hive analysis stopped because the pinned "
                            "Tool Pack failed integrity verification."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="registry_tool_pack_integrity_failed",
                            secret_values=secret_values,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code="registry_tool_pack_integrity_failed",
                    ),
                )
            except RegistryHiveEvidenceInvalid as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Registry Hive analysis stopped because the requested "
                            "Evidence changed or failed its verified-handle, "
                            "header, primary-file, or resource gate."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            peak_private_commit_bytes=(
                                exc.peak_private_commit_bytes
                            ),
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except RegistryHiveAnalysisError as exc:
                tool_status = ToolCallStatus.FAILED
                if exc.code == "registry_hive_engine_unavailable":
                    tool_status = ToolCallStatus.BLOCKED
                elif exc.code == "registry_hive_cancelled":
                    tool_status = ToolCallStatus.CANCELLED
                elif exc.code == "registry_hive_timed_out":
                    tool_status = ToolCallStatus.TIMED_OUT
                return _validated_output(
                    definition,
                    _outcome(
                        status=tool_status,
                        summary=(
                            "Registry Hive analysis did not return a key/value "
                            "observation; no partial key, value, IOC candidate, "
                            "or absence claim was accepted."
                        ),
                        details=_registry_hive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            peak_private_commit_bytes=(
                                exc.peak_private_commit_bytes
                            ),
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_REGISTRY_HIVE_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            details = _registry_hive_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Offline Registry Hive analysis completed for the exact "
                        "requested keys; observations and IOC candidates are "
                        "advisory, transaction logs were not applied, and no "
                        "malware, persistence, infection, or attribution verdict "
                        "was created."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_REGISTRY_HIVE_EFFECTS,
                ),
            )

        if tool_name == YARA_X_TOOL_NAME:
            assert isinstance(normalized, YaraXScanInput)
            requested_evidence_ids = [
                normalized.sample_evidence_id,
                normalized.ruleset_evidence_id,
            ]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "yara-x-scan-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != sorted(requested_evidence_ids)
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan was rejected because the sample or "
                            "Ruleset Evidence did not pass the current Case "
                            "integrity gate."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="yara_x_evidence_invalid",
                            secret_values=secret_values,
                            gate_warnings=list(preflight.warnings),
                        ),
                        effects=_YARA_X_EFFECTS,
                        error_code="yara_x_evidence_invalid",
                    ),
                )
            evidence_by_id = {
                str(item.get("evidence_id") or ""): item
                for item in list_evidence(self._runtime, case_id)
            }
            sample_source_type = str(
                evidence_by_id.get(
                    normalized.sample_evidence_id,
                    {},
                ).get("source_type")
                or ""
            )
            ruleset_record = evidence_by_id.get(
                normalized.ruleset_evidence_id,
                {},
            )
            ruleset_source_type = str(
                ruleset_record.get("source_type") or ""
            )
            ruleset_pack_sha256 = str(
                ruleset_record.get("sha256") or ""
            )
            if sample_source_type != YARA_X_SAMPLE_SOURCE_TYPE:
                error_code = "yara_x_sample_source_type_invalid"
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan v1 only accepts canonical file_sample "
                            "Evidence as the sample."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        effects=_YARA_X_EFFECTS,
                        error_code=error_code,
                    ),
                )
            if ruleset_source_type != YARA_RULESET_SOURCE_TYPE:
                error_code = "yara_x_ruleset_source_type_invalid"
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan v1 only accepts canonical "
                            "yara_ruleset Evidence as the Ruleset Pack."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        effects=_YARA_X_EFFECTS,
                        error_code=error_code,
                    ),
                )
            try:
                result = analyze_yara_x_scoped(
                    self._runtime,
                    case_id,
                    sample_evidence_id=normalized.sample_evidence_id,
                    ruleset_evidence_id=normalized.ruleset_evidence_id,
                    source_tool_call_id=runtime_tool_call_id,
                    protected_values=secret_values,
                    cancellation=tool_cancellation,
                )
            except YaraXToolPackUnavailable:
                error_code = "yara_x_tool_pack_unavailable"
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "YARA-X scan is blocked until the pinned local "
                            "YARA-X Tool Pack is prepared."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=error_code,
                    ),
                )
            except YaraXToolPackPlatformUnsupported:
                error_code = "yara_x_engine_unavailable"
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.BLOCKED,
                        summary=(
                            "YARA-X scan requires the supported Windows x64 "
                            "isolated engine boundary."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=error_code,
                    ),
                )
            except YaraXToolPackIntegrityError:
                error_code = "yara_x_tool_pack_integrity_failed"
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan stopped because the pinned Tool Pack "
                            "failed integrity verification."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=error_code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=error_code,
                    ),
                )
            except YaraXEvidenceInvalid as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan stopped because one requested Evidence "
                            "changed or failed its verified-handle boundary."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            peak_private_commit_bytes=(
                                exc.peak_private_commit_bytes
                            ),
                            pack_manifest_sha256=(
                                exc.pack_manifest_sha256
                            ),
                            ruleset_pack_sha256=(
                                exc.ruleset_pack_sha256
                                or ruleset_pack_sha256
                            ),
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except YaraRulesetPolicyRejected as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan rejected the Ruleset because its source "
                            "violated the closed include, module, or lexical policy."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except YaraRulesetPackError as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "YARA-X scan rejected the Ruleset Pack because its "
                            "ZIP, manifest, license, or payload integrity was invalid."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            ruleset_pack_sha256=ruleset_pack_sha256,
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except YaraXAnalysisError as exc:
                tool_status = ToolCallStatus.FAILED
                if exc.code == "yara_x_engine_unavailable":
                    tool_status = ToolCallStatus.BLOCKED
                elif exc.code == "yara_x_cancelled":
                    tool_status = ToolCallStatus.CANCELLED
                elif exc.code == "yara_x_timed_out":
                    tool_status = ToolCallStatus.TIMED_OUT
                return _validated_output(
                    definition,
                    _outcome(
                        status=tool_status,
                        summary=(
                            "YARA-X scan did not return a complete bounded "
                            "observation; all partial matches were discarded."
                        ),
                        details=_yara_x_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=exc.code,
                            secret_values=secret_values,
                            stdout_bytes=exc.stdout_bytes,
                            stderr_bytes=exc.stderr_bytes,
                            peak_private_commit_bytes=(
                                exc.peak_private_commit_bytes
                            ),
                            pack_manifest_sha256=(
                                exc.pack_manifest_sha256
                            ),
                            ruleset_pack_sha256=(
                                exc.ruleset_pack_sha256
                                or ruleset_pack_sha256
                            ),
                        ),
                        evidence_refs=requested_evidence_ids,
                        effects=_YARA_X_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            details = _yara_x_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Offline YARA-X scan completed for the exact sample and "
                        "Ruleset Evidence; rule matches and no-match observations "
                        "are advisory and do not establish malware, safety, host "
                        "infection, or incident attribution."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_YARA_X_EFFECTS,
                ),
            )

        if tool_name == SAFE_ARCHIVE_TOOL_NAME:
            assert isinstance(normalized, SafeArchiveInventoryInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "safe-archive-inventory-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Safe archive inventory was rejected because the "
                            "requested Evidence did not pass the current Case "
                            "integrity gate."
                        ),
                        details=_safe_archive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="safe_archive_evidence_invalid",
                            secret_values=secret_values,
                            gate_warnings=preflight.warnings,
                        ),
                        effects=_READ_EFFECTS,
                        error_code="safe_archive_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            if (
                source_type_by_id.get(normalized.evidence_id)
                != ARCHIVE_FILE_SOURCE_TYPE
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Safe archive inventory only accepts canonical "
                            "archive_file Evidence."
                        ),
                        details=_safe_archive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code="safe_archive_source_type_invalid",
                            secret_values=secret_values,
                        ),
                        effects=_READ_EFFECTS,
                        error_code="safe_archive_source_type_invalid",
                    ),
                )
            try:
                result = analyze_safe_archive_inventory_scoped(
                    self._runtime,
                    case_id,
                    evidence_id=normalized.evidence_id,
                )
            except SafeArchiveInventoryError as exc:
                safe_code = _model_text(
                    exc.code,
                    secret_values,
                    limit=128,
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Safe archive inventory could not safely read the "
                            "requested ZIP structure metadata."
                        ),
                        details=_safe_archive_error_details(
                            normalized,
                            runtime_tool_call_id,
                            error_code=safe_code,
                            secret_values=secret_values,
                        ),
                        effects=_READ_EFFECTS,
                        error_code=safe_code,
                    ),
                )
            details = _safe_archive_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Safe archive inventory completed bounded ZIP "
                        "central-directory/local-header inspection; member metadata and "
                        "path observations are not a malware or incident-"
                        "attribution verdict."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "dns_log_analyze":
            assert isinstance(normalized, DnsLogAnalyzeInput)
            requested_evidence_ids = sorted(normalized.evidence_ids)
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "dns-log-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "DNS-log analysis was rejected because the requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "dns_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="dns_log_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id) != DNS_LOG_SOURCE_TYPE
            ]
            if unsupported:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "DNS-log analysis v1 only accepts canonical dns_log "
                            "Evidence."
                        ),
                        details={
                            "content_type": "dns_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                            "unsupported_source_evidence_ids": unsupported,
                        },
                        effects=_READ_EFFECTS,
                        error_code="dns_log_source_type_invalid",
                    ),
                )
            try:
                result = analyze_dns_logs_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    query_hints=tuple(
                        item.model_dump(mode="python")
                        for item in normalized.query_hints
                    ),
                )
            except (
                DnsLogAnalysisNotFound,
                DnsLogAnalysisError,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "DNS-log analysis could not safely parse the requested "
                            "Evidence."
                        ),
                        details={
                            "content_type": "dns_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "malware_confirmed": False,
                            "incident_attribution": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="dns_log_analysis_failed",
                    ),
                )
            details = _dns_log_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "DNS-log analysis completed bounded offline parsing; "
                        "query/answer matches, NXDOMAIN and frequency are not "
                        "malware or incident-attribution verdicts."
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "web_log_analyze":
            assert isinstance(normalized, WebLogAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "web-log-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Web Log analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "web_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="web_log_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id) not in WEB_LOG_SOURCE_TYPES
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Web Log analysis v1 only accepts canonical raw "
                            "web_log/auth_log Evidence."
                        ),
                        details={
                            "content_type": "web_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                        },
                        effects=_READ_EFFECTS,
                        error_code="web_log_source_type_invalid",
                    ),
                )
            if (
                normalized.assume_year is None
                and any(
                    source_type_by_id.get(evidence_id) == "auth_log"
                    for evidence_id in requested_evidence_ids
                )
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Web Log analysis requires an explicit assume_year "
                            "when auth_log Evidence is requested."
                        ),
                        details={
                            "content_type": "web_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="web_log_assume_year_required",
                    ),
                )
            try:
                result = analyze_web_logs_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    assume_year=normalized.assume_year,
                )
            except (
                OSError,
                UnicodeDecodeError,
                WebLogAnalysisNotFound,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Web Log analysis could not safely parse the "
                            "requested Evidence scope."
                        ),
                        details={
                            "content_type": "web_log_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="web_log_analysis_failed",
                    ),
                )
            details = _web_log_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Web Log analysis 在明确 Evidence Coverage 内得到 "
                        f"{details['finding_count']} 个heuristic finding与 "
                        f"{details['correlation_count']} 个candidate correlation；"
                        "结果不是confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "linux_triage_analyze":
            assert isinstance(normalized, LinuxTriageAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "linux-triage-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Linux triage analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "linux_triage_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="linux_triage_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id)
                not in LINUX_TRIAGE_SOURCE_TYPES
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Linux triage analysis v1 only accepts canonical raw "
                            "Linux process/network/cron/systemd/auth Evidence."
                        ),
                        details={
                            "content_type": "linux_triage_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                        },
                        effects=_READ_EFFECTS,
                        error_code="linux_triage_source_type_invalid",
                    ),
                )
            if (
                normalized.assume_year is None
                and any(
                    source_type_by_id.get(evidence_id) == "auth_log"
                    for evidence_id in requested_evidence_ids
                )
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Linux triage analysis requires an explicit assume_year "
                            "when auth_log Evidence is requested."
                        ),
                        details={
                            "content_type": "linux_triage_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="linux_triage_assume_year_required",
                    ),
                )
            try:
                result = analyze_linux_triage_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    assume_year=normalized.assume_year,
                )
            except (
                OSError,
                UnicodeDecodeError,
                LinuxTriageAnalysisNotFound,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Linux triage analysis could not safely parse the "
                            "requested Evidence scope."
                        ),
                        details={
                            "content_type": "linux_triage_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="linux_triage_analysis_failed",
                    ),
                )
            details = _linux_triage_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Linux triage analysis 在明确 Evidence Coverage 内得到 "
                        f"{details['finding_count']} 个heuristic finding与 "
                        f"{details['hypothesis_count']} 个advisory hypothesis；"
                        "结果不是confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "persistence_analyze":
            assert isinstance(normalized, PersistenceAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "persistence-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Persistence analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "persistence_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="persistence_evidence_invalid",
                    ),
                )
            source_type_by_id = {
                str(item.get("evidence_id") or ""): str(
                    item.get("source_type") or ""
                )
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if source_type_by_id.get(evidence_id)
                not in PERSISTENCE_SOURCE_TYPES
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Persistence analysis v1 only accepts canonical raw "
                            "Windows services/startup/run-key/scheduled-task Evidence."
                        ),
                        details={
                            "content_type": "persistence_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                            "command_outputs_not_consumed": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code="persistence_source_type_invalid",
                    ),
                )
            try:
                result = analyze_persistence_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    indicator_hints=tuple(
                        item.model_dump(mode="python")
                        for item in normalized.indicator_hints
                    ),
                )
            except (
                OSError,
                UnicodeDecodeError,
                PersistenceAnalysisNotFound,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Persistence analysis could not safely parse the "
                            "requested Evidence scope."
                        ),
                        details={
                            "content_type": "persistence_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="persistence_analysis_failed",
                    ),
                )
            details = _persistence_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Persistence analysis 在明确 Evidence Coverage 内得到 "
                        f"{details['match_count']} 个exact indicator observation与 "
                        f"{details['hypothesis_count']} 个advisory hypothesis；"
                        "结果不是confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "windows_evtx_parse":
            assert isinstance(normalized, WindowsEvtxParseInput)
            requested_evidence_ids = [normalized.evidence_id]
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "windows-evtx-parse-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                preflight.evidence_refs != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Native EVTX conversion was rejected because the requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "windows_evtx_parse_rejected",
                            "confirmed_fact": False,
                            "process_created": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=SideEffects(),
                        error_code="windows_evtx_evidence_invalid",
                    ),
                )
            evidence_by_id = {
                str(item.get("evidence_id") or ""): item
                for item in list_evidence(self._runtime, case_id)
            }
            evidence = evidence_by_id.get(normalized.evidence_id, {})
            if evidence.get("source_type") != WINDOWS_EVENT_SOURCE_TYPE:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Native EVTX conversion only accepts "
                            "source_type=windows_event_log Evidence."
                        ),
                        details={
                            "content_type": "windows_evtx_parse_rejected",
                            "source_evidence_id": normalized.evidence_id,
                            "confirmed_fact": False,
                            "process_created": False,
                        },
                        evidence_refs=requested_evidence_ids,
                        effects=SideEffects(),
                        error_code="windows_evtx_source_type_invalid",
                    ),
                )
            source_rel_path = str(evidence.get("stored_rel_path") or "")
            if Path(source_rel_path).suffix.lower() != ".evtx":
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Native EVTX conversion requires a .evtx Evidence file.",
                        details={
                            "content_type": "windows_evtx_parse_rejected",
                            "source_evidence_id": normalized.evidence_id,
                            "confirmed_fact": False,
                            "process_created": False,
                        },
                        evidence_refs=requested_evidence_ids,
                        effects=SideEffects(),
                        error_code="windows_evtx_format_invalid",
                    ),
                )
            result = parse_evtx_event_evidence(
                self._runtime,
                case_id,
                normalized.evidence_id,
                max_events=normalized.max_events,
                preview=False,
                converter_runner=self._evtx_converter_runner,
            )
            if result.get("status") == "conversion_failed":
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "The fixed Windows EVTX converter could not produce "
                            "canonical event rows."
                        ),
                        details={
                            "content_type": "windows_evtx_parse_failed",
                            "schema_version": "traceusb.windows_evtx_parse.v5",
                            "source_evidence_id": normalized.evidence_id,
                            "max_events": normalized.max_events,
                            "conversion_status": str(
                                (result.get("conversion") or {}).get("status") or ""
                            )[:64],
                            "confirmed_fact": False,
                            "raw_converter_detail_not_returned": True,
                        },
                        evidence_refs=requested_evidence_ids,
                        effects=_EVTX_CONVERSION_FAILURE_EFFECTS,
                        error_code="windows_evtx_conversion_failed",
                    ),
                )
            conversion = (
                result.get("conversion")
                if isinstance(result.get("conversion"), dict)
                else {}
            )
            parsed = result.get("parse") if isinstance(result.get("parse"), dict) else {}
            budget = _ArtifactBudget()
            conversion_artifact = _artifact(
                self._runtime,
                case_id,
                "windows_evtx_converted_json",
                conversion.get("rel_path"),
                conversion.get("sha256"),
                budget,
            )
            parsed_artifact = _artifact(
                self._runtime,
                case_id,
                "windows_event_parsed_json",
                parsed.get("rel_path"),
                parsed.get("sha256"),
                budget,
            )
            if conversion_artifact is None or parsed_artifact is None:
                raise ToolRegistryError(
                    "Native EVTX derived artifacts could not be revalidated."
                )
            conversion_audit = (
                result.get("audit")
                if isinstance(result.get("audit"), dict)
                else {}
            )
            parse_audit = (
                parsed.get("audit")
                if isinstance(parsed.get("audit"), dict)
                else {}
            )
            audit_refs = [
                str(value)
                for value in (
                    conversion_audit.get("audit_id"),
                    parse_audit.get("audit_id"),
                )
                if isinstance(value, str) and value
            ]
            if len(audit_refs) != 2 or len(set(audit_refs)) != 2:
                raise ToolRegistryError(
                    "Native EVTX conversion Audit authority is incomplete."
                )
            authentication = _windows_evtx_authentication_model_details(
                parsed.get("authentication_analysis"),
                secret_values,
                allowed_evidence_id=normalized.evidence_id,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "已将current-Case native EVTX转换为canonical JSON并生成 "
                        "event-level derived artifact，并投影 "
                        f"{authentication['returned_observation_count']} 个bounded "
                        "authentication observation；结果不是confirmed fact。"
                    ),
                    details={
                        "content_type": "windows_evtx_parse",
                        "schema_version": "traceusb.windows_evtx_parse.v5",
                        "source_evidence_id": normalized.evidence_id,
                        "max_events": normalized.max_events,
                        "conversion_status": str(
                            conversion.get("status") or ""
                        )[:64],
                        "parse_status": str(result.get("status") or "")[:64],
                        "event_count": _safe_nonnegative_int(
                            parsed.get("event_count")
                        ),
                        "skipped_count": _safe_nonnegative_int(
                            parsed.get("skipped_count")
                        ),
                        "truncated": parsed.get("truncated") is True,
                        "converter_name": EVTX_CONVERTER_NAME,
                        "parser_name": WINDOWS_EVENT_PARSER_NAME,
                        "timeline_projection_created": True,
                        "authentication_analysis": authentication,
                        "raw_events_not_returned": True,
                        "event_data_xml_parsed_by_fixed_converter": True,
                        "message_not_parsed_for_authentication": True,
                        "raw_xml_not_returned": True,
                        "event_data_fields_closed": True,
                        "passwords_and_authentication_material_not_returned": True,
                        "authentication_status_semantics_closed": True,
                        "authentication_status_semantics_server_recomputed": True,
                        "authentication_status_semantics_not_credential_verdict": True,
                        "authentication_failure_bursts_bounded": True,
                        "authentication_failure_bursts_server_recomputed": True,
                        "authentication_failure_bursts_not_attack_verdict": True,
                        "authentication_failure_duplicate_exports_not_deduplicated": True,
                        "authentication_failure_group_dimensions_overlap": True,
                        "authentication_failure_then_success_bounded": True,
                        "authentication_failure_then_success_server_recomputed": True,
                        "authentication_failure_then_success_not_credential_verdict": True,
                        "authentication_failure_then_success_strictly_ordered": True,
                        "authentication_failure_then_success_same_target_context_required": True,
                        "authentication_failure_then_success_duplicate_exports_not_deduplicated": True,
                        "arbitrary_command_not_accepted": True,
                        "confirmed_fact": False,
                        "source_tool_call_id": runtime_tool_call_id,
                    },
                    evidence_refs=requested_evidence_ids,
                    artifact_refs=[conversion_artifact, parsed_artifact],
                    audit_refs=audit_refs,
                    effects=_EVTX_PARSE_EFFECTS,
                ),
            )

        if tool_name == "windows_event_analyze":
            assert isinstance(normalized, WindowsEventAnalyzeInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "windows-event-analyze-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Event analysis was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "windows_event_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="windows_event_evidence_invalid",
                    ),
                )
            evidence_by_id = {
                str(item.get("evidence_id") or ""): item
                for item in list_evidence(self._runtime, case_id)
            }
            unsupported_source_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if evidence_by_id.get(evidence_id, {}).get("source_type")
                != WINDOWS_EVENT_SOURCE_TYPE
            ]
            if unsupported_source_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Event analysis v1 only accepts raw "
                            "windows_event_log Evidence."
                        ),
                        details={
                            "content_type": "windows_event_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "unsupported_source_evidence_ids": unsupported_source_ids,
                            "native_evtx_not_consumed": True,
                            "commands_not_executed": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code="windows_event_source_type_invalid",
                    ),
                )
            native_evtx_ids = [
                evidence_id
                for evidence_id in requested_evidence_ids
                if Path(
                    str(
                        evidence_by_id[evidence_id].get("stored_rel_path")
                        or evidence_by_id[evidence_id].get("stored_abs_path")
                        or ""
                    )
                ).suffix.lower()
                == ".evtx"
            ]
            if native_evtx_ids:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Native EVTX requires a separately supervised conversion "
                            "path and is not consumed by this read-only analyzer."
                        ),
                        details={
                            "content_type": "windows_event_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "native_evtx_evidence_ids": native_evtx_ids,
                            "native_evtx_not_consumed": True,
                            "derived_artifacts_not_used_as_authority": True,
                            "commands_not_executed": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code="windows_event_native_evtx_unsupported",
                    ),
                )
            try:
                result = analyze_windows_events_scoped(
                    self._runtime,
                    case_id,
                    evidence_ids=tuple(requested_evidence_ids),
                    event_id_hints=tuple(normalized.event_id_hints),
                )
            except (
                OSError,
                UnicodeDecodeError,
                WindowsEventEvidenceNotFound,
                WindowsEventParseError,
                ValueError,
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Event analysis could not safely parse the "
                            "requested Evidence scope."
                        ),
                        details={
                            "content_type": "windows_event_analysis_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "native_evtx_not_consumed": True,
                            "commands_not_executed": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code="windows_event_analysis_failed",
                    ),
                )
            details = _windows_event_model_details(
                result,
                normalized,
                runtime_tool_call_id,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Windows Event analysis 在明确 Evidence Coverage 内得到 "
                        f"{details['query_match_count']} 个exact Event ID observation与 "
                        f"{details['security_observation_count']} 个candidate category；"
                        "结果不是confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=list(details["consumed_evidence_ids"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "staged_attachment_list":
            assert isinstance(normalized, StagedAttachmentListInput)
            result = self._attachment_service.list(
                case_id=case_id,
                limit=normalized.limit,
            )
            safe_result = _bounded_model_value(result, secret_values)
            if not isinstance(safe_result, dict):
                raise ToolRegistryError("Attachment list projection was invalid.")
            attachments = safe_result.get("attachments", [])
            if not isinstance(attachments, list):
                raise ToolRegistryError("Attachment list projection was invalid.")
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"当前 Case 有 {len(attachments)} 个 bounded staged attachment "
                        "records；只有 status=staged 的附件可开始导入。"
                    ),
                    details=safe_result,
                    evidence_refs=[
                        str(item["evidence_id"])
                        for item in attachments
                        if item.get("status") == "imported"
                        and str(item.get("evidence_id") or "").startswith("EV-")
                    ],
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "evidence_import_staged":
            assert isinstance(normalized, EvidenceImportStagedInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "evidence_import_staged requires a server-bound durable Runtime ToolCall."
                )
            try:
                result = self._attachment_service.import_staged(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                    secret_values=secret_values,
                )
            except (RuntimeAttachmentValidationError, RuntimeAttachmentConflict) as exc:
                audit_id = (
                    exc.audit_id
                    if isinstance(exc, RuntimeAttachmentValidationError)
                    else None
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Staged attachment import was rejected.",
                        details={
                            "content_type": "staged_attachment_import_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        audit_refs=[audit_id] if audit_id else [],
                        effects=(
                            _ATTACHMENT_IMPORT_EFFECTS
                            if audit_id
                            else SideEffects()
                        ),
                        error_code=(
                            exc.code
                            if isinstance(exc, RuntimeAttachmentValidationError)
                            else "runtime_attachment_conflict"
                        ),
                    ),
                )
            imported = result.get("import_result") or {}
            attachment = result["attachment"]
            evidence = result["evidence"]
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"Attachment {attachment['attachment_id']} is linked to "
                        f"Evidence {evidence['evidence_id']}."
                    ),
                    details=_bounded_model_value({
                        "content_type": "staged_attachment_import",
                        "advisory_only": False,
                        "confirmed_fact": True,
                        "source_tool_call_id": runtime_tool_call_id,
                        "attachment": {
                            key: attachment.get(key)
                            for key in (
                                "attachment_id",
                                "filename",
                                "sha256",
                                "size",
                                "status",
                                "claimed_source_type",
                                "evidence_id",
                            )
                        },
                        "evidence": {
                            key: evidence.get(key)
                            for key in (
                                "evidence_id",
                                "source_type",
                                "sha256",
                                "size",
                                "stored_rel_path",
                            )
                        },
                        "parser_status": imported.get("parser_status"),
                        "detected_format": imported.get("detected_format"),
                        "ioc_summary": _bounded_model_value(
                            imported.get("ioc_summary", {}),
                            secret_values,
                        ),
                        "raw_preview": _bounded_model_value(
                            imported.get("raw_preview", {}),
                            secret_values,
                        ),
                        "warnings": _bounded_model_value(
                            imported.get("warnings", []),
                            secret_values,
                        ),
                        "adopted": bool(result.get("adopted")),
                        "reused": bool(result.get("reused")),
                    }, secret_values),
                    evidence_refs=list(result["evidence_refs"]),
                    audit_refs=[str(result["audit_id"])],
                    effects=(
                        SideEffects()
                        if result.get("reused")
                        else _ATTACHMENT_IMPORT_EFFECTS
                    ),
                ),
            )

        if tool_name == RUNTIME_ATTACHMENT_BATCH_IMPORT:
            assert isinstance(normalized, EvidenceImportStagedBatchInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "evidence_import_staged_batch requires a server-bound "
                    "durable Runtime ToolCall."
                )
            try:
                result = self._attachment_service.import_staged_batch(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                    secret_values=secret_values,
                )
            except (RuntimeAttachmentValidationError, RuntimeAttachmentConflict) as exc:
                audit_id = (
                    exc.audit_id
                    if isinstance(exc, RuntimeAttachmentValidationError)
                    else None
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Staged attachment batch preflight was rejected; "
                            "no new Evidence batch execution started."
                        ),
                        details={
                            "content_type": "staged_attachment_batch_import_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        audit_refs=[audit_id] if audit_id else [],
                        effects=(
                            _ATTACHMENT_IMPORT_EFFECTS
                            if audit_id
                            else SideEffects()
                        ),
                        error_code=(
                            exc.code
                            if isinstance(exc, RuntimeAttachmentValidationError)
                            else "runtime_attachment_conflict"
                        ),
                    ),
                )

            outcome_unknown = result["status"] == "outcome_unknown"
            counts = result["counts"]
            return _validated_output(
                definition,
                _outcome(
                    status=(
                        ToolCallStatus.OUTCOME_UNKNOWN
                        if outcome_unknown
                        else ToolCallStatus.COMPLETED
                    ),
                    summary=(
                        "Staged attachment batch outcome is unknown; processing "
                        "stopped and remaining items were not started."
                        if outcome_unknown
                        else (
                            "Staged attachment batch processed "
                            f"{counts['imported']} imported, {counts['reused']} reused, "
                            f"{counts['rejected']} rejected."
                        )
                    ),
                    details=_bounded_model_value(
                        {
                            "content_type": "staged_attachment_batch_import",
                            "batch_status": result["batch_status"],
                            "counts": counts,
                            "results": result["results"],
                            "advisory_only": False,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                            "source_tool_call_id": runtime_tool_call_id,
                        },
                        secret_values,
                    ),
                    evidence_refs=list(result["evidence_refs"]),
                    audit_refs=list(result["audit_refs"]),
                    effects=(
                        _ATTACHMENT_IMPORT_EFFECTS
                        if result["mutated"]
                        else SideEffects()
                    ),
                    error_code=(
                        "tool_outcome_unknown"
                        if outcome_unknown
                        else None
                    ),
                ),
            )

        if tool_name == CONFIRMATION_REQUEST_TOOL:
            assert isinstance(normalized, ConfirmationRequestInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "confirmation_request requires a server-bound durable Runtime ToolCall."
                )
            try:
                result = self._confirmation_service.request(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                    secret_values=secret_values,
                )
            except (
                RuntimeConfirmationValidationError,
                RuntimeConfirmationConflict,
            ) as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Operator confirmation request was rejected.",
                        details={
                            "content_type": "operator_confirmation_request_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                        },
                        effects=SideEffects(),
                        error_code=(
                            exc.code
                            if isinstance(exc, RuntimeConfirmationValidationError)
                            else "runtime_confirmation_conflict"
                        ),
                    ),
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Operator confirmation is pending; stop calling domain tools "
                        "until the operator resolves it."
                    ),
                    details=_bounded_model_value(
                        {
                            "content_type": "operator_confirmation_request",
                            "confirmation": result["confirmation"],
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                            "source_tool_call_id": runtime_tool_call_id,
                        },
                        secret_values,
                    ),
                    evidence_refs=list(result["evidence_refs"]),
                    audit_refs=[str(result["audit_id"])],
                    effects=(
                        _CONFIRMATION_REQUEST_EFFECTS
                        if result["created"]
                        else SideEffects()
                    ),
                ),
            )

        if tool_name == CONFIRMATION_STATUS_READ_TOOL:
            assert isinstance(normalized, ConfirmationStatusReadInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "confirmation_status_read requires a server-bound durable "
                    "Runtime ToolCall."
                )
            try:
                result = self._confirmation_service.status_read(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                    secret_values=secret_values,
                )
            except (
                RuntimeConfirmationValidationError,
                RuntimeConfirmationConflict,
            ) as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Operator confirmation status could not be verified.",
                        details={
                            "content_type": "operator_confirmation_status_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                        },
                        effects=SideEffects(),
                        error_code=(
                            exc.code
                            if isinstance(exc, RuntimeConfirmationValidationError)
                            else "runtime_confirmation_conflict"
                        ),
                    ),
                )
            confirmation = result["confirmation"]
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"Operator confirmation {confirmation['confirmation_id']} "
                        f"is {confirmation['status']}."
                    ),
                    details=_bounded_model_value(
                        {
                            "content_type": "operator_confirmation_status",
                            "confirmation": confirmation,
                            "orphaned": bool(result["orphaned"]),
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                            **(
                                {"diagnostic": result["diagnostic"]}
                                if result.get("diagnostic")
                                else {}
                            ),
                        },
                        secret_values,
                    ),
                    evidence_refs=list(result["evidence_refs"]),
                    audit_refs=list(result["audit_refs"]),
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "notebook_summary":
            result = build_case_notebook(self._runtime, case_id)
            guidance = result.get("workflow_guidance", {})
            try:
                dossier = build_case_dossier_v2(self._runtime, case_id)
                delivery_readiness = dossier.get("delivery_readiness", {})
            except (OSError, ValueError, RuntimeError, TypeError):
                delivery_readiness = {
                    "schema_version": "traceusb.case_dossier.delivery_readiness.v2",
                    "case_id": case_id,
                    "status": "unavailable",
                    "stages": [],
                    "reason_codes": ["delivery_readiness_unavailable"],
                    "next_actions": [
                        {
                            "action_code": "operator_review_delivery",
                            "owner": "operator",
                        }
                    ],
                    "authority": "sequential_read_existing_trust_loaders",
                    "advisory": True,
                    "confirmed_fact": False,
                }
            details = _notebook_model_details(result, secret_values)
            details["delivery_readiness"] = _notebook_delivery_readiness_details(
                delivery_readiness,
                secret_values,
            )
            return _validated_output(definition, _outcome(
                summary=str(guidance.get("summary") or "已读取 Investigation Notebook。"),
                details=details,
                evidence_refs=_collect_evidence_refs(result),
                artifact_refs=_collect_artifact_refs(self._runtime, case_id, result),
                effects=_READ_EFFECTS,
            ))

        if tool_name == "timeline_read":
            assert isinstance(normalized, TimelineReadInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "timeline-read-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Timeline read was rejected because requested Evidence "
                            "did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "evidence_timeline_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="timeline_evidence_invalid",
                    ),
                )
            try:
                result = read_evidence_timeline(
                    self._runtime,
                    case_id,
                    evidence_ids=requested_evidence_ids,
                    source_types=normalized.source_types,
                    start_time=_parse_timeline_input_time(normalized.start_time),
                    end_time=_parse_timeline_input_time(normalized.end_time),
                    order=normalized.order,
                    limit=normalized.limit,
                )
            except (OSError, UnicodeDecodeError, ValueError):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Timeline read could not safely project the requested "
                            "Evidence/source/time scope."
                        ),
                        details={
                            "content_type": "evidence_timeline_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="timeline_read_failed",
                    ),
                )
            details = _bounded_model_value(result, secret_values)
            if not isinstance(details, dict):
                raise ToolRegistryError("Timeline read projection was invalid.")
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Timeline read在明确Evidence/source/time Coverage内返回 "
                        f"{details['returned_event_count']} / "
                        f"{details['matched_event_count']}个event observations；"
                        "结果不是confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "traceability_read":
            assert isinstance(normalized, TraceabilityReadInput)
            requested_evidence_ids = sorted(set(normalized.evidence_ids))
            preflight = self._evidence_gate.evaluate(
                case_id,
                runtime_tool_call_id or "traceability-read-preflight",
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=requested_evidence_ids,
                ),
            )
            if (
                sorted(preflight.evidence_refs) != requested_evidence_ids
                or preflight.warnings
            ):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Traceability read was rejected because requested "
                            "Evidence did not pass the current Case integrity gate."
                        ),
                        details={
                            "content_type": "evidence_traceability_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "gate_warnings": [
                                _model_text(value, secret_values, limit=256)
                                for value in preflight.warnings[:20]
                            ],
                        },
                        effects=_READ_EFFECTS,
                        error_code="traceability_evidence_invalid",
                    ),
                )
            try:
                result = read_evidence_traceability(
                    self._runtime,
                    case_id,
                    evidence_ids=requested_evidence_ids,
                    limit_per_relation=normalized.limit_per_relation,
                )
            except (OSError, UnicodeDecodeError, ValueError):
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Traceability read could not safely project the "
                            "requested Evidence linkage scope."
                        ),
                        details={
                            "content_type": "evidence_traceability_rejected",
                            "advisory_only": True,
                            "confirmed_fact": False,
                        },
                        effects=_READ_EFFECTS,
                        error_code="traceability_read_failed",
                    ),
                )
            details = _bounded_model_value(result, secret_values)
            if not isinstance(details, dict):
                raise ToolRegistryError(
                    "Traceability read projection was invalid."
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "Traceability read在明确Evidence authority内返回 "
                        f"{details['linkage_anchor_count']} / "
                        f"{details['anchor_count']}个存在当前store linkage的"
                        "Evidence anchors；结果不是incident attribution "
                        "confirmed fact。"
                    ),
                    details=details,
                    evidence_refs=requested_evidence_ids,
                    effects=_READ_EFFECTS,
                ),
            )

        if tool_name == "customer_request_pack_generate":
            assert isinstance(normalized, EmptyInput)
            result = save_customer_request_pack_artifact(self._runtime, case_id)
            budget = _ArtifactBudget()
            artifact_refs = [
                _artifact(
                    self._runtime,
                    case_id,
                    "customer_request_pack_markdown",
                    result.get("md_rel_path"),
                    result.get("md_sha256"),
                    budget,
                ),
                _artifact(
                    self._runtime,
                    case_id,
                    "customer_request_pack_json",
                    result.get("json_rel_path"),
                    result.get("json_sha256"),
                    budget,
                ),
            ]
            audit_refs = _audit_refs(result)
            if any(item is None for item in artifact_refs) or len(audit_refs) != 1:
                raise ToolRegistryError(
                    "Customer Request Pack artifact authority was incomplete."
                )
            pack = result.get("pack") if isinstance(result.get("pack"), dict) else {}
            items = pack.get("items") if isinstance(pack.get("items"), list) else []
            warnings = (
                pack.get("warnings")
                if isinstance(pack.get("warnings"), list)
                else []
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        "已生成 Customer Request Pack advisory artifact，包含 "
                        f"{len(items)} 个现场资料请求项。"
                    ),
                    details={
                        "content_type": "customer_request_pack",
                        "schema_version": pack.get("schema_version"),
                        "item_count": len(items),
                        "structured_field_action_count": sum(
                            isinstance(item, dict)
                            and isinstance(item.get("field_action"), dict)
                            for item in items
                        ),
                        "warning_count": len(warnings),
                        "advisory_only": True,
                        "confirmed_fact": False,
                        "creates_evidence": False,
                        "creates_claim": False,
                        "writes_graph": False,
                        "writes_tasks": False,
                    },
                    artifact_refs=artifact_refs,
                    audit_refs=audit_refs,
                    effects=_ARTIFACT_EFFECTS,
                ),
            )

        if tool_name == "investigation_review_generate":
            result = save_investigation_review_artifact(self._runtime, case_id)
            budget = _ArtifactBudget()
            explicit_refs = [
                _artifact(self._runtime, case_id, "investigation_review_json", result.get("json_rel_path"), result.get("json_sha256"), budget),
                _artifact(self._runtime, case_id, "investigation_review_md", result.get("md_rel_path"), result.get("md_sha256"), budget),
            ]
            return _validated_output(definition, _outcome(
                summary="已生成 Investigation Review artifact。",
                evidence_refs=_collect_evidence_refs(result),
                artifact_refs=[*explicit_refs, *_collect_artifact_refs(self._runtime, case_id, result, budget)],
                audit_refs=_audit_refs(result),
                effects=_ARTIFACT_EFFECTS,
            ))

        if tool_name == "final_report_draft_generate":
            assert isinstance(normalized, FinalReportDraftInput)
            result = save_final_report_draft_artifact(
                self._runtime,
                case_id,
                variant=normalized.variant,
            )
            budget = _ArtifactBudget()
            return _validated_output(definition, _outcome(
                summary=f"已生成 {result.get('variant', normalized.variant)} Final Report Draft artifact。",
                evidence_refs=_collect_evidence_refs(result),
                artifact_refs=[
                    _artifact(self._runtime, case_id, "final_report_draft_md", result.get("rel_path"), result.get("sha256"), budget),
                    *_collect_artifact_refs(self._runtime, case_id, result, budget),
                ],
                audit_refs=_audit_refs(result),
                effects=_ARTIFACT_EFFECTS,
            ))

        if tool_name == "final_report_export":
            assert isinstance(normalized, FinalReportExportInput)
            exporter = (
                save_final_report_draft_docx_artifact
                if normalized.format == "docx"
                else save_final_report_draft_pdf_artifact
            )
            result = exporter(
                self._runtime,
                case_id,
                variant=normalized.variant,
            )
            budget = _ArtifactBudget()
            return _validated_output(definition, _outcome(
                summary=(
                    f"已生成 {result.get('variant', normalized.variant)} "
                    f"Final Report {normalized.format.upper()} artifact。"
                ),
                details={
                    "content_type": "final_report_export",
                    "schema_version": result.get("schema_version"),
                    "report_id": result.get("report_id"),
                    "variant": result.get("variant"),
                    "format": normalized.format,
                    "size": result.get("size"),
                    "draft": True,
                    "confirmed_fact": False,
                },
                artifact_refs=[
                    _artifact(
                        self._runtime,
                        case_id,
                        f"final_report_{normalized.format}",
                        result.get("rel_path"),
                        result.get("sha256"),
                        budget,
                    )
                ],
                audit_refs=_audit_refs(result),
                effects=_ARTIFACT_EFFECTS,
            ))

        if tool_name == "case_evidence_bundle_generate":
            try:
                result = save_case_evidence_bundle(
                    self._runtime,
                    case_id,
                    max_copied_bytes=RUNTIME_BUNDLE_MAX_COPIED_BYTES,
                    max_item_count=RUNTIME_BUNDLE_MAX_ITEM_COUNT,
                    max_manifest_bytes=RUNTIME_BUNDLE_MAX_MANIFEST_BYTES,
                )
            except EvidenceBundleLimitError as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Case Evidence Bundle exceeded the bounded Runtime export policy.",
                        details={
                            "content_type": "case_evidence_bundle_rejected",
                            "reason_code": exc.code,
                            "actual": exc.actual,
                            "limit": exc.limit,
                            "raw_evidence_manifest_only": True,
                            "confirmed_fact": False,
                        },
                        effects=SideEffects(),
                        error_code=exc.code,
                    ),
                )
            except EvidenceBundleHygieneError:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Case Evidence Bundle credential hygiene rejected the export.",
                        details={
                            "content_type": "case_evidence_bundle_rejected",
                            "reason_code": "bundle_credential_hygiene_rejected",
                            "raw_evidence_manifest_only": True,
                            "confirmed_fact": False,
                        },
                        effects=SideEffects(),
                        error_code="bundle_credential_hygiene_rejected",
                    ),
                )
            budget = _ArtifactBudget()
            projected_artifacts = [
                _artifact(
                    self._runtime,
                    case_id,
                    "case_evidence_bundle_manifest_json",
                    result.get("manifest_json_rel_path"),
                    result.get("manifest_json_sha256"),
                    budget,
                ),
                _artifact(
                    self._runtime,
                    case_id,
                    "case_evidence_bundle_manifest_md",
                    result.get("manifest_md_rel_path"),
                    result.get("manifest_md_sha256"),
                    budget,
                ),
                _artifact(
                    self._runtime,
                    case_id,
                    "case_evidence_bundle_zip",
                    result.get("zip_rel_path"),
                    result.get("zip_sha256"),
                    budget,
                ),
            ]
            if any(item is None for item in projected_artifacts):
                raise ToolRegistryError(
                    "Case Evidence Bundle artifacts could not be revalidated."
                )
            artifacts = [
                item for item in projected_artifacts if item is not None
            ]
            manifest_only_count = int(result.get("manifest_only_count") or 0)
            return _validated_output(
                definition,
                _outcome(
                    summary="已生成 Case Evidence Bundle snapshot。",
                    details={
                        "content_type": "case_evidence_bundle",
                        "schema_version": str(result.get("schema_version") or ""),
                        "bundle_id": str(result.get("bundle_id") or ""),
                        "included_file_count": int(
                            result.get("included_file_count") or 0
                        ),
                        "manifest_only_count": manifest_only_count,
                        "evidence_manifest_summary": {
                            "total_count": manifest_only_count,
                            "raw_evidence_manifest_only": True,
                        },
                        "snapshot_semantics": "new_bundle_per_new_tool_call",
                        "confirmed_fact": False,
                    },
                    artifact_refs=artifacts,
                    audit_refs=_audit_refs(result),
                    effects=_ARTIFACT_EFFECTS,
                ),
            )

        if tool_name == WINDOWS_HOST_COLLECTION_TOOL_NAME:
            assert isinstance(normalized, EmptyInput)
            if not runtime_tool_call_id or not runtime_run_id:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Host Collection requires a durable Runtime "
                            "Run and ToolCall authority."
                        ),
                        details=_windows_host_collection_error_details(
                            error_code="windows_host_runtime_authority_missing",
                        ),
                        effects=_WINDOWS_HOST_COLLECTION_EFFECTS,
                        error_code="windows_host_runtime_authority_missing",
                    ),
                )
            try:
                result = collect_windows_host(
                    self._runtime,
                    case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                    command_runner=self._windows_host_command_runner,
                )
            except WindowsHostCollectionOutcomeUnknown as exc:
                snapshot = _bounded_model_value(exc.snapshot, secret_values)
                if not isinstance(snapshot, dict):
                    snapshot = {}
                evidence_refs, audit_refs = _existing_windows_host_refs(
                    self._runtime,
                    case_id,
                    snapshot,
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.OUTCOME_UNKNOWN,
                        summary=(
                            "Windows Host Collection crossed an uncertain "
                            "Command or durable-write boundary; do not retry the "
                            "same ToolCall automatically."
                        ),
                        details={
                            **_windows_host_collection_error_details(
                                error_code="tool_outcome_unknown",
                            ),
                            "recovery_snapshot": snapshot,
                        },
                        evidence_refs=evidence_refs,
                        audit_refs=audit_refs,
                        effects=_WINDOWS_HOST_COLLECTION_EFFECTS,
                        error_code="tool_outcome_unknown",
                    ),
                )
            except WindowsHostCollectionError as exc:
                status = (
                    ToolCallStatus.BLOCKED
                    if exc.code == "windows_host_platform_unsupported"
                    else ToolCallStatus.FAILED
                )
                snapshot = _bounded_model_value(exc.snapshot, secret_values)
                if not isinstance(snapshot, dict):
                    snapshot = {}
                evidence_refs, audit_refs = _existing_windows_host_refs(
                    self._runtime,
                    case_id,
                    snapshot,
                )
                details = _windows_host_collection_error_details(
                    error_code=exc.code,
                )
                if snapshot:
                    details["recovery_snapshot"] = snapshot
                return _validated_output(
                    definition,
                    _outcome(
                        status=status,
                        summary=(
                            "Windows Host Collection did not produce a canonical "
                            "structured snapshot."
                        ),
                        details=details,
                        evidence_refs=evidence_refs,
                        audit_refs=audit_refs,
                        effects=_WINDOWS_HOST_COLLECTION_EFFECTS,
                        error_code=exc.code,
                    ),
                )

            collection_status = str(
                result.get("collection_status") or "failed"
            )
            tool_status = (
                ToolCallStatus.FAILED
                if collection_status == "failed"
                else ToolCallStatus.COMPLETED
            )
            budget = _ArtifactBudget()
            artifacts = [
                artifact
                for artifact in (
                    _artifact(
                        self._runtime,
                        case_id,
                        str(item.get("artifact_type") or "windows_host_evidence"),
                        item.get("rel_path"),
                        item.get("sha256"),
                        budget,
                    )
                    for item in result.get("artifacts", [])
                    if isinstance(item, dict)
                )
                if artifact is not None
            ]
            details = _windows_host_collection_details(result, secret_values)
            return _validated_output(
                definition,
                _outcome(
                    status=tool_status,
                    summary=(
                        "Windows Host Collection completed a fixed process, TCP "
                        "connection, and service snapshot; results are advisory "
                        "and do not confirm host compromise."
                        if collection_status == "completed"
                        else (
                            "Windows Host Collection completed with partial "
                            "Coverage; failed collectors remain an Evidence gap."
                            if collection_status == "partial"
                            else (
                                "Windows Host Collection completed its known "
                                "failure path without a successful section."
                            )
                        )
                    ),
                    details=details,
                    evidence_refs=[
                        *result.get("evidence_refs", []),
                        *result.get("command_evidence_refs", []),
                    ],
                    artifact_refs=artifacts,
                    audit_refs=list(result.get("audit_refs", [])),
                    effects=_WINDOWS_HOST_COLLECTION_EFFECTS,
                    error_code=(
                        "windows_host_collection_failed"
                        if collection_status == "failed"
                        else None
                    ),
                ),
            )

        if tool_name == WINDOWS_PERSISTENCE_COLLECTION_TOOL_NAME:
            assert isinstance(normalized, EmptyInput)
            if not runtime_tool_call_id or not runtime_run_id:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=(
                            "Windows Persistence Collection requires a durable "
                            "Runtime Run and ToolCall authority."
                        ),
                        details=_windows_persistence_collection_error_details(
                            error_code=(
                                "windows_persistence_runtime_authority_missing"
                            ),
                        ),
                        effects=_WINDOWS_PERSISTENCE_COLLECTION_EFFECTS,
                        error_code=(
                            "windows_persistence_runtime_authority_missing"
                        ),
                    ),
                )
            try:
                result = collect_windows_persistence(
                    self._runtime,
                    case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    cancellation=tool_cancellation,
                    command_runner=self._windows_host_command_runner,
                )
            except WindowsPersistenceCollectionOutcomeUnknown as exc:
                snapshot = _bounded_model_value(
                    exc.snapshot,
                    secret_values,
                )
                if not isinstance(snapshot, dict):
                    snapshot = {}
                evidence_refs, audit_refs = (
                    _existing_windows_persistence_refs(
                        self._runtime,
                        case_id,
                        snapshot,
                    )
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.OUTCOME_UNKNOWN,
                        summary=(
                            "Windows Persistence Collection crossed an "
                            "uncertain Command or durable-write boundary; "
                            "do not retry the same ToolCall automatically."
                        ),
                        details={
                            **_windows_persistence_collection_error_details(
                                error_code="tool_outcome_unknown",
                            ),
                            "recovery_snapshot": snapshot,
                        },
                        evidence_refs=evidence_refs,
                        audit_refs=audit_refs,
                        effects=_WINDOWS_PERSISTENCE_COLLECTION_EFFECTS,
                        error_code="tool_outcome_unknown",
                    ),
                )
            except WindowsPersistenceCollectionError as exc:
                status = (
                    ToolCallStatus.BLOCKED
                    if exc.code
                    == "windows_persistence_platform_unsupported"
                    else ToolCallStatus.FAILED
                )
                snapshot = _bounded_model_value(
                    exc.snapshot,
                    secret_values,
                )
                if not isinstance(snapshot, dict):
                    snapshot = {}
                evidence_refs, audit_refs = (
                    _existing_windows_persistence_refs(
                        self._runtime,
                        case_id,
                        snapshot,
                    )
                )
                details = _windows_persistence_collection_error_details(
                    error_code=exc.code,
                )
                if snapshot:
                    details["recovery_snapshot"] = snapshot
                return _validated_output(
                    definition,
                    _outcome(
                        status=status,
                        summary=(
                            "Windows Persistence Collection did not produce "
                            "a canonical structured snapshot."
                        ),
                        details=details,
                        evidence_refs=evidence_refs,
                        audit_refs=audit_refs,
                        effects=_WINDOWS_PERSISTENCE_COLLECTION_EFFECTS,
                        error_code=exc.code,
                    ),
                )

            collection_status = str(
                result.get("collection_status") or "failed"
            )
            tool_status = (
                ToolCallStatus.FAILED
                if collection_status == "failed"
                else ToolCallStatus.COMPLETED
            )
            budget = _ArtifactBudget()
            artifacts = [
                artifact
                for artifact in (
                    _artifact(
                        self._runtime,
                        case_id,
                        str(
                            item.get("artifact_type")
                            or "windows_persistence_evidence"
                        ),
                        item.get("rel_path"),
                        item.get("sha256"),
                        budget,
                    )
                    for item in result.get("artifacts", [])
                    if isinstance(item, dict)
                )
                if artifact is not None
            ]
            details = _windows_persistence_collection_details(
                result,
                secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    status=tool_status,
                    summary=(
                        "Windows Persistence Collection completed the fixed "
                        "Scheduled Task, Startup Command, Run key and WMI "
                        "subscription snapshot; observations are advisory and "
                        "do not confirm host compromise."
                        if collection_status == "completed"
                        else (
                            "Windows Persistence Collection completed with "
                            "partial Coverage; failed collectors remain an "
                            "Evidence gap."
                            if collection_status == "partial"
                            else (
                                "Windows Persistence Collection completed its "
                                "known failure path without a successful section."
                            )
                        )
                    ),
                    details=details,
                    evidence_refs=[
                        *result.get("evidence_refs", []),
                        *result.get("command_evidence_refs", []),
                    ],
                    artifact_refs=artifacts,
                    audit_refs=list(result.get("audit_refs", [])),
                    effects=_WINDOWS_PERSISTENCE_COLLECTION_EFFECTS,
                    error_code=(
                        "windows_persistence_collection_failed"
                        if collection_status == "failed"
                        else None
                    ),
                ),
            )

        if tool_name == "windows_command_execute":
            assert isinstance(normalized, WindowsCommandExecuteInput)
            command_id = (
                runtime_command_id(runtime_tool_call_id)
                if runtime_tool_call_id
                else self._command_id_factory()
            )
            try:
                result = execute_command(
                    runtime=self._runtime,
                    case_id=case_id,
                    command_id=command_id,
                    command_text=normalized.command_text,
                    shell_type=normalized.shell_type,
                    timeout_seconds=normalized.timeout_seconds,
                    generated_by="codex_cli_runtime",
                    prompt_context_id=runtime_tool_call_id,
                    secret_values=secret_values,
                    cancellation=tool_cancellation,
                    policy_context=CommandPolicyContext(
                        source_type="runtime",
                        source_ref=runtime_tool_call_id or "",
                        source_run_id=runtime_run_id or "",
                        source_tool_call_id=runtime_tool_call_id or "",
                        target=normalized.target,
                        purpose=normalized.purpose,
                        evidence_ids=tuple(normalized.evidence_ids),
                        task_ids=tuple(normalized.task_ids),
                        policy_approval_id=normalized.policy_approval_id or "",
                    ),
                )
                uncertain = False
            except CommandActionApprovalRequired as exc:
                approval = exc.approval
                return _validated_output(definition, _outcome(
                    status=ToolCallStatus.COMPLETED,
                    summary=(
                        f"Action Approval {approval['approval_id']} is required; "
                        "the command was not executed. End this Run, resolve the "
                        "approval, then retry the exact action in a new Run."
                    ),
                    details={
                        "content_type": "policy_action_approval_request",
                        "executes_command": False,
                        "approval": {
                            "approval_id": approval["approval_id"],
                            "status": approval["status"],
                            "policy_version": approval["policy_version"],
                            "policy_profile": approval["policy_profile"],
                            "action_digest": approval["action_digest"],
                            "target": approval["target"],
                            "purpose": approval["purpose"],
                            "risk_tier": approval["risk_tier"],
                            "risk_categories": approval["risk_categories"],
                            "one_action": True,
                            "one_use": True,
                            "ttl_seconds": approval["ttl_seconds"],
                        },
                    },
                    audit_refs=list(exc.audit_refs),
                    effects=_POLICY_REQUEST_EFFECTS,
                ))
            except (
                ActionApprovalValidationError,
                ActionApprovalConflict,
                ActionApprovalOrphaned,
                ActionApprovalBusy,
                CommandPolicyContextInvalid,
            ) as exc:
                return _validated_output(definition, _outcome(
                    status=ToolCallStatus.FAILED,
                    summary=(
                        "Commercial 5A Policy rejected the command before process creation."
                    ),
                    details={
                        "content_type": "policy_action_rejected",
                        "executes_command": False,
                    },
                    effects=_POLICY_REQUEST_EFFECTS,
                    error_code=getattr(
                        exc,
                        "code",
                        "command_policy_context_invalid",
                    ),
                ))
            except ActionApprovalOutcomeUnknown as exc:
                return _validated_output(definition, _outcome(
                    status=ToolCallStatus.OUTCOME_UNKNOWN,
                    summary=(
                        "Action Approval state committed with uncertain Audit mirroring; "
                        "the command was not executed and must not be retried automatically."
                    ),
                    details={
                        "content_type": "policy_action_outcome_unknown",
                        "executes_command": False,
                        "approval_id": exc.approval_id,
                    },
                    effects=_POLICY_REQUEST_EFFECTS,
                    error_code=exc.code,
                ))
            except CommandPolicyExecutionUnknown as exc:
                return _validated_output(definition, _outcome(
                    status=ToolCallStatus.OUTCOME_UNKNOWN,
                    summary=(
                        "Command outcome is unknown after one-time approval consumption; "
                        "do not retry automatically."
                    ),
                    details={
                        "content_type": "policy_command_outcome_unknown",
                        "executes_command": True,
                        "approval_id": exc.approval_id,
                    },
                    effects=_COMMAND_EFFECTS,
                    error_code="tool_outcome_unknown",
                ))
            except CommandExecutionUncertain as exc:
                result = exc.result
                uncertain = True
            stdout_preview = build_command_output_preview(
                Path(result.stdout_abs_path),
                secret_values,
            )
            stderr_preview = build_command_output_preview(
                Path(result.stderr_abs_path),
                secret_values,
            )
            budget = _ArtifactBudget()
            artifacts = [
                _artifact(
                    self._runtime,
                    case_id,
                    "command_stdout",
                    result.stdout_rel_path,
                    _sha256_file(Path(result.stdout_abs_path)),
                    budget,
                ),
                _artifact(
                    self._runtime,
                    case_id,
                    "command_stderr",
                    result.stderr_rel_path,
                    _sha256_file(Path(result.stderr_abs_path)),
                    budget,
                ),
                _artifact(
                    self._runtime,
                    case_id,
                    "command_evidence",
                    result.evidence_rel_path,
                    _sha256_file(Path(result.evidence_abs_path)),
                    budget,
                ),
            ]
            return _validated_output(definition, _outcome(
                status=(
                    ToolCallStatus.OUTCOME_UNKNOWN
                    if uncertain
                    else ToolCallStatus.COMPLETED
                ),
                summary=(
                    "Command was interrupted after side effects may have started; "
                    "do not retry automatically."
                    if uncertain
                    else (
                        f"Command {result.command_id} completed with exit_code={result.exit_code}; "
                        f"Evidence {result.evidence_id}, output_sha256={result.output_sha256}."
                    )
                ),
                details={
                    "command_id": result.command_id,
                    "policy_approval_id": getattr(
                        result,
                        "policy_approval_id",
                        "",
                    ),
                    "policy_audit_ids": list(
                        getattr(result, "policy_audit_ids", ())
                    ),
                    **(
                        {"source_tool_call_id": runtime_tool_call_id}
                        if runtime_tool_call_id
                        else {}
                    ),
                    "disposition": getattr(result, "disposition", "completed"),
                    "exit_code": result.exit_code,
                    "output_sha256": result.output_sha256,
                    "stdout_rel_path": result.stdout_rel_path,
                    "stderr_rel_path": result.stderr_rel_path,
                    "evidence_rel_path": result.evidence_rel_path,
                    "stdout_preview": stdout_preview,
                    "stderr_preview": stderr_preview,
                },
                evidence_refs=[result.evidence_id],
                artifact_refs=artifacts,
                audit_refs=[
                    *([result.audit_id] if result.audit_id else []),
                    *getattr(result, "policy_audit_ids", ()),
                ],
                effects=_COMMAND_EFFECTS,
                error_code="tool_outcome_unknown" if uncertain else None,
            ))

        if tool_name == "claim_propose":
            assert isinstance(normalized, ClaimProposal)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "claim_propose requires a server-bound durable Runtime ToolCall."
                )
            projection = self._claim_service.propose(
                case_id=case_id,
                run_id=runtime_run_id,
                proposal_tool_call_id=runtime_tool_call_id,
                proposal=normalized,
                secret_values=secret_values,
            )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"Claim {projection.claim_id} was {projection.decision.value}; "
                        f"effective_classification="
                        f"{projection.effective_classification.value}."
                    ),
                    details={
                        "claim_projection": projection.model_dump(mode="json")
                    },
                    evidence_refs=projection.valid_evidence_ids,
                    audit_refs=[projection.audit_id],
                    effects=_CLAIM_EFFECTS,
                ),
            )

        if tool_name == "graph_hypothesis_commit":
            assert isinstance(normalized, GraphHypothesisCommitInput)
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    "graph_hypothesis_commit requires a server-bound durable Runtime ToolCall."
                )
            try:
                result = self._graph_service.commit(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=normalized.model_dump(mode="python"),
                )
            except RuntimeGraphValidationError as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=str(exc),
                        details={
                            "content_type": "graph_hypothesis_mutation",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code=exc.code,
                    ),
                )
            except RuntimeGraphConflict as exc:
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary=str(exc),
                        details={
                            "content_type": "graph_hypothesis_mutation",
                            "advisory_only": True,
                            "confirmed_fact": False,
                            "workflow_state_not_confirmed_fact": True,
                        },
                        effects=_READ_EFFECTS,
                        error_code="graph_state_conflict",
                    ),
                )
            return _validated_output(
                definition,
                _outcome(
                    summary=(
                        f"Hypothesis Claim {result['claim_id']} committed to Graph node "
                        f"{result['node_id']} as advisory / not confirmed fact."
                    ),
                    details={
                        "content_type": "graph_hypothesis_mutation",
                        **result,
                        "advisory_only": True,
                    },
                    evidence_refs=result["evidence_ids"],
                    audit_refs=[result["claim_audit_id"], result["audit_id"]],
                    effects=_GRAPH_EFFECTS,
                ),
            )

        if tool_name in {
            "task_create",
            "task_block",
            "task_resume",
            "task_transition",
        }:
            if not runtime_tool_call_id or not runtime_run_id:
                raise ToolRegistryError(
                    f"{tool_name} requires a server-bound durable Runtime ToolCall."
                )
            try:
                task_arguments = normalized.model_dump(mode="python")
                task_method = {
                    "task_create": self._task_service.create,
                    "task_block": self._task_service.block,
                    "task_resume": self._task_service.resume,
                    "task_transition": self._task_service.transition_lifecycle,
                }[tool_name]
                result = task_method(
                    case_id=case_id,
                    run_id=runtime_run_id,
                    tool_call_id=runtime_tool_call_id,
                    arguments=task_arguments,
                    secret_values=secret_values,
                )
            except (RuntimeTaskValidationError, RuntimeTaskConflict) as exc:
                error_code = (
                    exc.code
                    if isinstance(exc, RuntimeTaskValidationError)
                    else "runtime_task_conflict"
                )
                return _validated_output(
                    definition,
                    _outcome(
                        status=ToolCallStatus.FAILED,
                        summary="Task mutation was rejected without side effects.",
                        details={"advisory_only": True, "confirmed_fact": False},
                        effects=SideEffects(),
                        error_code=error_code,
                    ),
                )
            task = result["task"]
            from_status = result["from_status"]
            reason = str(task_arguments.get("reason") or "").strip()
            summary = (
                f"Task {task['task_id']} transitioned from "
                f"{from_status or 'none'} to {task['status']}."
            )
            if reason:
                summary += f" Reason: {reason}"
            return _validated_output(
                definition,
                _outcome(
                    summary=summary,
                    details={
                        "content_type": "workflow_task_mutation",
                        "advisory_only": True,
                        "confirmed_fact": False,
                        "task": task,
                        "from_status": result["from_status"],
                        "to_status": result["to_status"],
                        "reason": reason,
                        "source_tool_call_id": runtime_tool_call_id,
                        "workflow_state_not_confirmed_fact": True,
                    },
                    evidence_refs=result["evidence_refs"],
                    audit_refs=[result["audit_id"]],
                    effects=_TASK_EFFECTS,
                ),
            )

        raise ToolNotFound(
            f"Unknown durable tool: {_safe_identifier(tool_name, self.secret_values())}@"
            f"{_safe_identifier(tool_version, self.secret_values())}"
        )

    def _lookup(self, tool_name: str, tool_version: str) -> _ToolDefinition:
        for definition in self._definitions:
            manifest = definition.manifest
            if manifest.name == tool_name and manifest.version == tool_version:
                return definition
        raise ToolNotFound(
            f"Unknown durable tool: {_safe_identifier(tool_name, self.secret_values())}@"
            f"{_safe_identifier(tool_version, self.secret_values())}"
        )


def _build_definitions() -> tuple[_ToolDefinition, ...]:
    definitions = (
        _definition(
            "case_status_read",
            "读取当前 Case Status deterministic summary。",
            EmptyInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only; safe to repeat",
            "returns current Case Evidence refs only",
            "no additional audit for read",
        ),
        _definition(
            "evidence_search",
            (
                "按 IOC、IP 或 keyword 检索当前 Case Evidence；返回 bounded snippets、"
                "SHA256 与现有 Task/Command lineage，检索命中本身不是 confirmed fact。"
            ),
            EvidenceSearchInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only; safe to repeat",
            "returns current Case Evidence refs only",
            "no additional audit for read",
        ),
        _definition(
            "ioc_candidate_promote",
            (
                "把指定current-Case Evidence ioc_summary中的exact candidate提升为"
                "Graph ClueNode(status=candidate)。必须提供一个Evidence ID、closed "
                "IOC type与exact value；执行前Evidence integrity Gate，不接受任意"
                "node/edge/properties。该动作不查询reputation、不创建confirmed fact"
                "或incident attribution。"
            ),
            IocCandidatePromoteInput,
            ToolCategory.WRITE_CASE,
            _GRAPH_EFFECTS,
            "completed durable ToolCall replay returns the same promotion outcome",
            "current-Case Evidence and exact ioc_summary candidate required",
            "Graph candidate mutation and ioc.promoted_to_graph Audit commit together",
        ),
        _definition(
            CLOUD_EVIDENCE_TOOL_NAME,
            (
                "在current Case内准备一次客户预授权的raw UTF-8 Evidence excerpt。"
                "必须提供case-local authorization、exact Evidence ID、data category、"
                "byte range和purpose。ToolOutcome只返回opaque transfer metadata，"
                "不包含raw bytes；Gateway在provider egress前重新验证并最多注入一次。"
                "授权、发送与Audit state都不是confirmed fact。"
            ),
            EvidenceExcerptShareInput,
            ToolCategory.WRITE_CASE,
            _CLOUD_EVIDENCE_PREPARE_EFFECTS,
            "exact durable ToolCall replay returns the same prepared transfer",
            "current-Case Evidence, exact authorization scope and full SHA256 required",
            "prepare and provider-egress stages are audited without raw bytes",
        ),
        _definition(
            "staged_attachment_list",
            (
                "列出当前 Case 的 bounded staged attachment handles 与状态；"
                "不返回 host path 或文件正文。只有 status=staged 可开始导入。"
            ),
            StagedAttachmentListInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only; safe to repeat",
            "imported records expose only their current Evidence ID",
            "no additional audit for read",
        ),
        _definition(
            "evidence_import_staged",
            (
                "把当前 Case 中 server-issued staged attachment 导入为 Evidence；"
                "输入只接受 opaque attachment_id 与 closed source_type。"
            ),
            EvidenceImportStagedInput,
            ToolCategory.WRITE_CASE,
            _ATTACHMENT_IMPORT_EFFECTS,
            "durable claim and adoption; do not retry unknown outcomes",
            "created or reused Evidence must pass the current Case integrity gate",
            "service writes deterministic staged-import Audit",
        ),
        _definition(
            RUNTIME_ATTACHMENT_BATCH_IMPORT,
            (
                "按输入顺序导入当前 Case 的 1-8 个 opaque staged attachments；"
                "全批 preflight失败时不开始 Evidence batch execution，确定性 item "
                "rejection 显式返回 partial_failure，任一 unknown 立即停止且不得自动重试。"
            ),
            EvidenceImportStagedBatchInput,
            ToolCategory.WRITE_CASE,
            _ATTACHMENT_IMPORT_EFFECTS,
            "preflight then bounded sequential execution; do not retry unknown outcomes",
            (
                "top-level Evidence refs include only fully imported or reused items; "
                "unknown and not-started items require operator verification"
            ),
            "service writes deterministic per-item staged-import Audit",
        ),
        _definition(
            CONFIRMATION_REQUEST_TOOL,
            (
                "请求operator对一个bounded调查动作作approve/reject决定；成功后当前"
                "MCP session会被撤销，必须等待operator resolve并在下一Run读取状态。"
            ),
            ConfirmationRequestInput,
            ToolCategory.WRITE_CASE,
            _CONFIRMATION_REQUEST_EFFECTS,
            "deterministic request identity; completed replay must reapply the session barrier",
            (
                "optional Evidence refs must pass the current Case gate; operator "
                "decision remains workflow state and is not a confirmed fact"
            ),
            "service writes Confirmation row and deterministic request Audit",
        ),
        _definition(
            CONFIRMATION_STATUS_READ_TOOL,
            (
                "读取server-issued operator Confirmation的pending/approved/rejected"
                "状态；每次重新验证source ToolOutcome、Audit和current Evidence authority。"
            ),
            ConfirmationStatusReadInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read-only exact replay",
            "returns workflow direction only; never creates a confirmed fact",
            "read only; no new Audit",
        ),
        _definition(
            "notebook_summary",
            (
                "读取 Investigation Notebook advisory 聚合状态；不得把摘要或建议当作"
                " confirmed fact，confirmed Claim 必须使用 claim_propose 与明确 Evidence refs。"
            ),
            EmptyInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only; safe to repeat",
            "returns current Case refs without creating facts",
            "no additional audit for read",
        ),
        _definition(
            "timeline_read",
            (
                "在1–20个显式current Case Evidence scope内读取deterministic "
                "Investigation Timeline；支持source/time/order/limit，返回bounded "
                "per-event Evidence refs与Coverage，不返回absolute path/raw Evidence，"
                "不写artifact/Graph/Task/Audit/Claim。0 event只说明请求Coverage内"
                "没有Timeline projection，不证明历史活动不存在。"
            ),
            TimelineReadInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "traceability_read",
            (
                "以1–10个显式current Case Evidence为authority anchor读取"
                "deterministic Graph/Command/Task/Audit linkage；每类relation "
                "bounded，不返回absolute path、Command text/output、Raw Evidence、"
                "Audit details或Graph properties。linkage和0-linkage都只是当前"
                "store observation，不是incident attribution或absence proof。"
            ),
            TraceabilityReadInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "investigation_review_generate",
            "生成 deterministic Investigation Review artifact。",
            EmptyInput,
            ToolCategory.WRITE_ARTIFACT,
            _ARTIFACT_EFFECTS,
            "Coordinator idempotency key; do not repeat completed calls",
            "confirmed claims remain Evidence ID gated",
            "service writes report.review.saved audit",
        ),
        _definition(
            "final_report_draft_generate",
            "生成 deterministic Final Report Draft markdown artifact。",
            FinalReportDraftInput,
            ToolCategory.WRITE_ARTIFACT,
            _ARTIFACT_EFFECTS,
            "Coordinator idempotency key; do not repeat completed calls",
            "confirmed claims remain Evidence ID gated",
            "service writes report.final_draft.saved audit",
        ),
        _definition(
            "final_report_export",
            (
                "将current Case的deterministic Final Report导出为DOCX或PDF "
                "artifact；调用方不能指定路径、文件名、模板或Claim。"
            ),
            FinalReportExportInput,
            ToolCategory.WRITE_ARTIFACT,
            _ARTIFACT_EFFECTS,
            "Coordinator idempotency key; each new call creates a report snapshot",
            (
                "confirmed claims remain Evidence ID gated; the export creates no "
                "new Evidence authority"
            ),
            "service writes report.final_draft_docx.saved or report.final_draft_pdf.saved audit",
        ),
        _definition(
            "case_evidence_bundle_generate",
            (
                "生成current Case的delivery Evidence Bundle snapshot；包含report、"
                "audit export、derived artifact与Raw Evidence metadata manifest，"
                "但不复制Raw Evidence bytes。每个新ToolCall生成新snapshot；"
                "completed replay不得重复生成。"
            ),
            EmptyInput,
            ToolCategory.WRITE_ARTIFACT,
            _ARTIFACT_EFFECTS,
            "Coordinator idempotency key; each new call creates a snapshot",
            (
                "returns empty evidence_refs because the Tool creates no new Evidence "
                "authority; Raw Evidence remains manifest-only metadata"
            ),
            "service writes export.bundle.saved audit",
        ),
        _definition(
            "windows_command_execute",
            "在绑定 Case 中执行 Windows PowerShell 或 cmd command。",
            WindowsCommandExecuteInput,
            ToolCategory.COMMAND,
            _COMMAND_EFFECTS,
            "server generated command ID; do not repeat completed calls",
            "creates command Evidence and portable artifact refs",
            "service writes command.finished audit",
        ),
        _definition(
            "claim_propose",
            (
                "提交 Evidence-gated structured Claim；source_tool_call_ids 必须使用"
                "前序 Tool result details.source_tool_call_id，不接受自由 narrative 作为事实。"
                "对 incident attribution、independent security finding、negative observation "
                "或 control validation，必须提交完整 finding/category/disposition/coverage；"
                "0 hit 不得表述为无感染。"
            ),
            ClaimProposal,
            ToolCategory.WRITE_CASE,
            _CLAIM_EFFECTS,
            "deterministic Claim/Audit ID; do not repeat unknown outcomes",
            "confirmed requires valid Evidence observed in prior completed ToolCalls",
            "service writes agent.claim.proposed audit",
        ),
        _definition(
            "graph_hypothesis_commit",
            (
                "把当前 Run prior accepted、Evidence-backed hypothesis Claim 提交为"
                " unverified Graph Hypothesis；输入只接受 claim_id，不创建 confirmed fact。"
            ),
            GraphHypothesisCommitInput,
            ToolCategory.WRITE_CASE,
            _GRAPH_EFFECTS,
            "deterministic Graph/Audit identity; do not repeat unknown outcomes",
            "revalidates Claim authority and every current Case Evidence ref",
            "service writes agent.hypothesis.graph_committed audit",
        ),
        _definition(
            "task_create",
            (
                "创建 ready 或 blocking investigation Task；可为 blocking Task 提交完整"
                " structured field_action，供现场操作员执行与 Request Pack 展示。"
                "Field Action 只是 advisory workflow instruction，不是 Evidence 或 confirmed fact。"
            ),
            TaskCreateInput,
            ToolCategory.WRITE_CASE,
            _TASK_EFFECTS,
            "deterministic Task/Audit identity; do not repeat unknown outcomes",
            "optional related Evidence must pass current Case integrity gate",
            "service writes deterministic agent.task.created audit",
        ),
        _definition(
            "task_block",
            "把 ready/in_progress Task 置为 blocking status；不开放 terminal transition。",
            TaskBlockInput,
            ToolCategory.WRITE_CASE,
            _TASK_EFFECTS,
            "deterministic Audit identity; do not repeat unknown outcomes",
            "does not create Evidence or confirmed facts",
            "service writes deterministic agent.task.blocked audit",
        ),
        _definition(
            "task_resume",
            "使用完整性校验通过的新 Evidence 恢复 blocking Task。",
            TaskResumeInput,
            ToolCategory.WRITE_CASE,
            _TASK_EFFECTS,
            "deterministic Audit identity; do not repeat unknown outcomes",
            "new_evidence_id must pass current Case integrity gate",
            "service writes deterministic agent.task.resumed audit",
        ),
        _definition(
            "task_transition",
            (
                "启动或收口 Task；只允许受限 lifecycle edges。completed 必须引用"
                "完整 Case Evidence；failed/excluded 必须提供 reason。"
            ),
            TaskTransitionInput,
            ToolCategory.WRITE_CASE,
            _TASK_EFFECTS,
            "deterministic Audit identity; do not repeat unknown outcomes",
            "completed Evidence and optional failed/restart Evidence must pass current Case gate",
            "service writes deterministic agent.task.transitioned audit",
        ),
        _definition(
            "customer_request_pack_generate",
            (
                "把current Case的blocking Task与structured Field Action投影为"
                "deterministic Customer Request Pack Markdown/JSON artifacts。"
                "输入不接受path、模板、Task、Evidence或自由报告正文；产物只用于"
                "现场资料请求，是advisory workflow artifact，不创建Evidence、"
                "Claim、Graph、Task或confirmed fact。"
            ),
            EmptyInput,
            ToolCategory.WRITE_ARTIFACT,
            _ARTIFACT_EFFECTS,
            "Coordinator idempotency key; each new call creates a request-pack snapshot",
            "creates no Evidence authority; pack items remain advisory workflow instructions",
            "service writes report.request_pack.saved audit",
        ),
        _definition(
            "nat_trace_analyze",
            (
                "在显式 current Case Evidence scope 内执行 deterministic NAT Trace "
                "preview；v1 只接受 canonical raw firewall/router NAT/DHCP Evidence，"
                "返回 bounded matches/blockers/Coverage，不提交 Graph/Task/Audit，"
                "不把 match 自动升级为 confirmed fact。具体主机 Claim 必须使用该"
                "match 内的 evidence_refs，不能把 top-level Coverage refs 当作绑定。"
            ),
            NatTraceAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "triage_correlation_analyze",
            (
                "在显式 current Case Windows netstat/process Evidence scope 内"
                "对canonical IPv4 IOC hints执行deterministic preview；返回bounded "
                "matches/blockers/Coverage，不扫描全Case、不消费Command stdout、"
                "不提交Graph/Task/Audit。IOC值只是查询条件；具体connection/process "
                "Claim必须使用match内evidence_refs。"
            ),
            TriageCorrelationAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "pcap_analyze",
            (
                "在显式 current Case raw packet_capture Evidence scope 内执行 "
                "deterministic classic PCAP/PCAPNG header analysis；使用bounded "
                "IP/CIDR/port/protocol filters，返回capture Coverage与最多32个"
                "observations。不读取payload、不扫描全Case、不写Graph/Task/Audit/"
                "artifact。0-hit只表示成功解析的请求Coverage内未观察到，不能"
                "证明历史通信从未发生。"
            ),
            PcapAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "pcap_protocol_analyze",
            (
                "对一个显式current Case raw packet_capture Evidence启动locked "
                "TShark 4.6.7 local parser，按20,000-packet page返回bounded "
                "DNS/TLS/HTTP/TCP/UDP/ARP/ICMP/protocol与exact hint observations。"
                "模型不能提交path、CLI/filter/field/preference/resource；不返回raw "
                "packet/stream/payload/path/stderr，不写artifact/Graph/Task/Audit/"
                "Claim。0 observation只适用于completed page Coverage，不能证明"
                "历史通信、恶意性、感染或incident attribution不存在。"
            ),
            PcapProtocolAnalyzeInput,
            ToolCategory.READ,
            _PCAP_PROTOCOL_EFFECTS,
            "completed durable ToolCall replay never reruns the locked parser",
            "the requested packet_capture Evidence must pass current Case integrity gate",
            "no additional domain audit for read; Runtime ToolCall records external execution",
        ),
        _definition(
            "web_log_analyze",
            (
                "在显式 current Case raw web_log/auth_log Evidence scope 内执行 "
                "deterministic preview；返回bounded Coverage、heuristic findings与"
                "candidate correlations，不返回raw events，不写artifact/Graph/Task/"
                "Audit/Claim。auth_log必须显式提供assume_year；0-hit受Coverage约束。"
            ),
            WebLogAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "linux_triage_analyze",
            (
                "在显式current Case raw Linux process/network/cron/systemd/auth "
                "Evidence scope内执行deterministic offline triage；返回bounded "
                "Coverage、heuristic findings与advisory hypotheses，不返回raw "
                "observations/commands，不写artifact/Graph/Task/Audit/Claim。"
                "auth_log必须显式提供assume_year；0-hit受Coverage约束。"
            ),
            LinuxTriageAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "persistence_analyze",
            (
                "在显式current Case canonical Windows services/startup/run-key/"
                "scheduled-task Evidence scope内执行deterministic persistence "
                "preview；可用canonical IPv4/domain/process_name/SHA256 hints做"
                "exact observation query，并返回bounded Coverage、matches与"
                "heuristic hypotheses。不读取Graph或Command output，不返回raw "
                "records/commands，不写artifact/Graph/Task/Audit/Claim。"
            ),
            PersistenceAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "windows_evtx_parse",
            (
                "将一个显式current Case native .evtx windows_event_log Evidence通过"
                "vetted fixed Get-WinEvent collection转换为canonical JSON和event-level "
                "derived artifacts，并对正确Security context的4624/4625投影closed "
                "structured authentication fields。输入不接受path、PowerShell、script或"
                "任意Command；返回portable ArtifactRefs、existing Audit refs与bounded "
                "observations/Coverage，不返回Message、raw XML或authentication material，"
                "不创建Evidence/Claim/Graph/Task/Command或confirmed fact。"
            ),
            WindowsEvtxParseInput,
            ToolCategory.COMMAND,
            _EVTX_PARSE_EFFECTS,
            "completed durable ToolCall replay never reruns the fixed converter",
            "source Evidence must pass current Case path and SHA256 integrity gate",
            "existing conversion and parse Audits are returned; uncertainty is not retried",
        ),
        _definition(
            "windows_event_analyze",
            (
                "在显式current Case raw windows_event_log JSON/CSV Evidence scope内"
                "执行deterministic Windows Event analysis；可用bounded Event ID "
                "hints查询exact observations，并返回provider/channel-aware candidate "
                "categories与Coverage。不返回Message/XML/identity/path/command，"
                "不读取derived artifact，不转换native EVTX，不执行Command，也不写"
                "artifact/Graph/Task/Audit/Claim。"
            ),
            WindowsEventAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested and returned Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "file_sample_analyze",
            (
                "对一个显式current Case raw file_sample Evidence执行deterministic "
                "offline static analysis；返回SHA256/SHA1/MD5、bounded PE结构、"
                "strict RVA-mapped import DLL/symbol与export name/ordinal/forwarder、"
                "entropy、overlay/certificate-table metadata和bounded printable-"
                "string IOC candidates。不执行样本、不返回payload/完整strings/path，"
                "不调用YARA/杀毒/情报/LLM，不写artifact/Graph/Task/Audit/Claim。"
                "任何heuristic或candidate都不是恶意性、感染或incident attribution。"
            ),
            FileSampleAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "the requested file_sample Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            SAFE_ARCHIVE_TOOL_NAME,
            (
                "对一个显式current Case raw archive_file Evidence执行deterministic "
                "ZIP/ZIP64 single-disk structure inventory；返回bounded member "
                "path/type/size/method/CRC metadata、local-header/layout一致性、"
                "encryption、nested candidate、"
                "unsafe path与exact/casefold/Unicode collision Coverage。不读取member "
                "content、不提取/执行/递归/破解密码，不返回comment/extra/raw bytes/"
                "host path，不写Evidence/Artifact/Graph/Task/Audit/Claim。任何metadata、"
                "candidate、解析成功或0 member都不是恶意性、感染或incident attribution。"
            ),
            SafeArchiveInventoryInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "the requested archive_file Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            "dns_log_analyze",
            (
                "在1至8个显式current Case raw dns_log Evidence scope内离线解析"
                "bounded UTF-8 CSV/JSONL，返回Coverage、DNS query/answer aggregate、"
                "NXDOMAIN统计与canonical domain/IPv4 exact hint observations。"
                "不返回raw line/path，不调用DNS/WHOIS/情报/LLM，不写"
                "artifact/Graph/Task/Audit/Claim；query、answer、频率、NXDOMAIN、"
                "hint match与0-hit都不是恶意性、感染或incident attribution。"
            ),
            DnsLogAnalyzeInput,
            ToolCategory.READ,
            _READ_EFFECTS,
            "read_only durable ToolCall replay; safe to repeat",
            "all requested dns_log Evidence must pass current Case integrity gate",
            "no additional audit for read",
        ),
        _definition(
            WINDOWS_HOST_COLLECTION_TOOL_NAME,
            (
                "在current local Windows 10/11主机执行server-owned fixed read-only "
                "process、TCP connection与service采集。输入必须为空，模型不能提交"
                "command/script/path/host/filter/field/limit。Tool保留三个Command及raw "
                "Evidence/Audit，并生成可被triage_correlation_analyze和"
                "persistence_analyze消费的canonical structured Evidence。partial、"
                "row limit和权限缺口必须显式保留；采集成功或0行都不证明主机安全、"
                "感染或incident attribution。"
            ),
            EmptyInput,
            ToolCategory.COMMAND,
            _WINDOWS_HOST_COLLECTION_EFFECTS,
            "completed durable ToolCall replay never reruns fixed host collectors",
            "creates canonical process/network/service Evidence plus provenance manifest",
            "service writes Command Audits and deterministic windows_host_collection.completed Audit",
        ),
        _definition(
            WINDOWS_PERSISTENCE_COLLECTION_TOOL_NAME,
            (
                "在current local Windows 10/11主机执行server-owned fixed read-only "
                "Scheduled Task、Startup Command、Run/RunOnce Registry与"
                "root/subscription WMI permanent event subscription采集。输入必须"
                "为空，模型不能提交command/script/path/host/credential/namespace/"
                "filter/limit。Tool保留四个Command及raw Evidence/Audit，并生成"
                "canonical structured Evidence与provenance manifest。partial、"
                "row limit、loaded-hive best-effort和固定Coverage必须显式保留；"
                "存在或不存在Persistence observation都不证明恶意性、感染、主机"
                "安全或incident attribution。"
            ),
            EmptyInput,
            ToolCategory.COMMAND,
            _WINDOWS_PERSISTENCE_COLLECTION_EFFECTS,
            (
                "completed durable ToolCall replay never reruns fixed "
                "persistence collectors"
            ),
            (
                "creates canonical task/startup/run-key/WMI Evidence plus "
                "provenance manifest"
            ),
            (
                "service writes Command Audits and deterministic "
                "windows_persistence_collection.completed Audit"
            ),
        ),
        _definition(
            WINDOWS_AUTHENTICODE_TOOL_NAME,
            (
                "对一个显式current Case raw file_sample Evidence调用Windows内置"
                "PowerShell 5.1 + WinVerifyTrust执行cache-only embedded Authenticode "
                "验证。模型只能提交Evidence ID，不能提交path/script/PowerShell/"
                "WinTrust参数。返回bounded trust status、HRESULT、主签名者certificate "
                "metadata与current-host Coverage；不执行样本、不检查catalog/在线吊销/"
                "reputation，不返回raw/path，不写Case/Evidence/Artifact/Audit/Claim。"
                "valid不等于安全，not_signed不等于恶意。"
            ),
            WindowsAuthenticodeAnalyzeInput,
            ToolCategory.COMMAND,
            _WINDOWS_AUTHENTICODE_EFFECTS,
            (
                "completed durable ToolCall replay returns the original trust "
                "observation and never reruns WinVerifyTrust"
            ),
            (
                "the requested file_sample Evidence must pass current Case "
                "verified-handle integrity before and after native verification"
            ),
            "durable Runtime ToolCall/ToolOutcome only; no additional domain audit",
        ),
        _definition(
            IMAGE_OCR_TOOL_NAME,
            (
                "对一个显式current Case raw image_file Evidence调用Windows内置"
                "PowerShell 5.1 + Windows.Media.Ocr执行bounded离线PNG/JPEG文字与"
                "region识别。模型只能提交Evidence ID，不能提交path/language/script/"
                "decoder/option。返回text chunks、line/word rectangle、current-user "
                "recognizer language与OCR-derived IOC candidates；不返回raw image/"
                "host path，不联网、不下载模型，不写Case/Evidence/Artifact/Audit/"
                "Claim。OCR文字、candidate与0 hit均不是原图事实、恶意性或事件归因。"
            ),
            ImageOcrAnalyzeInput,
            ToolCategory.COMMAND,
            _IMAGE_OCR_EFFECTS,
            (
                "completed durable ToolCall replay returns the original OCR "
                "observation and never reruns Windows Media OCR"
            ),
            (
                "the requested image_file Evidence must pass current Case "
                "verified-handle, PNG/JPEG, byte, dimension and pixel gates "
                "before and after native OCR"
            ),
            "durable Runtime ToolCall/ToolOutcome only; no additional domain audit",
        ),
        _definition(
            REGISTRY_HIVE_TOOL_NAME,
            (
                "对一个显式current Case raw registry_hive Evidence使用固定Apache-2.0 "
                "python-registry source Tool Pack，在Windows Job Object约束的"
                "python -I -S子进程中执行bounded offline primary Hive解析。模型只能"
                "提交Evidence ID与1–8个exact logical key paths；root必须使用@ROOT，"
                "不能提交path/Python/script/Tool Pack/transaction log/resource参数。"
                "返回header/recovery、found/missing direct subkey/value、binary length/"
                "SHA256与Registry-string-derived IOC candidate。v1不应用LOG1/LOG2，"
                "不返回raw Hive/host path，不写Case/Evidence/Artifact/Audit/Claim；"
                "key、Run key、missing、0 hit和parser success均不是恶意性、感染、"
                "persistence或incident attribution结论。"
            ),
            RegistryHiveAnalyzeInput,
            ToolCategory.COMMAND,
            _REGISTRY_HIVE_EFFECTS,
            (
                "completed durable ToolCall replay returns the original Registry "
                "observation and never reruns the parser"
            ),
            (
                "the requested registry_hive Evidence, pinned Tool Pack, helper "
                "and request must pass integrity gates before and after parsing"
            ),
            "durable Runtime ToolCall/ToolOutcome only; no additional domain audit",
        ),
        _definition(
            YARA_X_TOOL_NAME,
            (
                "对一个显式current Case file_sample Evidence使用另一个显式"
                "yara_ruleset Evidence和固定YARA-X v1.19.0 Tool Pack执行bounded "
                "offline pattern scan。模型只能提交两个Evidence ID，不能提交path、"
                "inline rule、include、module data、external variable、namespace、"
                "CLI或resource参数。返回ruleset/engine provenance、matching rule、"
                "bounded meta/tag和string offset/length，不返回matched bytes、raw "
                "sample/rules或host path，不写Case/Evidence/Artifact/Audit/Claim。"
                "match/no-match、compiler success与0 hit均不是malware、安全性、感染"
                "或incident attribution结论。"
            ),
            YaraXScanInput,
            ToolCategory.COMMAND,
            _YARA_X_EFFECTS,
            (
                "completed durable ToolCall replay returns the original YARA-X "
                "observation and never reruns the engine"
            ),
            (
                "both requested Evidence, the deterministic Ruleset Pack and the "
                "pinned engine Tool Pack must pass before/after integrity gates"
            ),
            "durable Runtime ToolCall/ToolOutcome only; no additional domain audit",
        ),
    )
    return definitions


def _definition(
    name: str,
    description: str,
    input_model: type[BaseModel],
    category: ToolCategory,
    side_effects: SideEffects,
    idempotency_policy: str,
    evidence_policy: str,
    audit_policy: str,
) -> _ToolDefinition:
    input_schema = input_model.model_json_schema()
    output_schema = ToolOutcome.model_json_schema()
    return _ToolDefinition(
        manifest=ToolManifest(
            name=name,
            version=DURABLE_TOOL_VERSION,
            category=category,
            description=description,
            input_schema=input_schema,
            output_schema=output_schema,
            side_effects=side_effects,
            idempotency_policy=idempotency_policy,
            evidence_policy=evidence_policy,
            audit_policy=audit_policy,
        ),
        input_model=input_model,
        output_model=ToolOutcome,
    )


def _outcome(
    *,
    status: ToolCallStatus = ToolCallStatus.COMPLETED,
    summary: str,
    details: dict[str, Any] | None = None,
    evidence_refs: list[str] | None = None,
    artifact_refs: list[ArtifactRef] | None = None,
    audit_refs: list[str] | None = None,
    effects: SideEffects,
    error_code: str | None = None,
) -> ToolOutcome:
    payload: dict[str, Any] = {
        "status": status,
        "summary": summary,
        "details": details or {},
        "evidence_refs": evidence_refs or [],
        "artifact_refs": [
            item for item in (artifact_refs or []) if item is not None
        ],
        "audit_refs": audit_refs or [],
        "side_effects": effects,
    }
    if error_code is not None:
        payload["error_code"] = error_code
    return ToolOutcome(**payload)


def _evidence_search_model_details(
    result: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_results = result.get("results") if isinstance(result.get("results"), list) else []
    projected = [
        _evidence_search_result(item, secret_values)
        for item in raw_results[:MODEL_SEARCH_MAX_RESULTS]
        if isinstance(item, dict)
    ]
    total = result.get("total_matched_evidence", len(raw_results))
    total_matches = total if type(total) is int and total >= 0 else len(raw_results)
    service_truncated = result.get("truncated") is True
    model_truncated = len(raw_results) > len(projected) or total_matches > len(projected)
    source_type = result.get("source_type")
    return {
        "content_type": "evidence_search_results",
        "search_scope": "current_case",
        "query": _model_text(result.get("query"), secret_values, limit=512),
        "source_type": (
            _model_text(source_type, secret_values, limit=128)
            if source_type is not None
            else None
        ),
        "total_matched_evidence": total_matches,
        "returned_result_count": len(projected),
        "truncated": service_truncated or model_truncated,
        "model_results_truncated": model_truncated,
        "results": projected,
    }


def _nat_trace_model_details(
    result: dict[str, Any],
    request: NatTraceAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_matches = (
        result.get("matches")
        if isinstance(result.get("matches"), list)
        else []
    )
    raw_blockers = (
        result.get("blockers")
        if isinstance(result.get("blockers"), list)
        else []
    )
    consumed_refs = sorted(
        {
            str(value)
            for value in result.get("source_evidence_refs", [])
            if isinstance(value, str) and value
        }
    )
    matches: list[dict[str, Any]] = []
    for raw in raw_matches[:MODEL_NAT_TRACE_MAX_MATCHES]:
        if not isinstance(raw, dict):
            continue
        evidence_refs = [
            _model_text(value, secret_values, limit=256)
            for value in raw.get("evidence_refs", [])[:MODEL_NAT_TRACE_MAX_EVIDENCE_IDS]
            if isinstance(value, str) and value
        ]
        matched_observations = raw.get("matched_observations")
        time_delta_seconds = raw.get("time_delta_seconds")
        matches.append(
            {
                "downstream_host_ip": _model_text(
                    raw.get("downstream_host_ip"), secret_values, limit=128
                ),
                "hostname": _model_text(
                    raw.get("hostname"), secret_values, limit=256
                ),
                "mac": _model_text(raw.get("mac"), secret_values, limit=128),
                "user": _model_text(raw.get("user"), secret_values, limit=256),
                "department": _model_text(
                    raw.get("department"), secret_values, limit=256
                ),
                "asset_owner": _model_text(
                    raw.get("asset_owner"), secret_values, limit=256
                ),
                "router_interface": _model_text(
                    raw.get("router_interface"), secret_values, limit=128
                ),
                "foreign_ioc": _model_text(
                    raw.get("foreign_ioc"), secret_values, limit=256
                ),
                "public_egress_ip": _model_text(
                    raw.get("public_egress_ip"), secret_values, limit=128
                ),
                "protocol": _model_text(
                    raw.get("protocol"), secret_values, limit=32
                ),
                "confidence": _model_text(
                    raw.get("confidence"), secret_values, limit=32
                ),
                "matched_observations": (
                    matched_observations
                    if type(matched_observations) is int
                    and matched_observations >= 0
                    else 0
                ),
                "max_time_delta_seconds": (
                    time_delta_seconds
                    if type(time_delta_seconds) is int and time_delta_seconds >= 0
                    else None
                ),
                "evidence_refs": evidence_refs,
            }
        )
    blockers: list[dict[str, Any]] = []
    for raw in raw_blockers[:MODEL_NAT_TRACE_MAX_BLOCKERS]:
        if not isinstance(raw, dict):
            continue
        evidence_refs = raw.get("evidence_refs")
        if not isinstance(evidence_refs, list):
            evidence_refs = []
        blockers.append(
            {
                "type": _model_text(raw.get("type"), secret_values, limit=128),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=64
                ),
                "message": _model_text(
                    raw.get("message"), secret_values, limit=1_000
                ),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in evidence_refs[:MODEL_NAT_TRACE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
            }
        )
    return {
        "content_type": "nat_trace_analysis",
        "schema_version": "traceusb.nat_trace_analysis.v1",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_refs,
        "filters": {
            "foreign_ioc": _optional_model_text(
                request.foreign_ioc,
                secret_values,
                limit=256,
            ),
            "public_egress_ip": _optional_model_text(
                request.public_egress_ip,
                secret_values,
                limit=128,
            ),
            "router_interface": _optional_model_text(
                request.router_interface,
                secret_values,
                limit=128,
            ),
        },
        "time_window_minutes": request.time_window_minutes,
        "match_count": len(raw_matches),
        "returned_match_count": len(matches),
        "matches_truncated": len(raw_matches) > len(matches),
        "blocker_count": len(raw_blockers),
        "returned_blocker_count": len(blockers),
        "blockers_truncated": len(raw_blockers) > len(blockers),
        "matches": matches,
        "blockers": blockers,
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _triage_correlation_model_details(
    result: dict[str, Any],
    request: TriageCorrelationAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_matches = result.get("matches")
    if not isinstance(raw_matches, list):
        raw_matches = []
    raw_blockers = result.get("blockers")
    if not isinstance(raw_blockers, list):
        raw_blockers = []
    consumed_refs = sorted(
        {
            str(value)
            for value in result.get("source_evidence_refs", [])
            if isinstance(value, str) and value
        }
    )
    matches: list[dict[str, Any]] = []
    for raw in raw_matches[:MODEL_TRIAGE_CORRELATION_MAX_MATCHES]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("supporting_evidence_ids")
        if not isinstance(refs, list):
            refs = []
        matches.append(
            {
                "host_ip": _model_text(raw.get("host_ip"), secret_values, limit=128),
                "hostname": _model_text(raw.get("hostname"), secret_values, limit=256),
                "remote_ip": _model_text(raw.get("remote_ip"), secret_values, limit=128),
                "remote_port": _model_text(raw.get("remote_port"), secret_values, limit=32),
                "process_id": _model_text(raw.get("process_id"), secret_values, limit=32),
                "process_name": _model_text(
                    raw.get("process_name"), secret_values, limit=256
                ),
                "process_path": _model_text(
                    raw.get("process_path"), secret_values, limit=1_000
                ),
                "confidence": _model_text(
                    raw.get("confidence"), secret_values, limit=32
                ),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_TRIAGE_CORRELATION_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
            }
        )
    blockers: list[dict[str, Any]] = []
    for raw in raw_blockers[:MODEL_TRIAGE_CORRELATION_MAX_BLOCKERS]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        blockers.append(
            {
                "type": _model_text(raw.get("type"), secret_values, limit=128),
                "severity": _model_text(raw.get("severity"), secret_values, limit=64),
                "message": _model_text(raw.get("message"), secret_values, limit=1_000),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_TRIAGE_CORRELATION_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
            }
        )
    return {
        "content_type": "triage_correlation_analysis",
        "schema_version": "traceusb.triage_correlation_analysis.v1",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_refs,
        "ioc_ipv4s": [
            _model_text(value, secret_values, limit=128)
            for value in request.ioc_ipv4s
        ],
        "match_count": len(raw_matches),
        "returned_match_count": len(matches),
        "matches_truncated": len(raw_matches) > len(matches),
        "blocker_count": len(raw_blockers),
        "returned_blocker_count": len(blockers),
        "blockers_truncated": len(raw_blockers) > len(blockers),
        "matches": matches,
        "blockers": blockers,
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "ioc_values_are_query_hints": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _pcap_model_details(
    result: dict[str, Any],
    request: PcapAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("PCAP analysis projection was invalid.")
    projected.update(
        {
            "content_type": "pcap_analysis",
            "schema_version": "traceusb.pcap_analysis.v1",
            "requested_evidence_ids": [
                _model_text(value, secret_values, limit=256)
                for value in sorted(set(request.evidence_ids))
            ],
            "advisory_only": True,
            "confirmed_fact": False,
            "coverage_limited_to_requested_evidence": True,
            "payload_not_inspected": True,
            "no_match_is_not_historical_absence": True,
            "source_tool_call_id": runtime_tool_call_id,
        }
    )
    return projected


def _windows_host_collection_details(
    result: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_sections = result.get("sections")
    if not isinstance(raw_sections, list):
        raw_sections = []
    sections: list[dict[str, Any]] = []
    allowed_collectors = {"processes", "tcp_connections", "services"}
    allowed_statuses = {"completed", "failed"}
    for raw in raw_sections[:3]:
        if not isinstance(raw, dict):
            continue
        collector = str(raw.get("collector") or "")
        status = str(raw.get("status") or "")
        if collector not in allowed_collectors or status not in allowed_statuses:
            continue
        sections.append(
            {
                "collector": collector,
                "status": status,
                "error_code": _model_text(
                    raw.get("error_code"),
                    secret_values,
                    limit=128,
                ),
                "row_limit": _safe_nonnegative_int(raw.get("row_limit")),
                "row_count": _safe_nonnegative_int(raw.get("row_count")),
                "has_more": raw.get("has_more") is True,
                "observed_at": _model_text(
                    raw.get("observed_at"),
                    secret_values,
                    limit=64,
                ),
                "evidence_id": _model_text(
                    raw.get("evidence_id"),
                    secret_values,
                    limit=256,
                ),
                "source_type": _model_text(
                    raw.get("source_type"),
                    secret_values,
                    limit=128,
                ),
                "source_command_id": _model_text(
                    raw.get("source_command_id"),
                    secret_values,
                    limit=256,
                ),
                "source_command_evidence_id": _model_text(
                    raw.get("source_command_evidence_id"),
                    secret_values,
                    limit=256,
                ),
            }
        )
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, dict):
        raw_coverage = {}
    raw_limitations = result.get("limitations")
    if not isinstance(raw_limitations, list):
        raw_limitations = []
    return {
        "content_type": "windows_host_collection",
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "collection_id": _model_text(
            result.get("collection_id"),
            secret_values,
            limit=128,
        ),
        "host_name": _model_text(
            result.get("host_name"),
            secret_values,
            limit=255,
        ),
        "observed_start": _model_text(
            result.get("observed_start"),
            secret_values,
            limit=64,
        ),
        "observed_end": _model_text(
            result.get("observed_end"),
            secret_values,
            limit=64,
        ),
        "collection_status": _model_text(
            result.get("collection_status"),
            secret_values,
            limit=32,
        ),
        "sections": sections,
        "coverage": {
            "requested_collectors": _safe_nonnegative_int(
                raw_coverage.get("requested_collectors")
            ),
            "completed_collectors": _safe_nonnegative_int(
                raw_coverage.get("completed_collectors")
            ),
            "failed_collectors": _safe_nonnegative_int(
                raw_coverage.get("failed_collectors")
            ),
            "row_limit_reached": raw_coverage.get("row_limit_reached") is True,
            "tcp_only": True,
        },
        "limitations": [
            _model_text(value, secret_values, limit=128)
            for value in raw_limitations[:16]
            if isinstance(value, str)
        ],
        "adopted": result.get("adopted") is True,
        "snapshot_only": True,
        "remote_execution": False,
        "credential_use": False,
        "host_state_changed": False,
        "raw_command_output_returned": False,
        "raw_stderr_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _windows_host_collection_error_details(
    *,
    error_code: str,
) -> dict[str, Any]:
    return {
        "content_type": "windows_host_collection_rejected",
        "schema_version": WINDOWS_HOST_COLLECTION_SCHEMA,
        "error_code": error_code,
        "raw_command_output_returned": False,
        "raw_stderr_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _windows_persistence_collection_details(
    result: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_sections = result.get("sections")
    if not isinstance(raw_sections, list):
        raw_sections = []
    allowed_collectors = {
        "scheduled_tasks",
        "startup_commands",
        "run_keys",
        "wmi_persistence",
    }
    sections: list[dict[str, Any]] = []
    for raw in raw_sections[:4]:
        if not isinstance(raw, dict):
            continue
        collector = str(raw.get("collector") or "")
        status = str(raw.get("status") or "")
        if (
            collector not in allowed_collectors
            or status not in {"completed", "failed"}
        ):
            continue
        sections.append(
            {
                "collector": collector,
                "status": status,
                "error_code": _model_text(
                    raw.get("error_code"),
                    secret_values,
                    limit=128,
                ),
                "row_limit": _safe_nonnegative_int(
                    raw.get("row_limit")
                ),
                "row_count": _safe_nonnegative_int(
                    raw.get("row_count")
                ),
                "has_more": raw.get("has_more") is True,
                "observed_at": _model_text(
                    raw.get("observed_at"),
                    secret_values,
                    limit=64,
                ),
                "evidence_id": _model_text(
                    raw.get("evidence_id"),
                    secret_values,
                    limit=256,
                ),
                "source_type": _model_text(
                    raw.get("source_type"),
                    secret_values,
                    limit=128,
                ),
                "source_command_id": _model_text(
                    raw.get("source_command_id"),
                    secret_values,
                    limit=256,
                ),
                "source_command_evidence_id": _model_text(
                    raw.get("source_command_evidence_id"),
                    secret_values,
                    limit=256,
                ),
                "command_audit_id": _model_text(
                    raw.get("command_audit_id"),
                    secret_values,
                    limit=256,
                ),
            }
        )
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, dict):
        raw_coverage = {}
    raw_limitations = result.get("limitations")
    if not isinstance(raw_limitations, list):
        raw_limitations = []
    return {
        "content_type": "windows_persistence_collection",
        "schema_version": WINDOWS_PERSISTENCE_COLLECTION_SCHEMA,
        "collection_id": _model_text(
            result.get("collection_id"),
            secret_values,
            limit=128,
        ),
        "host_name": _model_text(
            result.get("host_name"),
            secret_values,
            limit=255,
        ),
        "observed_start": _model_text(
            result.get("observed_start"),
            secret_values,
            limit=64,
        ),
        "observed_end": _model_text(
            result.get("observed_end"),
            secret_values,
            limit=64,
        ),
        "collection_status": _model_text(
            result.get("collection_status"),
            secret_values,
            limit=32,
        ),
        "sections": sections,
        "coverage": {
            "requested_collectors": _safe_nonnegative_int(
                raw_coverage.get("requested_collectors")
            ),
            "completed_collectors": _safe_nonnegative_int(
                raw_coverage.get("completed_collectors")
            ),
            "failed_collectors": _safe_nonnegative_int(
                raw_coverage.get("failed_collectors")
            ),
            "row_limit_reached": (
                raw_coverage.get("row_limit_reached") is True
            ),
            "run_keys_loaded_hives_best_effort": True,
            "wmi_namespace": "root\\subscription",
        },
        "limitations": [
            _model_text(value, secret_values, limit=128)
            for value in raw_limitations[:20]
            if isinstance(value, str)
        ],
        "adopted": result.get("adopted") is True,
        "snapshot_only": True,
        "remote_execution": False,
        "credential_use": False,
        "host_state_changed": False,
        "raw_command_output_returned": False,
        "raw_stderr_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _windows_persistence_collection_error_details(
    *,
    error_code: str,
) -> dict[str, Any]:
    return {
        "content_type": "windows_persistence_collection_rejected",
        "schema_version": WINDOWS_PERSISTENCE_COLLECTION_SCHEMA,
        "error_code": error_code,
        "raw_command_output_returned": False,
        "raw_stderr_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _existing_windows_persistence_refs(
    runtime: RuntimePaths,
    case_id: str,
    snapshot: dict[str, Any],
) -> tuple[list[str], list[str]]:
    raw_sections = snapshot.get("sections")
    if not isinstance(raw_sections, list):
        raw_sections = []
    evidence_candidates = [
        str(item.get("source_command_evidence_id") or "")
        for item in raw_sections[:4]
        if isinstance(item, dict)
    ]
    raw_possible_evidence = snapshot.get("possible_evidence_ids")
    if isinstance(raw_possible_evidence, list):
        evidence_candidates.extend(
            str(value)
            for value in raw_possible_evidence[:5]
            if isinstance(value, str)
        )
    audit_candidates = [
        str(item.get("command_audit_id") or "")
        for item in raw_sections[:4]
        if isinstance(item, dict)
    ]
    possible_audit = str(snapshot.get("possible_audit_id") or "")
    if possible_audit:
        audit_candidates.append(possible_audit)
    try:
        existing_evidence = {
            str(item.get("evidence_id") or "")
            for item in list_evidence(runtime, case_id)
        }
        existing_audits = {
            str(item.get("audit_id") or "")
            for item in list_audit_events(runtime, case_id)
        }
    except Exception:
        return [], []
    return (
        [
            value
            for value in dict.fromkeys(evidence_candidates)
            if value and value in existing_evidence
        ],
        [
            value
            for value in dict.fromkeys(audit_candidates)
            if value and value in existing_audits
        ],
    )


def _existing_windows_host_refs(
    runtime: RuntimePaths,
    case_id: str,
    snapshot: dict[str, Any],
) -> tuple[list[str], list[str]]:
    raw_sections = snapshot.get("sections")
    if not isinstance(raw_sections, list):
        raw_sections = []
    evidence_candidates = [
        str(item.get("source_command_evidence_id") or "")
        for item in raw_sections[:3]
        if isinstance(item, dict)
    ]
    raw_possible_evidence = snapshot.get("possible_evidence_ids")
    if isinstance(raw_possible_evidence, list):
        evidence_candidates.extend(
            str(value)
            for value in raw_possible_evidence[:4]
            if isinstance(value, str)
        )
    audit_candidates = [
        str(item.get("command_audit_id") or "")
        for item in raw_sections[:3]
        if isinstance(item, dict)
    ]
    possible_audit = str(snapshot.get("possible_audit_id") or "")
    if possible_audit:
        audit_candidates.append(possible_audit)
    try:
        existing_evidence = {
            str(item.get("evidence_id") or "")
            for item in list_evidence(runtime, case_id)
        }
        existing_audits = {
            str(item.get("audit_id") or "")
            for item in list_audit_events(runtime, case_id)
        }
    except Exception:
        return [], []
    return (
        [
            value
            for value in dict.fromkeys(evidence_candidates)
            if value and value in existing_evidence
        ],
        [
            value
            for value in dict.fromkeys(audit_candidates)
            if value and value in existing_audits
        ],
    )


def _pcap_protocol_error_details(
    request: PcapProtocolAnalyzeInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    engine_version: str = TSHARK_TOOLPACK_VERSION,
    pack_manifest_sha256: str = "",
    stdout_bytes: int = 0,
    stderr_bytes: int = 0,
    partial_rows_discarded: int = 0,
    gate_warnings: list[str] | None = None,
) -> dict[str, Any]:
    page_end = min(
        request.packet_start + PCAP_PROTOCOL_PAGE_SIZE - 1,
        PCAP_PROTOCOL_MAX_PACKET_INDEX,
    )
    read_endpoint = min(
        page_end + 1,
        PCAP_PROTOCOL_SENTINEL_PACKET_INDEX,
    )
    return {
        "content_type": "pcap_protocol_analysis_rejected",
        "schema_version": PCAP_PROTOCOL_SCHEMA_VERSION,
        "requested_evidence_id": request.evidence_id,
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": error_code,
        "engine_version": engine_version,
        "pack_manifest_sha256": pack_manifest_sha256,
        "page_request": {
            "packet_start": request.packet_start,
            "page_size": PCAP_PROTOCOL_PAGE_SIZE,
            "page_end": page_end,
            "read_endpoint": read_endpoint,
        },
        "captured_stdout_bytes": max(0, stdout_bytes),
        "captured_stderr_bytes": max(0, stderr_bytes),
        "partial_rows_discarded": max(0, partial_rows_discarded),
        "gate_warnings": list((gate_warnings or [])[:20]),
        "partial_results_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "raw_stderr_returned": False,
        "raw_packet_returned": False,
        "raw_stream_returned": False,
    }


def _file_sample_model_details(
    result: dict[str, Any],
    request: FileSampleAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    # PE import symbols add one bounded nested layer beyond the generic Tool
    # projection. Keep the global default unchanged and opt this deterministic
    # parser result into the exact extra depth required for symbol fields.
    projected = _bounded_model_value(result, secret_values, max_depth=7)
    if not isinstance(projected, dict):
        raise ToolRegistryError("File-sample analysis projection was invalid.")
    projected.update(
        {
            "content_type": "file_sample_analysis",
            "schema_version": FILE_SAMPLE_ANALYSIS_SCHEMA,
            "requested_evidence_ids": [
                _model_text(request.evidence_id, secret_values, limit=256)
            ],
            "consumed_evidence_ids": [
                _model_text(request.evidence_id, secret_values, limit=256)
            ],
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "incident_attribution": False,
            "sample_executed": False,
            "external_lookup_performed": False,
            "coverage_limited_to_requested_evidence": True,
            "raw_payload_not_returned": True,
            "host_path_not_returned": True,
            "authenticode_validity_not_checked": True,
            "candidate_iocs_are_not_reputation": True,
            "source_tool_call_id": runtime_tool_call_id,
        }
    )
    return projected


def _windows_authenticode_model_details(
    result: dict[str, Any],
    request: WindowsAuthenticodeAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError(
            "Windows Authenticode analysis projection was invalid."
        )
    evidence_id = _model_text(request.evidence_id, secret_values, limit=256)
    projected.update(
        {
            "content_type": "windows_authenticode_analysis",
            "schema_version": WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "source_tool_call_id": runtime_tool_call_id,
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "sample_executed": False,
            "external_lookup_performed": False,
            "network_retrieval_disabled": True,
            "revocation_checked": False,
            "catalog_signature_checked": False,
            "primary_signature_only": True,
            "raw_payload_not_returned": True,
            "host_path_not_returned": True,
        }
    )
    return projected


def _windows_authenticode_error_details(
    request: WindowsAuthenticodeAnalyzeInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    secret_values: tuple[str, ...],
    stdout_bytes: int = 0,
    stderr_bytes: int = 0,
    gate_warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content_type": "windows_authenticode_analysis_rejected",
        "schema_version": WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [
            _model_text(request.evidence_id, secret_values, limit=256)
        ],
        "consumed_evidence_ids": [],
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": _model_text(error_code, secret_values, limit=128),
        "captured_stdout_bytes": max(0, int(stdout_bytes)),
        "captured_stderr_bytes": max(0, int(stderr_bytes)),
        "gate_warnings": [
            _model_text(value, secret_values, limit=256)
            for value in (gate_warnings or [])[:20]
        ],
        "partial_result_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "external_lookup_performed": False,
        "raw_payload_not_returned": True,
        "host_path_not_returned": True,
    }


def _image_ocr_model_details(
    result: dict[str, Any],
    request: ImageOcrAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("Image OCR analysis projection was invalid.")
    evidence_id = _model_text(request.evidence_id, secret_values, limit=256)
    projected.update(
        {
            "content_type": "image_ocr_analysis",
            "schema_version": IMAGE_OCR_ANALYSIS_SCHEMA,
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "source_tool_call_id": runtime_tool_call_id,
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "external_lookup_performed": False,
            "network_used": False,
            "raw_image_not_returned": True,
            "host_path_not_returned": True,
            "ocr_text_is_not_original_image_fact": True,
            "ioc_candidates_are_ocr_derived": True,
            "zero_text_is_not_absence_proof": True,
        }
    )
    return projected


def _image_ocr_error_details(
    request: ImageOcrAnalyzeInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    secret_values: tuple[str, ...],
    stdout_bytes: int = 0,
    stderr_bytes: int = 0,
    gate_warnings: list[str] | None = None,
    available_languages: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content_type": "image_ocr_analysis_rejected",
        "schema_version": IMAGE_OCR_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [
            _model_text(request.evidence_id, secret_values, limit=256)
        ],
        "consumed_evidence_ids": [],
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": _model_text(error_code, secret_values, limit=128),
        "captured_stdout_bytes": max(0, int(stdout_bytes)),
        "captured_stderr_bytes": max(0, int(stderr_bytes)),
        "available_recognizer_languages": [
            _model_text(value, secret_values, limit=64)
            for value in (available_languages or [])[:32]
        ],
        "gate_warnings": [
            _model_text(value, secret_values, limit=256)
            for value in (gate_warnings or [])[:20]
        ],
        "partial_result_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "raw_image_not_returned": True,
        "host_path_not_returned": True,
        "ocr_text_is_not_original_image_fact": True,
        "ioc_candidates_are_ocr_derived": True,
    }


def _registry_hive_model_details(
    result: dict[str, Any],
    request: RegistryHiveAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("Registry Hive analysis projection was invalid.")
    evidence_id = _model_text(request.evidence_id, secret_values, limit=256)
    projected.update(
        {
            "content_type": "registry_hive_analysis",
            "schema_version": REGISTRY_HIVE_ANALYSIS_SCHEMA,
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "requested_key_paths": [
                _model_text(value, secret_values, limit=512)
                for value in request.key_paths
            ],
            "source_tool_call_id": runtime_tool_call_id,
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "persistence_confirmed": False,
            "incident_attribution": False,
            "external_lookup_performed": False,
            "network_used": False,
            "transaction_logs_applied": False,
            "raw_hive_not_returned": True,
            "raw_binary_values_not_returned": True,
            "host_path_not_returned": True,
            "internal_hive_path_not_returned": True,
            "missing_key_is_not_absence_proof": True,
            "registry_observation_is_not_malware_verdict": True,
        }
    )
    return projected


def _registry_hive_error_details(
    request: RegistryHiveAnalyzeInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    secret_values: tuple[str, ...],
    stdout_bytes: int = 0,
    stderr_bytes: int = 0,
    peak_private_commit_bytes: int = 0,
    gate_warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content_type": "registry_hive_analysis_rejected",
        "schema_version": REGISTRY_HIVE_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [
            _model_text(request.evidence_id, secret_values, limit=256)
        ],
        "consumed_evidence_ids": [],
        "requested_key_paths": [
            _model_text(value, secret_values, limit=512)
            for value in request.key_paths
        ],
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": _model_text(error_code, secret_values, limit=128),
        "engine_commit": REGISTRY_HIVE_ENGINE_COMMIT,
        "helper_sha256": REGISTRY_HIVE_HELPER_SHA256,
        "captured_stdout_bytes": max(0, int(stdout_bytes)),
        "captured_stderr_bytes": max(0, int(stderr_bytes)),
        "peak_private_commit_bytes": max(
            0,
            int(peak_private_commit_bytes),
        ),
        "gate_warnings": [
            _model_text(value, secret_values, limit=256)
            for value in (gate_warnings or [])[:20]
        ],
        "partial_result_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "persistence_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "transaction_logs_applied": False,
        "raw_hive_not_returned": True,
        "raw_binary_values_not_returned": True,
        "host_path_not_returned": True,
        "internal_hive_path_not_returned": True,
        "missing_key_is_not_absence_proof": True,
        "registry_observation_is_not_malware_verdict": True,
    }


def _yara_x_model_details(
    result: dict[str, Any],
    request: YaraXScanInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("YARA-X scan projection was invalid.")
    sample_id = _model_text(
        request.sample_evidence_id,
        secret_values,
        limit=256,
    )
    ruleset_id = _model_text(
        request.ruleset_evidence_id,
        secret_values,
        limit=256,
    )
    projected.update(
        {
            "content_type": "yara_x_scan",
            "schema_version": YARA_X_SCAN_SCHEMA,
            "requested_evidence_ids": [sample_id, ruleset_id],
            "consumed_evidence_ids": [sample_id, ruleset_id],
            "source_tool_call_id": runtime_tool_call_id,
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "host_infection_confirmed": False,
            "incident_attribution": False,
            "sample_executed": False,
            "network_used": False,
            "external_lookup_performed": False,
            "raw_sample_not_returned": True,
            "raw_rules_not_returned": True,
            "matched_bytes_not_returned": True,
            "host_path_not_returned": True,
            "rule_match_is_not_malware_verdict": True,
            "no_match_is_not_safety_or_absence_proof": True,
            "ruleset_provenance_is_operator_declaration": True,
            "license_legality_not_verified": True,
            "partial_result_returned": False,
        }
    )
    return projected


def _yara_x_error_details(
    request: YaraXScanInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    secret_values: tuple[str, ...],
    stdout_bytes: int = 0,
    stderr_bytes: int = 0,
    peak_private_commit_bytes: int = 0,
    pack_manifest_sha256: str = "",
    ruleset_pack_sha256: str = "",
    gate_warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content_type": "yara_x_scan_rejected",
        "schema_version": YARA_X_SCAN_SCHEMA,
        "requested_evidence_ids": [
            _model_text(
                request.sample_evidence_id,
                secret_values,
                limit=256,
            ),
            _model_text(
                request.ruleset_evidence_id,
                secret_values,
                limit=256,
            ),
        ],
        "consumed_evidence_ids": [],
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": _model_text(error_code, secret_values, limit=128),
        "pack_manifest_sha256": _model_text(
            pack_manifest_sha256,
            secret_values,
            limit=64,
        ),
        "ruleset_pack_sha256": _model_text(
            ruleset_pack_sha256,
            secret_values,
            limit=64,
        ),
        "captured_stdout_bytes": max(0, int(stdout_bytes)),
        "captured_stderr_bytes": max(0, int(stderr_bytes)),
        "peak_private_commit_bytes": max(
            0,
            int(peak_private_commit_bytes),
        ),
        "gate_warnings": [
            _model_text(value, secret_values, limit=256)
            for value in (gate_warnings or [])[:20]
        ],
        "partial_results_discarded": True,
        "partial_result_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "network_used": False,
        "external_lookup_performed": False,
        "raw_sample_not_returned": True,
        "raw_rules_not_returned": True,
        "matched_bytes_not_returned": True,
        "raw_stderr_returned": False,
        "host_path_not_returned": True,
        "rule_match_is_not_malware_verdict": True,
        "no_match_is_not_safety_or_absence_proof": True,
        "ruleset_provenance_is_operator_declaration": True,
        "license_legality_not_verified": True,
    }


def _safe_archive_model_details(
    result: dict[str, Any],
    request: SafeArchiveInventoryInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("Safe archive inventory projection was invalid.")
    evidence_id = _model_text(request.evidence_id, secret_values, limit=256)
    projected.update(
        {
            "content_type": "safe_archive_inventory",
            "schema_version": SAFE_ARCHIVE_SCHEMA_VERSION,
            "requested_evidence_ids": [evidence_id],
            "consumed_evidence_ids": [evidence_id],
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "incident_attribution": False,
            "member_content_read": False,
            "members_extracted": False,
            "external_lookup_performed": False,
            "coverage_limited_to_requested_evidence": True,
            "raw_member_bytes_not_returned": True,
            "host_path_not_returned": True,
            "source_tool_call_id": runtime_tool_call_id,
        }
    )
    return projected


def _safe_archive_error_details(
    request: SafeArchiveInventoryInput,
    runtime_tool_call_id: str | None,
    *,
    error_code: str,
    secret_values: tuple[str, ...],
    gate_warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content_type": "safe_archive_inventory_rejected",
        "schema_version": SAFE_ARCHIVE_SCHEMA_VERSION,
        "requested_evidence_ids": [
            _model_text(request.evidence_id, secret_values, limit=256)
        ],
        "source_tool_call_id": runtime_tool_call_id,
        "error_code": _model_text(error_code, secret_values, limit=128),
        "gate_warnings": [
            _model_text(value, secret_values, limit=256)
            for value in (gate_warnings or [])[:20]
        ],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "member_content_read": False,
        "members_extracted": False,
        "external_lookup_performed": False,
        "partial_results_returned": False,
        "raw_member_bytes_not_returned": True,
        "host_path_not_returned": True,
    }


def _dns_log_model_details(
    result: dict[str, Any],
    request: DnsLogAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    projected = _bounded_model_value(result, secret_values)
    if not isinstance(projected, dict):
        raise ToolRegistryError("DNS-log analysis projection was invalid.")
    requested_evidence_ids = [
        _model_text(value, secret_values, limit=256)
        for value in sorted(request.evidence_ids)
    ]
    projected.update(
        {
            "content_type": "dns_log_analysis",
            "schema_version": "traceusb.dns_log_analysis.v1",
            "requested_evidence_ids": requested_evidence_ids,
            "consumed_evidence_ids": requested_evidence_ids,
            "advisory_only": True,
            "confirmed_fact": False,
            "malware_confirmed": False,
            "incident_attribution": False,
            "external_lookup_performed": False,
            "coverage_limited_to_requested_evidence": True,
            "raw_lines_not_returned": True,
            "no_match_is_not_historical_absence": True,
            "source_tool_call_id": runtime_tool_call_id,
        }
    )
    return projected


def _web_log_model_details(
    result: dict[str, Any],
    request: WebLogAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, list):
        raw_coverage = []
    coverage: list[dict[str, Any]] = []
    for raw in raw_coverage[:MODEL_WEB_LOG_MAX_EVIDENCE_IDS]:
        if not isinstance(raw, dict):
            continue
        limitations = raw.get("limitations")
        if not isinstance(limitations, list):
            limitations = []
        coverage.append(
            {
                "evidence_id": _model_text(
                    raw.get("evidence_id"), secret_values, limit=256
                ),
                "source_type": _model_text(
                    raw.get("source_type"), secret_values, limit=128
                ),
                "byte_size": _safe_nonnegative_int(raw.get("byte_size")),
                "bytes_read": _safe_nonnegative_int(raw.get("bytes_read")),
                "byte_truncated": raw.get("byte_truncated") is True,
                "lines_scanned": _safe_nonnegative_int(raw.get("lines_scanned")),
                "line_truncated": raw.get("line_truncated") is True,
                "parsed_event_count": _safe_nonnegative_int(
                    raw.get("parsed_event_count")
                ),
                "skipped_line_count": _safe_nonnegative_int(
                    raw.get("skipped_line_count")
                ),
                "scan_complete": raw.get("scan_complete") is True,
                "limitations": [
                    _model_text(value, secret_values, limit=128)
                    for value in limitations[:8]
                ],
            }
        )
    consumed_evidence_ids = [
        item["evidence_id"] for item in coverage if item["evidence_id"]
    ]

    event_by_uid: dict[str, dict[str, Any]] = {}
    for key in ("web_events", "auth_events"):
        raw_events = result.get(key)
        if not isinstance(raw_events, list):
            continue
        for raw in raw_events:
            if not isinstance(raw, dict):
                continue
            uid = str(raw.get("event_uid") or "")
            if uid:
                event_by_uid[uid] = raw

    raw_findings = result.get("findings")
    if not isinstance(raw_findings, list):
        raw_findings = []
    findings: list[dict[str, Any]] = []
    for raw in raw_findings[:MODEL_WEB_LOG_MAX_FINDINGS]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_ids")
        if not isinstance(refs, list):
            refs = []
        event_uids = raw.get("event_uids")
        if not isinstance(event_uids, list):
            event_uids = []
        anchors: list[dict[str, Any]] = []
        for uid_value in event_uids[:MODEL_WEB_LOG_MAX_EVENT_ANCHORS]:
            uid = str(uid_value or "")
            event = event_by_uid.get(uid)
            if event is None:
                continue
            anchors.append(
                {
                    "event_uid": _model_text(uid, secret_values, limit=256),
                    "evidence_id": _model_text(
                        event.get("evidence_id"), secret_values, limit=256
                    ),
                    "line_number": _safe_nonnegative_int(
                        event.get("line_number")
                    ),
                }
            )
        findings.append(
            {
                "finding_id": _model_text(
                    raw.get("finding_id"), secret_values, limit=256
                ),
                "kind": _model_text(raw.get("kind"), secret_values, limit=128),
                "title": _model_text(raw.get("title"), secret_values, limit=512),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=64
                ),
                "source_ip": _model_text(
                    raw.get("source_ip"), secret_values, limit=128
                ),
                "reason": _model_text(
                    raw.get("reason"), secret_values, limit=1_000
                ),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_WEB_LOG_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "event_anchors": anchors,
                "event_anchors_truncated": len(event_uids) > len(anchors),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_correlations = result.get("correlations")
    if not isinstance(raw_correlations, list):
        raw_correlations = []
    correlations: list[dict[str, Any]] = []
    for raw in raw_correlations[:MODEL_WEB_LOG_MAX_CORRELATIONS]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_ids")
        if not isinstance(refs, list):
            refs = []
        finding_ids = raw.get("finding_ids")
        if not isinstance(finding_ids, list):
            finding_ids = []
        correlations.append(
            {
                "correlation_id": _model_text(
                    raw.get("correlation_id"), secret_values, limit=256
                ),
                "hypothesis_type": _model_text(
                    raw.get("hypothesis_type"), secret_values, limit=128
                ),
                "title": _model_text(raw.get("title"), secret_values, limit=512),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=64
                ),
                "source_ip": _model_text(
                    raw.get("source_ip"), secret_values, limit=128
                ),
                "reason": _model_text(
                    raw.get("reason"), secret_values, limit=1_000
                ),
                "finding_ids": [
                    _model_text(value, secret_values, limit=256)
                    for value in finding_ids[:MODEL_WEB_LOG_MAX_FINDINGS]
                    if isinstance(value, str) and value
                ],
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_WEB_LOG_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_warnings = result.get("warnings")
    if not isinstance(raw_warnings, list):
        raw_warnings = []
    summary = result.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    return {
        "content_type": "web_log_analysis",
        "schema_version": "traceusb.web_log_analysis.v1",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_evidence_ids,
        "assume_year": request.assume_year,
        "summary": {
            "input_evidence_count": _safe_nonnegative_int(
                summary.get("input_evidence_count")
            ),
            "web_event_count": _safe_nonnegative_int(
                summary.get("web_event_count")
            ),
            "auth_event_count": _safe_nonnegative_int(
                summary.get("auth_event_count")
            ),
            "finding_count": _safe_nonnegative_int(summary.get("finding_count")),
            "correlation_count": _safe_nonnegative_int(
                summary.get("correlation_count")
            ),
            "skipped_count": _safe_nonnegative_int(summary.get("skipped_count")),
        },
        "coverage": coverage,
        "finding_count": len(raw_findings),
        "returned_finding_count": len(findings),
        "findings_truncated": len(raw_findings) > len(findings),
        "findings": findings,
        "correlation_count": len(raw_correlations),
        "returned_correlation_count": len(correlations),
        "correlations_truncated": len(raw_correlations) > len(correlations),
        "correlations": correlations,
        "warning_count": len(raw_warnings),
        "warnings": [
            _model_text(value, secret_values, limit=256)
            for value in raw_warnings[:MODEL_WEB_LOG_MAX_WARNINGS]
        ],
        "warnings_truncated": len(raw_warnings) > MODEL_WEB_LOG_MAX_WARNINGS,
        "scan_complete": bool(coverage)
        and all(item["scan_complete"] for item in coverage),
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "no_match_is_not_historical_absence": True,
        "raw_events_not_returned": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _linux_triage_model_details(
    result: dict[str, Any],
    request: LinuxTriageAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, list):
        raw_coverage = []
    coverage: list[dict[str, Any]] = []
    for raw in raw_coverage[:MODEL_LINUX_TRIAGE_MAX_EVIDENCE_IDS]:
        if not isinstance(raw, dict):
            continue
        limitations = raw.get("limitations")
        if not isinstance(limitations, list):
            limitations = []
        coverage.append(
            {
                "evidence_id": _model_text(
                    raw.get("evidence_id"), secret_values, limit=256
                ),
                "source_type": _model_text(
                    raw.get("source_type"), secret_values, limit=128
                ),
                "byte_size": _safe_nonnegative_int(raw.get("byte_size")),
                "bytes_read": _safe_nonnegative_int(raw.get("bytes_read")),
                "byte_truncated": raw.get("byte_truncated") is True,
                "lines_scanned": _safe_nonnegative_int(raw.get("lines_scanned")),
                "line_truncated": raw.get("line_truncated") is True,
                "parsed_event_count": _safe_nonnegative_int(
                    raw.get("parsed_event_count")
                ),
                "skipped_line_count": _safe_nonnegative_int(
                    raw.get("skipped_line_count")
                ),
                "scan_complete": raw.get("scan_complete") is True,
                "limitations": [
                    _model_text(value, secret_values, limit=128)
                    for value in limitations[:8]
                ],
            }
        )
    consumed_evidence_ids = [
        item["evidence_id"] for item in coverage if item["evidence_id"]
    ]

    event_by_uid: dict[str, dict[str, Any]] = {}
    for key in (
        "processes",
        "network_connections",
        "cron_entries",
        "systemd_units",
        "auth_events",
    ):
        raw_events = result.get(key)
        if not isinstance(raw_events, list):
            continue
        for raw in raw_events:
            if not isinstance(raw, dict):
                continue
            uid = str(raw.get("event_uid") or "")
            if uid:
                event_by_uid[uid] = raw

    raw_findings = result.get("findings")
    if not isinstance(raw_findings, list):
        raw_findings = []
    findings: list[dict[str, Any]] = []
    for raw in raw_findings[:MODEL_LINUX_TRIAGE_MAX_FINDINGS]:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "")
        reason_code, reason_summary = _LINUX_TRIAGE_REASON_BY_KIND.get(
            kind,
            ("linux_triage_heuristic", "Linux metadata matched a triage heuristic."),
        )
        refs = raw.get("evidence_ids")
        if not isinstance(refs, list):
            refs = []
        event_uids = raw.get("event_uids")
        if not isinstance(event_uids, list):
            event_uids = []
        anchors: list[dict[str, Any]] = []
        for uid_value in event_uids[:MODEL_LINUX_TRIAGE_MAX_EVENT_ANCHORS]:
            uid = str(uid_value or "")
            event = event_by_uid.get(uid)
            if event is None:
                continue
            anchors.append(_linux_triage_event_anchor(event, uid, secret_values))
        findings.append(
            {
                "finding_id": _model_text(
                    raw.get("finding_id"), secret_values, limit=256
                ),
                "kind": _model_text(kind, secret_values, limit=128),
                "title": _model_text(raw.get("title"), secret_values, limit=512),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=64
                ),
                "reason_code": reason_code,
                "reason_summary": reason_summary,
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_LINUX_TRIAGE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "event_anchors": anchors,
                "event_anchors_truncated": len(event_uids) > len(anchors),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_hypotheses = result.get("hypotheses")
    if not isinstance(raw_hypotheses, list):
        raw_hypotheses = []
    hypotheses: list[dict[str, Any]] = []
    for raw in raw_hypotheses[:MODEL_LINUX_TRIAGE_MAX_HYPOTHESES]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_ids")
        if not isinstance(refs, list):
            refs = []
        kind = str(raw.get("hypothesis_type") or "")
        reason_code, reason_summary = _LINUX_TRIAGE_REASON_BY_KIND.get(
            kind,
            ("linux_triage_heuristic", "Linux metadata matched a triage heuristic."),
        )
        hypotheses.append(
            {
                "hypothesis_id": _model_text(
                    raw.get("hypothesis_id"), secret_values, limit=256
                ),
                "hypothesis_type": _model_text(kind, secret_values, limit=128),
                "title": _model_text(raw.get("title"), secret_values, limit=512),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=64
                ),
                "finding_id": _model_text(
                    raw.get("finding_id"), secret_values, limit=256
                ),
                "reason_code": reason_code,
                "reason_summary": reason_summary,
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_LINUX_TRIAGE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_warnings = result.get("warnings")
    if not isinstance(raw_warnings, list):
        raw_warnings = []
    summary = result.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    return {
        "content_type": "linux_triage_analysis",
        "schema_version": "traceusb.linux_triage_analysis.v1",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_evidence_ids,
        "assume_year": request.assume_year,
        "summary": {
            "input_evidence_count": _safe_nonnegative_int(
                summary.get("input_evidence_count")
            ),
            "process_count": _safe_nonnegative_int(summary.get("process_count")),
            "network_connection_count": _safe_nonnegative_int(
                summary.get("network_connection_count")
            ),
            "cron_entry_count": _safe_nonnegative_int(
                summary.get("cron_entry_count")
            ),
            "systemd_unit_count": _safe_nonnegative_int(
                summary.get("systemd_unit_count")
            ),
            "auth_event_count": _safe_nonnegative_int(
                summary.get("auth_event_count")
            ),
            "finding_count": _safe_nonnegative_int(summary.get("finding_count")),
            "hypothesis_count": _safe_nonnegative_int(
                summary.get("hypothesis_count")
            ),
            "skipped_count": _safe_nonnegative_int(summary.get("skipped_count")),
        },
        "coverage": coverage,
        "finding_count": len(raw_findings),
        "returned_finding_count": len(findings),
        "findings_truncated": len(raw_findings) > len(findings),
        "findings": findings,
        "hypothesis_count": len(raw_hypotheses),
        "returned_hypothesis_count": len(hypotheses),
        "hypotheses_truncated": len(raw_hypotheses) > len(hypotheses),
        "hypotheses": hypotheses,
        "warning_count": len(raw_warnings),
        "warnings": [
            _model_text(value, secret_values, limit=256)
            for value in raw_warnings[:MODEL_LINUX_TRIAGE_MAX_WARNINGS]
        ],
        "warnings_truncated": len(raw_warnings) > MODEL_LINUX_TRIAGE_MAX_WARNINGS,
        "scan_complete": bool(coverage)
        and all(item["scan_complete"] for item in coverage),
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "no_match_is_not_historical_absence": True,
        "raw_observations_not_returned": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _linux_triage_event_anchor(
    event: dict[str, Any],
    event_uid: str,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    source_type = str(event.get("source_type") or "")
    anchor: dict[str, Any] = {
        "event_uid": _model_text(event_uid, secret_values, limit=256),
        "evidence_id": _model_text(
            event.get("evidence_id"), secret_values, limit=256
        ),
        "line_number": _safe_nonnegative_int(event.get("line_number")),
        "source_type": _model_text(source_type, secret_values, limit=128),
    }
    if source_type == "linux_processes":
        anchor["pid"] = _safe_nonnegative_int(event.get("pid"))
        anchor["process_path"] = _model_text(
            event.get("process_path"), secret_values, limit=512
        )
    elif source_type == "linux_network":
        anchor["protocol"] = _model_text(
            event.get("protocol"), secret_values, limit=32
        )
        anchor["state"] = _model_text(event.get("state"), secret_values, limit=32)
        anchor["local_port"] = _safe_optional_nonnegative_int(
            event.get("local_port")
        )
        anchor["remote_ip"] = _model_text(
            event.get("remote_ip"), secret_values, limit=128
        )
        anchor["remote_port"] = _safe_optional_nonnegative_int(
            event.get("remote_port")
        )
    elif source_type == "linux_cron":
        anchor["schedule"] = _model_text(
            event.get("schedule"), secret_values, limit=128
        )
    elif source_type == "linux_systemd":
        anchor["unit_name"] = _model_text(
            event.get("unit_name"), secret_values, limit=256
        )
        anchor["enabled"] = event.get("enabled") is True
    elif source_type == "auth_log":
        anchor["source_ip"] = _model_text(
            event.get("source_ip"), secret_values, limit=128
        )
        anchor["result"] = _model_text(
            event.get("result"), secret_values, limit=32
        )
        anchor["service"] = _model_text(
            event.get("service"), secret_values, limit=64
        )
        anchor["hostname"] = _model_text(
            event.get("hostname"), secret_values, limit=256
        )
    return anchor


def _persistence_model_details(
    result: dict[str, Any],
    request: PersistenceAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, list):
        raw_coverage = []
    coverage: list[dict[str, Any]] = []
    for raw in raw_coverage[:MODEL_PERSISTENCE_MAX_EVIDENCE_IDS]:
        if not isinstance(raw, dict):
            continue
        limitations = raw.get("limitations")
        if not isinstance(limitations, list):
            limitations = []
        coverage.append(
            {
                "evidence_id": _model_text(
                    raw.get("evidence_id"), secret_values, limit=256
                ),
                "source_type": _model_text(
                    raw.get("source_type"), secret_values, limit=128
                ),
                "byte_size": _safe_nonnegative_int(raw.get("byte_size")),
                "bytes_read": _safe_nonnegative_int(raw.get("bytes_read")),
                "byte_truncated": raw.get("byte_truncated") is True,
                "lines_scanned": _safe_nonnegative_int(raw.get("lines_scanned")),
                "line_truncated": raw.get("line_truncated") is True,
                "parsed_record_count": _safe_nonnegative_int(
                    raw.get("parsed_record_count")
                ),
                "record_truncated": raw.get("record_truncated") is True,
                "parser_status": _model_text(
                    raw.get("parser_status"), secret_values, limit=32
                ),
                "scan_complete": raw.get("scan_complete") is True,
                "limitations": [
                    _model_text(value, secret_values, limit=128)
                    for value in limitations[:8]
                ],
            }
        )
    consumed_evidence_ids = [
        item["evidence_id"] for item in coverage if item["evidence_id"]
    ]

    raw_matches = result.get("matches")
    if not isinstance(raw_matches, list):
        raw_matches = []
    matches: list[dict[str, Any]] = []
    for raw in raw_matches[:MODEL_PERSISTENCE_MAX_MATCHES]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        matches.append(
            {
                "match_id": _model_text(
                    raw.get("match_id"), secret_values, limit=256
                ),
                "indicator_id": _model_text(
                    raw.get("indicator_id"), secret_values, limit=64
                ),
                "indicator_kind": _model_text(
                    raw.get("indicator_kind"), secret_values, limit=32
                ),
                "indicator_value": _model_text(
                    raw.get("indicator_value"), secret_values, limit=253
                ),
                "observed_exact": raw.get("observed_exact") is True,
                "indicator_is_query_hint": True,
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_PERSISTENCE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "record_anchor": _persistence_record_anchor(
                    raw.get("record_anchor"),
                    secret_values,
                ),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_hypotheses = result.get("hypotheses")
    if not isinstance(raw_hypotheses, list):
        raw_hypotheses = []
    hypotheses: list[dict[str, Any]] = []
    allowed_reasons = {
        "user_writable_path",
        "system_task_user_path",
        "runonce_entry",
        "system_name_typo",
    }
    for raw in raw_hypotheses[:MODEL_PERSISTENCE_MAX_HYPOTHESES]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        reasons = raw.get("reason_codes")
        if not isinstance(reasons, list):
            reasons = []
        hypotheses.append(
            {
                "hypothesis_id": _model_text(
                    raw.get("hypothesis_id"), secret_values, limit=256
                ),
                "hypothesis_type": "heuristic_suspicious_persistence",
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=32
                ),
                "reason_codes": [
                    value
                    for value in reasons
                    if isinstance(value, str) and value in allowed_reasons
                ][:8],
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_PERSISTENCE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "record_anchor": _persistence_record_anchor(
                    raw.get("record_anchor"),
                    secret_values,
                ),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_blockers = result.get("blockers")
    if not isinstance(raw_blockers, list):
        raw_blockers = []
    blockers: list[dict[str, Any]] = []
    for raw in raw_blockers[:MODEL_PERSISTENCE_MAX_BLOCKERS]:
        if not isinstance(raw, dict):
            continue
        blocker_type = str(raw.get("type") or "")
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        blockers.append(
            {
                "type": _model_text(blocker_type, secret_values, limit=128),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=32
                ),
                "reason_summary": _PERSISTENCE_BLOCKER_SUMMARY.get(
                    blocker_type,
                    "Persistence Coverage contained a bounded analysis blocker.",
                ),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_PERSISTENCE_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
            }
        )
    summary = result.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    return {
        "content_type": "persistence_analysis",
        "schema_version": "traceusb.persistence_analysis.v1",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_evidence_ids,
        "indicator_hints": [
            {
                "indicator_id": _model_text(
                    item.indicator_id, secret_values, limit=64
                ),
                "kind": item.kind,
                "value": _model_text(item.value, secret_values, limit=253),
            }
            for item in request.indicator_hints
        ],
        "summary": {
            "input_evidence_count": _safe_nonnegative_int(
                summary.get("input_evidence_count")
            ),
            "parsed_record_count": _safe_nonnegative_int(
                summary.get("parsed_record_count")
            ),
            "match_count": _safe_nonnegative_int(summary.get("match_count")),
            "hypothesis_count": _safe_nonnegative_int(
                summary.get("hypothesis_count")
            ),
            "blocker_count": _safe_nonnegative_int(summary.get("blocker_count")),
        },
        "coverage": coverage,
        "match_count": len(raw_matches),
        "returned_match_count": len(matches),
        "matches_truncated": len(raw_matches) > len(matches),
        "matches": matches,
        "hypothesis_count": len(raw_hypotheses),
        "returned_hypothesis_count": len(hypotheses),
        "hypotheses_truncated": len(raw_hypotheses) > len(hypotheses),
        "hypotheses": hypotheses,
        "blocker_count": len(raw_blockers),
        "returned_blocker_count": len(blockers),
        "blockers_truncated": len(raw_blockers) > len(blockers),
        "blockers": blockers,
        "scan_complete": bool(coverage)
        and all(item["scan_complete"] for item in coverage),
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "indicator_values_are_query_hints": True,
        "no_match_is_not_historical_absence": True,
        "raw_records_not_returned": True,
        "graph_not_used_as_authority": True,
        "command_outputs_not_consumed": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _persistence_record_anchor(
    value: Any,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    return {
        "evidence_id": _model_text(
            raw.get("evidence_id"), secret_values, limit=256
        ),
        "source_type": _model_text(
            raw.get("source_type"), secret_values, limit=128
        ),
        "record_index": _safe_nonnegative_int(raw.get("record_index")),
        "record_uid": _model_text(
            raw.get("record_uid"), secret_values, limit=256
        ),
        "persistence_kind": _model_text(
            raw.get("persistence_kind"), secret_values, limit=64
        ),
        "entry_name": _model_text(
            raw.get("entry_name"), secret_values, limit=256
        ),
        "executable_name": _model_text(
            raw.get("executable_name"), secret_values, limit=128
        ),
        "location_class": _model_text(
            raw.get("location_class"), secret_values, limit=64
        ),
        "run_once": raw.get("run_once") is True,
    }


def _windows_evtx_authentication_model_details(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    allowed_evidence_id: str,
) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    raw_observations = raw.get("authentication_observations")
    if not isinstance(raw_observations, list):
        raw_observations = []
    observations: list[dict[str, Any]] = []
    for item in raw_observations[
        :MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS
    ]:
        observation = _windows_event_authentication_observation(
            item,
            secret_values,
            allowed_evidence_ids={allowed_evidence_id},
        )
        if observation is not None:
            observations.append(observation)

    raw_status_counts = raw.get("extraction_status_counts")
    expected_status_keys = ("extracted", "missing", "failed", "unreported")
    status_counts_valid = (
        raw.get("schema_version")
        == "traceusb.windows_evtx_authentication_projection.v4"
        and isinstance(raw_status_counts, dict)
        and set(raw_status_counts) == set(expected_status_keys)
        and all(
            type(raw_status_counts.get(key)) is int
            and raw_status_counts[key] >= 0
            for key in expected_status_keys
        )
        and sum(raw_status_counts[key] for key in expected_status_keys)
        == len(raw_observations)
    )
    if status_counts_valid:
        extraction_status_counts = {
            key: raw_status_counts[key] for key in expected_status_keys
        }
    else:
        extraction_status_counts = {
            "extracted": 0,
            "missing": 0,
            "failed": 0,
            "unreported": len(raw_observations),
        }

    observations_truncated = (
        len(raw_observations)
        > MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS
    )
    projection_complete = (
        len(observations)
        == min(
            len(raw_observations),
            MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS,
        )
    )
    limitations: list[str] = []
    if raw.get("truncated") is True:
        limitations.append("event_parse_truncated_by_limit")
    if _safe_nonnegative_int(raw.get("skipped_record_count")):
        limitations.append("event_rows_skipped")
    if extraction_status_counts["failed"]:
        limitations.append("event_data_extraction_failed")
    if extraction_status_counts["unreported"]:
        limitations.append("event_data_extraction_status_unreported")
    if not status_counts_valid or not projection_complete:
        limitations.append("authentication_projection_invalid")
    if observations_truncated:
        limitations.append("authentication_observations_truncated")

    structured_event_count = sum(
        1 for item in observations if item["present_fields"]
    )
    source_observations_complete = (
        raw.get("scan_complete") is True
        and status_counts_valid
        and projection_complete
        and not observations_truncated
    )
    failure_bursts = _runtime_authentication_failure_burst_analysis(
        observations,
        source_observations_complete=source_observations_complete,
    )
    failure_then_success = _runtime_authentication_failure_then_success_analysis(
        observations,
        source_observations_complete=source_observations_complete,
    )
    return {
        "schema_version": "traceusb.windows_evtx_authentication_projection.v4",
        "candidate_event_count": len(raw_observations),
        "returned_observation_count": len(observations),
        "observations_truncated": observations_truncated,
        "projection_complete": projection_complete,
        "structured_event_count": structured_event_count,
        "structured_missing_count": len(observations) - structured_event_count,
        "invalid_field_count": sum(
            len(item["invalid_fields"]) for item in observations
        ),
        "ambiguous_field_count": sum(
            len(item["ambiguous_fields"]) for item in observations
        ),
        "skipped_record_count": _safe_nonnegative_int(
            raw.get("skipped_record_count")
        ),
        "event_parse_truncated": raw.get("truncated") is True,
        "extraction_status_counts": extraction_status_counts,
        "observations": observations,
        "authentication_failure_burst_analysis": failure_bursts,
        "authentication_failure_then_success_analysis": failure_then_success,
        "scan_complete": (
            source_observations_complete
            and failure_bursts["scan_complete"]
            and failure_then_success["scan_complete"]
        ),
        "limitations": limitations,
        "no_event_is_not_historical_absence": True,
        "advisory": True,
        "confirmed_fact": False,
        "authentication_failure_bursts_bounded": True,
        "authentication_failure_bursts_server_recomputed": True,
        "authentication_failure_bursts_not_attack_verdict": True,
        "authentication_failure_duplicate_exports_not_deduplicated": True,
        "authentication_failure_group_dimensions_overlap": True,
        "authentication_failure_then_success_bounded": True,
        "authentication_failure_then_success_server_recomputed": True,
        "authentication_failure_then_success_not_credential_verdict": True,
        "authentication_failure_then_success_strictly_ordered": True,
        "authentication_failure_then_success_same_target_context_required": True,
        "authentication_failure_then_success_duplicate_exports_not_deduplicated": True,
    }


def _windows_event_model_details(
    result: dict[str, Any],
    request: WindowsEventAnalyzeInput,
    runtime_tool_call_id: str | None,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw_coverage = result.get("coverage")
    if not isinstance(raw_coverage, list):
        raw_coverage = []
    coverage: list[dict[str, Any]] = []
    for raw in raw_coverage[:MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS]:
        if not isinstance(raw, dict):
            continue
        limitations = raw.get("limitations")
        if not isinstance(limitations, list):
            limitations = []
        coverage.append(
            {
                "evidence_id": _model_text(
                    raw.get("evidence_id"), secret_values, limit=256
                ),
                "source_type": WINDOWS_EVENT_SOURCE_TYPE,
                "format": _model_text(
                    raw.get("format"), secret_values, limit=16
                ),
                "byte_size": _safe_nonnegative_int(raw.get("byte_size")),
                "bytes_read": _safe_nonnegative_int(raw.get("bytes_read")),
                "byte_truncated": raw.get("byte_truncated") is True,
                "lines_scanned": _safe_nonnegative_int(raw.get("lines_scanned")),
                "line_truncated": raw.get("line_truncated") is True,
                "parsed_record_count": _safe_nonnegative_int(
                    raw.get("parsed_record_count")
                ),
                "skipped_record_count": _safe_nonnegative_int(
                    raw.get("skipped_record_count")
                ),
                "record_truncated": raw.get("record_truncated") is True,
                "parser_status": _model_text(
                    raw.get("parser_status"), secret_values, limit=32
                ),
                "authentication_event_count": _safe_nonnegative_int(
                    raw.get("authentication_event_count")
                ),
                "structured_authentication_event_count": _safe_nonnegative_int(
                    raw.get("structured_authentication_event_count")
                ),
                "structured_authentication_missing_count": _safe_nonnegative_int(
                    raw.get("structured_authentication_missing_count")
                ),
                "structured_authentication_invalid_field_count": (
                    _safe_nonnegative_int(
                        raw.get("structured_authentication_invalid_field_count")
                    )
                ),
                "structured_authentication_ambiguous_field_count": (
                    _safe_nonnegative_int(
                        raw.get("structured_authentication_ambiguous_field_count")
                    )
                ),
                "scan_complete": raw.get("scan_complete") is True,
                "limitations": [
                    _model_text(value, secret_values, limit=128)
                    for value in limitations[:8]
                ],
            }
        )
    consumed_evidence_ids = [
        item["evidence_id"] for item in coverage if item["evidence_id"]
    ]

    raw_matches = result.get("query_matches")
    if not isinstance(raw_matches, list):
        raw_matches = []
    query_matches: list[dict[str, Any]] = []
    for raw in raw_matches[:MODEL_WINDOWS_EVENT_MAX_QUERY_MATCHES]:
        if not isinstance(raw, dict):
            continue
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        query_matches.append(
            {
                "match_id": _model_text(
                    raw.get("match_id"), secret_values, limit=256
                ),
                "event_id": _safe_optional_nonnegative_int(raw.get("event_id")),
                "observed_exact": raw.get("observed_exact") is True,
                "event_id_is_query_hint": True,
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "record_anchor": _windows_event_record_anchor(
                    raw.get("record_anchor"),
                    secret_values,
                ),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_observations = result.get("security_observations")
    if not isinstance(raw_observations, list):
        raw_observations = []
    allowed_categories = {
        "authentication_success",
        "authentication_failure",
        "process_creation",
        "service_install",
        "scheduled_task_created",
        "account_created",
        "audit_log_cleared",
        "powershell_script_block",
        "audit_policy_changed",
    }
    allowed_contexts = {
        "security_auditing",
        "service_control_manager",
        "powershell",
    }
    security_observations: list[dict[str, Any]] = []
    for raw in raw_observations[:MODEL_WINDOWS_EVENT_MAX_SECURITY_OBSERVATIONS]:
        if not isinstance(raw, dict):
            continue
        category = str(raw.get("category") or "")
        if category not in allowed_categories:
            continue
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        anchor = _windows_event_record_anchor(
            raw.get("record_anchor"),
            secret_values,
        )
        event_id = anchor["event_id"]
        classification = _windows_event_classification_from_anchor(anchor)
        if classification is None:
            continue
        expected_category, expected_severity, context = classification
        if category != expected_category or context not in allowed_contexts:
            continue
        security_observations.append(
            {
                "observation_id": _model_text(
                    raw.get("observation_id"), secret_values, limit=256
                ),
                "category": category,
                "severity": expected_severity,
                "classification_basis": [
                    f"event_id:{event_id}",
                    f"context:{context}",
                ],
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
                "record_anchor": anchor,
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    raw_authentication_observations = result.get("authentication_observations")
    if not isinstance(raw_authentication_observations, list):
        raw_authentication_observations = []
    authentication_observations: list[dict[str, Any]] = []
    for raw in raw_authentication_observations[
        :MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS
    ]:
        observation = _windows_event_authentication_observation(
            raw,
            secret_values,
            allowed_evidence_ids=set(request.evidence_ids),
        )
        if observation is not None:
            authentication_observations.append(observation)
    authentication_projection_complete = (
        len(raw_authentication_observations)
        <= MODEL_WINDOWS_EVENT_MAX_AUTHENTICATION_OBSERVATIONS
        and len(authentication_observations) == len(raw_authentication_observations)
    )
    source_authentication_observations_complete = (
        bool(coverage)
        and all(item["scan_complete"] for item in coverage)
        and authentication_projection_complete
    )
    authentication_failure_bursts = (
        _runtime_authentication_failure_burst_analysis(
            authentication_observations,
            source_observations_complete=(
                source_authentication_observations_complete
            ),
        )
    )
    authentication_failure_then_success = (
        _runtime_authentication_failure_then_success_analysis(
            authentication_observations,
            source_observations_complete=(
                source_authentication_observations_complete
            ),
        )
    )

    raw_blockers = result.get("blockers")
    if not isinstance(raw_blockers, list):
        raw_blockers = []
    blockers: list[dict[str, Any]] = []
    for raw in raw_blockers[:MODEL_WINDOWS_EVENT_MAX_BLOCKERS]:
        if not isinstance(raw, dict):
            continue
        blocker_type = str(raw.get("type") or "")
        refs = raw.get("evidence_refs")
        if not isinstance(refs, list):
            refs = []
        blockers.append(
            {
                "type": _model_text(blocker_type, secret_values, limit=128),
                "severity": _model_text(
                    raw.get("severity"), secret_values, limit=32
                ),
                "reason_summary": _WINDOWS_EVENT_BLOCKER_SUMMARY.get(
                    blocker_type,
                    "Windows Event Coverage contained a bounded analysis blocker.",
                ),
                "evidence_refs": [
                    _model_text(value, secret_values, limit=256)
                    for value in refs[:MODEL_WINDOWS_EVENT_MAX_EVIDENCE_IDS]
                    if isinstance(value, str) and value
                ],
            }
        )

    summary = result.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    return {
        "content_type": "windows_event_analysis",
        "schema_version": "traceusb.windows_event_analysis.v5",
        "requested_evidence_ids": [
            _model_text(value, secret_values, limit=256)
            for value in sorted(set(request.evidence_ids))
        ],
        "consumed_evidence_ids": consumed_evidence_ids,
        "event_id_hints": list(request.event_id_hints),
        "summary": {
            "input_evidence_count": _safe_nonnegative_int(
                summary.get("input_evidence_count")
            ),
            "parsed_record_count": _safe_nonnegative_int(
                summary.get("parsed_record_count")
            ),
            "query_match_count": _safe_nonnegative_int(
                summary.get("query_match_count")
            ),
            "security_observation_count": _safe_nonnegative_int(
                summary.get("security_observation_count")
            ),
            "authentication_observation_count": _safe_nonnegative_int(
                summary.get("authentication_observation_count")
            ),
            "authentication_failure_burst_candidate_count": (
                authentication_failure_bursts["candidate_count"]
            ),
            "authentication_failure_then_success_candidate_count": (
                authentication_failure_then_success["candidate_count"]
            ),
            "blocker_count": _safe_nonnegative_int(summary.get("blocker_count")),
        },
        "coverage": coverage,
        "query_match_count": len(raw_matches),
        "returned_query_match_count": len(query_matches),
        "query_matches_truncated": len(raw_matches) > len(query_matches),
        "query_matches": query_matches,
        "security_observation_count": len(raw_observations),
        "returned_security_observation_count": len(security_observations),
        "security_observations_truncated": (
            len(raw_observations) > len(security_observations)
        ),
        "security_observations": security_observations,
        "authentication_observation_count": len(raw_authentication_observations),
        "returned_authentication_observation_count": len(
            authentication_observations
        ),
        "authentication_observations_truncated": (
            len(raw_authentication_observations)
            > len(authentication_observations)
        ),
        "authentication_observations": authentication_observations,
        "authentication_failure_burst_analysis": authentication_failure_bursts,
        "authentication_failure_then_success_analysis": (
            authentication_failure_then_success
        ),
        "blocker_count": len(raw_blockers),
        "returned_blocker_count": len(blockers),
        "blockers_truncated": len(raw_blockers) > len(blockers),
        "blockers": blockers,
        "scan_complete": (
            bool(coverage)
            and all(item["scan_complete"] for item in coverage)
            and authentication_projection_complete
            and authentication_failure_bursts["scan_complete"]
            and authentication_failure_then_success["scan_complete"]
        ),
        "advisory_only": True,
        "confirmed_fact": False,
        "coverage_limited_to_requested_evidence": True,
        "event_ids_are_query_hints": True,
        "no_match_is_not_historical_absence": True,
        "raw_events_not_returned": True,
        "message_not_parsed": True,
        "xml_not_parsed": True,
        "structured_fields_are_export_observations": True,
        "passwords_and_authentication_material_not_returned": True,
        "authentication_status_semantics_closed": True,
        "authentication_status_semantics_server_recomputed": True,
        "authentication_status_semantics_not_credential_verdict": True,
        "authentication_failure_bursts_bounded": True,
        "authentication_failure_bursts_server_recomputed": True,
        "authentication_failure_bursts_not_attack_verdict": True,
        "authentication_failure_duplicate_exports_not_deduplicated": True,
        "authentication_failure_group_dimensions_overlap": True,
        "authentication_failure_then_success_bounded": True,
        "authentication_failure_then_success_server_recomputed": True,
        "authentication_failure_then_success_not_credential_verdict": True,
        "authentication_failure_then_success_strictly_ordered": True,
        "authentication_failure_then_success_same_target_context_required": True,
        "authentication_failure_then_success_duplicate_exports_not_deduplicated": True,
        "native_evtx_not_consumed": True,
        "derived_artifacts_not_used_as_authority": True,
        "commands_not_executed": True,
        "source_tool_call_id": runtime_tool_call_id,
    }


def _runtime_authentication_failure_burst_analysis(
    observations: list[dict[str, Any]],
    *,
    source_observations_complete: bool,
) -> dict[str, Any]:
    failure_observation_count = 0
    eligible_observation_count = 0
    invalid_observation_count = 0
    duplicate_observation_id_count = 0
    time_unusable_observation_count = 0
    group_key_missing_observation_count = 0
    seen_observation_ids: set[str] = set()
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for observation in observations:
        if not isinstance(observation, dict):
            invalid_observation_count += 1
            continue
        if observation.get("category") != "authentication_failure":
            continue
        failure_observation_count += 1
        observation_id = observation.get("observation_id")
        anchor = observation.get("record_anchor")
        if (
            not isinstance(observation_id, str)
            or not observation_id
            or not isinstance(anchor, dict)
        ):
            invalid_observation_count += 1
            continue
        if observation_id in seen_observation_ids:
            duplicate_observation_id_count += 1
            continue
        seen_observation_ids.add(observation_id)
        event_time = _runtime_authentication_failure_burst_time(anchor)
        if event_time is None:
            time_unusable_observation_count += 1
            continue
        evidence_id = anchor.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            invalid_observation_count += 1
            continue
        details = observation.get("details")
        if not isinstance(details, dict):
            invalid_observation_count += 1
            continue
        source_ip = details.get("source_ip")
        target_user = details.get("target_user")
        if isinstance(source_ip, str):
            try:
                source_ip = str(ip_address(source_ip))
            except ValueError:
                source_ip = None
        else:
            source_ip = None
        if (
            not isinstance(target_user, str)
            or not target_user
            or len(target_user) > 256
            or any(
                unicode_category(character).startswith("C")
                for character in target_user
            )
        ):
            target_user = None
        if source_ip is None and target_user is None:
            group_key_missing_observation_count += 1
            continue
        eligible_observation_count += 1
        event = {
            "observation_id": observation_id,
            "evidence_id": evidence_id,
            "event_time": event_time,
            "event_time_text": event_time.isoformat(),
            "source_ip": source_ip,
            "target_user": target_user,
        }
        if source_ip is not None:
            groups.setdefault(("source_ip", source_ip, ""), []).append(event)
        if target_user is not None:
            groups.setdefault(("target_user", "", target_user), []).append(event)
        if source_ip is not None and target_user is not None:
            groups.setdefault(
                ("source_ip_target_user", source_ip, target_user), []
            ).append(event)

    candidates: list[dict[str, Any]] = []
    for (group_type, source_ip, target_user), events in sorted(groups.items()):
        ordered = sorted(
            events,
            key=lambda item: (item["event_time"], item["observation_id"]),
        )
        window: list[dict[str, Any]] = []
        for event in ordered:
            if (
                window
                and (
                    event["event_time"] - window[0]["event_time"]
                ).total_seconds()
                > _RUNTIME_AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS
            ):
                _runtime_append_authentication_failure_burst_candidate(
                    candidates,
                    group_type=group_type,
                    source_ip=source_ip or None,
                    target_user=target_user or None,
                    events=window,
                )
                window = []
            window.append(event)
        _runtime_append_authentication_failure_burst_candidate(
            candidates,
            group_type=group_type,
            source_ip=source_ip or None,
            target_user=target_user or None,
            events=window,
        )

    candidates.sort(
        key=lambda item: (
            -item["event_count"],
            item["first_event_time"],
            item["group_type"],
            item.get("source_ip") or "",
            item.get("target_user") or "",
            item["candidate_id"],
        )
    )
    candidate_count = len(candidates)
    returned_candidates = candidates[
        :_RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES
    ]
    limitations: list[str] = []
    if not source_observations_complete:
        limitations.append("source_authentication_observations_incomplete")
    if invalid_observation_count:
        limitations.append("authentication_failure_observation_invalid")
    if duplicate_observation_id_count:
        limitations.append("duplicate_observation_id_ignored")
    if time_unusable_observation_count:
        limitations.append("authentication_failure_time_unusable")
    if group_key_missing_observation_count:
        limitations.append("authentication_failure_group_key_missing")
    if candidate_count > len(returned_candidates):
        limitations.append("authentication_failure_burst_candidates_truncated")
    return {
        "schema_version": _RUNTIME_AUTHENTICATION_FAILURE_BURST_SCHEMA,
        "window_seconds": _RUNTIME_AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS,
        "minimum_event_count": (
            _RUNTIME_AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT
        ),
        "max_candidates": _RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES,
        "max_supporting_observation_ids": (
            _RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
        ),
        "input_observation_count": len(observations),
        "failure_observation_count": failure_observation_count,
        "eligible_failure_observation_count": eligible_observation_count,
        "invalid_observation_count": invalid_observation_count,
        "duplicate_observation_id_count": duplicate_observation_id_count,
        "time_unusable_observation_count": time_unusable_observation_count,
        "group_key_missing_observation_count": (
            group_key_missing_observation_count
        ),
        "candidate_count": candidate_count,
        "returned_candidate_count": len(returned_candidates),
        "candidates_truncated": candidate_count > len(returned_candidates),
        "candidates": returned_candidates,
        "scan_complete": (
            source_observations_complete
            and invalid_observation_count == 0
            and duplicate_observation_id_count == 0
            and time_unusable_observation_count == 0
            and candidate_count == len(returned_candidates)
        ),
        "limitations": limitations,
        "same_observation_id_deduplicated": True,
        "duplicate_exports_not_deduplicated": True,
        "group_dimensions_overlap": True,
        "no_candidate_is_not_historical_absence": True,
        "advisory": True,
        "confirmed_fact": False,
    }


def _runtime_authentication_failure_burst_time(
    anchor: dict[str, Any],
) -> datetime | None:
    if anchor.get("time_uncertain") is True:
        return None
    raw = anchor.get("event_time")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _runtime_append_authentication_failure_burst_candidate(
    candidates: list[dict[str, Any]],
    *,
    group_type: str,
    source_ip: str | None,
    target_user: str | None,
    events: list[dict[str, Any]],
) -> None:
    if len(events) < _RUNTIME_AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT:
        return
    first = events[0]
    last = events[-1]
    observation_ids = [item["observation_id"] for item in events]
    first_event_time = first["event_time_text"]
    last_event_time = last["event_time_text"]
    candidate_parts = (
        group_type,
        source_ip or "",
        target_user or "",
        first_event_time,
        last_event_time,
        str(len(events)),
        *observation_ids,
    )
    candidate_id = "WEABURST-" + sha256(
        "\x1f".join(candidate_parts).encode("utf-8")
    ).hexdigest()[:20].upper()
    candidates.append(
        {
            "candidate_id": candidate_id,
            "group_type": group_type,
            "source_ip": source_ip,
            "target_user": target_user,
            "event_count": len(events),
            "first_event_time": first_event_time,
            "last_event_time": last_event_time,
            "duration_seconds": int(
                (last["event_time"] - first["event_time"]).total_seconds()
            ),
            "distinct_source_ip_count": len(
                {
                    item["source_ip"]
                    for item in events
                    if item["source_ip"] is not None
                }
            ),
            "distinct_target_user_count": len(
                {
                    item["target_user"]
                    for item in events
                    if item["target_user"] is not None
                }
            ),
            "evidence_refs": sorted(
                {item["evidence_id"] for item in events}
            ),
            "supporting_observation_ids": observation_ids[
                :_RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
            ],
            "supporting_observations_truncated": (
                len(observation_ids)
                > _RUNTIME_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
            ),
            "advisory": True,
            "confirmed_fact": False,
        }
    )


def _runtime_authentication_failure_then_success_analysis(
    observations: list[dict[str, Any]],
    *,
    source_observations_complete: bool,
) -> dict[str, Any]:
    failure_observation_count = 0
    success_observation_count = 0
    eligible_observation_count = 0
    invalid_observation_count = 0
    duplicate_observation_id_count = 0
    time_unusable_observation_count = 0
    group_key_missing_observation_count = 0
    seen_observation_ids: set[str] = set()
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for observation in observations:
        if not isinstance(observation, dict):
            invalid_observation_count += 1
            continue
        category = observation.get("category")
        if category not in {"authentication_failure", "authentication_success"}:
            continue
        if category == "authentication_failure":
            failure_observation_count += 1
        else:
            success_observation_count += 1
        observation_id = observation.get("observation_id")
        anchor = observation.get("record_anchor")
        if (
            not isinstance(observation_id, str)
            or not observation_id
            or not isinstance(anchor, dict)
        ):
            invalid_observation_count += 1
            continue
        if observation_id in seen_observation_ids:
            duplicate_observation_id_count += 1
            continue
        seen_observation_ids.add(observation_id)
        event_time = _runtime_authentication_failure_burst_time(anchor)
        if event_time is None:
            time_unusable_observation_count += 1
            continue
        evidence_id = anchor.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            invalid_observation_count += 1
            continue
        details = observation.get("details")
        if not isinstance(details, dict):
            invalid_observation_count += 1
            continue
        source_ip = details.get("source_ip")
        target_user = details.get("target_user")
        target_computer = anchor.get("computer")
        if isinstance(source_ip, str):
            try:
                source_ip = str(ip_address(source_ip))
            except ValueError:
                source_ip = None
        else:
            source_ip = None
        if (
            not isinstance(target_user, str)
            or not target_user
            or len(target_user) > 256
            or any(
                unicode_category(character).startswith("C")
                for character in target_user
            )
        ):
            target_user = None
        if (
            not isinstance(target_computer, str)
            or not target_computer
            or len(target_computer) > 256
            or any(
                unicode_category(character).startswith("C")
                for character in target_computer
            )
        ):
            target_computer = None
        if (
            source_ip is None
            or target_user is None
            or target_computer is None
        ):
            group_key_missing_observation_count += 1
            continue
        eligible_observation_count += 1
        groups.setdefault(
            (target_computer, source_ip, target_user), []
        ).append(
            {
                "observation_id": observation_id,
                "category": category,
                "evidence_id": evidence_id,
                "event_time": event_time,
                "event_time_text": event_time.isoformat(),
            }
        )

    candidates: list[dict[str, Any]] = []
    for (target_computer, source_ip, target_user), events in sorted(
        groups.items()
    ):
        ordered = sorted(
            events,
            key=lambda item: (
                item["event_time"],
                0 if item["category"] == "authentication_failure" else 1,
                item["observation_id"],
            ),
        )
        failures = [
            item
            for item in ordered
            if item["category"] == "authentication_failure"
        ]
        successes = [
            item
            for item in ordered
            if item["category"] == "authentication_success"
        ]
        for success in successes:
            supporting_failures = [
                failure
                for failure in failures
                if 0
                < (success["event_time"] - failure["event_time"]).total_seconds()
                <= _RUNTIME_AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS
            ]
            _runtime_append_authentication_failure_then_success_candidate(
                candidates,
                target_computer=target_computer,
                source_ip=source_ip,
                target_user=target_user,
                failures=supporting_failures,
                success=success,
            )

    candidates.sort(
        key=lambda item: (
            -item["failure_count"],
            item["success_event_time"],
            item["target_computer"],
            item["source_ip"],
            item["target_user"],
            item["candidate_id"],
        )
    )
    candidate_count = len(candidates)
    returned_candidates = candidates[
        :_RUNTIME_AUTHENTICATION_TRANSITION_MAX_CANDIDATES
    ]
    limitations: list[str] = []
    if not source_observations_complete:
        limitations.append("source_authentication_observations_incomplete")
    if invalid_observation_count:
        limitations.append("authentication_observation_invalid")
    if duplicate_observation_id_count:
        limitations.append("duplicate_observation_id_ignored")
    if time_unusable_observation_count:
        limitations.append("authentication_observation_time_unusable")
    if group_key_missing_observation_count:
        limitations.append("authentication_transition_group_key_missing")
    if candidate_count > len(returned_candidates):
        limitations.append("authentication_transition_candidates_truncated")
    return {
        "schema_version": _RUNTIME_AUTHENTICATION_TRANSITION_SCHEMA,
        "lookback_seconds": _RUNTIME_AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS,
        "minimum_failure_count": (
            _RUNTIME_AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT
        ),
        "max_candidates": _RUNTIME_AUTHENTICATION_TRANSITION_MAX_CANDIDATES,
        "max_supporting_observation_ids": (
            _RUNTIME_AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS
        ),
        "input_observation_count": len(observations),
        "failure_observation_count": failure_observation_count,
        "success_observation_count": success_observation_count,
        "eligible_observation_count": eligible_observation_count,
        "invalid_observation_count": invalid_observation_count,
        "duplicate_observation_id_count": duplicate_observation_id_count,
        "time_unusable_observation_count": time_unusable_observation_count,
        "group_key_missing_observation_count": (
            group_key_missing_observation_count
        ),
        "candidate_count": candidate_count,
        "returned_candidate_count": len(returned_candidates),
        "candidates_truncated": candidate_count > len(returned_candidates),
        "candidates": returned_candidates,
        "scan_complete": (
            source_observations_complete
            and invalid_observation_count == 0
            and duplicate_observation_id_count == 0
            and time_unusable_observation_count == 0
            and candidate_count == len(returned_candidates)
        ),
        "limitations": limitations,
        "same_observation_id_deduplicated": True,
        "duplicate_exports_not_deduplicated": True,
        "strictly_ordered": True,
        "same_target_context_required": True,
        "overlapping_success_candidates_possible": True,
        "no_candidate_is_not_historical_absence": True,
        "advisory": True,
        "confirmed_fact": False,
    }


def _runtime_append_authentication_failure_then_success_candidate(
    candidates: list[dict[str, Any]],
    *,
    target_computer: str,
    source_ip: str,
    target_user: str,
    failures: list[dict[str, Any]],
    success: dict[str, Any],
) -> None:
    if len(failures) < _RUNTIME_AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT:
        return
    failure_ids = [item["observation_id"] for item in failures]
    first_failure_time = failures[0]["event_time_text"]
    last_failure_time = failures[-1]["event_time_text"]
    success_event_time = success["event_time_text"]
    candidate_parts = (
        target_computer,
        source_ip,
        target_user,
        first_failure_time,
        last_failure_time,
        success_event_time,
        str(len(failures)),
        *failure_ids,
        success["observation_id"],
    )
    candidate_id = "WEATRANS-" + sha256(
        "\x1f".join(candidate_parts).encode("utf-8")
    ).hexdigest()[:20].upper()
    max_failure_ids = _RUNTIME_AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS - 1
    supporting_ids = [
        *failure_ids[:max_failure_ids],
        success["observation_id"],
    ]
    candidates.append(
        {
            "candidate_id": candidate_id,
            "target_computer": target_computer,
            "source_ip": source_ip,
            "target_user": target_user,
            "failure_count": len(failures),
            "first_failure_time": first_failure_time,
            "last_failure_time": last_failure_time,
            "success_event_time": success_event_time,
            "lookback_duration_seconds": int(
                (
                    success["event_time"] - failures[0]["event_time"]
                ).total_seconds()
            ),
            "evidence_refs": sorted(
                {
                    success["evidence_id"],
                    *(item["evidence_id"] for item in failures),
                }
            ),
            "supporting_observation_ids": supporting_ids,
            "supporting_observations_truncated": (
                len(failure_ids) > max_failure_ids
            ),
            "advisory": True,
            "confirmed_fact": False,
        }
    )


def _windows_event_authentication_observation(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    allowed_evidence_ids: set[str],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    category = value.get("category")
    if (
        not isinstance(category, str)
        or category not in {"authentication_success", "authentication_failure"}
    ):
        return None
    observation_id = value.get("observation_id")
    if (
        not isinstance(observation_id, str)
        or len(observation_id) != 27
        or not observation_id.startswith("WEAUTH-")
        or any(
            character not in "0123456789ABCDEF"
            for character in observation_id[7:]
        )
    ):
        return None
    anchor = _windows_event_record_anchor(
        value.get("record_anchor"),
        secret_values,
    )
    expected_observation_id = (
        "WEAUTH-"
        + sha256(
            "\x1f".join(
                (anchor["record_uid"], category)
            ).encode("utf-8")
        ).hexdigest()[:20].upper()
    )
    classification = _windows_event_classification_from_anchor(anchor)
    if classification is None:
        return None
    expected_category, _severity, context = classification
    event_id = anchor.get("event_id")
    if (
        category != expected_category
        or context != "security_auditing"
        or event_id not in {4624, 4625}
        or anchor["record_index"] < 1
        or not anchor["record_uid"]
        or anchor["evidence_id"] not in allowed_evidence_ids
        or observation_id != expected_observation_id
    ):
        return None

    allowed_fields = list(_WINDOWS_EVENT_AUTHENTICATION_FIELD_ORDER)
    if event_id != 4625:
        allowed_fields = [
            field_name
            for field_name in allowed_fields
            if field_name not in {"status", "sub_status"}
        ]
    allowed_field_set = set(allowed_fields)
    invalid_fields = _windows_event_closed_authentication_fields(
        value.get("invalid_fields"),
        allowed_field_set,
    )
    ambiguous_fields = _windows_event_closed_authentication_fields(
        value.get("ambiguous_fields"),
        allowed_field_set,
    )
    raw_details = value.get("details")
    if not isinstance(raw_details, dict):
        raw_details = {}
    details: dict[str, Any] = {}
    for field_name in allowed_fields:
        if field_name in invalid_fields or field_name in ambiguous_fields:
            continue
        if field_name not in raw_details:
            continue
        valid, normalized = _windows_event_authentication_value(
            field_name,
            raw_details[field_name],
            secret_values,
        )
        if not valid:
            invalid_fields.add(field_name)
            continue
        details[field_name] = normalized
    logon_type = details.get("logon_type")
    if type(logon_type) is int:
        details["logon_type_label"] = _WINDOWS_EVENT_LOGON_TYPE_LABELS.get(
            logon_type,
            "unknown",
        )
    if event_id == 4625:
        for field_name in ("status", "sub_status"):
            status_code = details.get(field_name)
            if isinstance(status_code, str):
                details[f"{field_name}_semantic"] = (
                    _windows_event_authentication_status_semantic(
                        field_name,
                        status_code,
                    )
                )
    present_fields = [
        field_name for field_name in allowed_fields if field_name in details
    ]
    return {
        "observation_id": observation_id,
        "category": category,
        "record_anchor": anchor,
        "evidence_refs": [anchor["evidence_id"]],
        "details": details,
        "present_fields": present_fields,
        "invalid_fields": [
            field_name
            for field_name in allowed_fields
            if field_name in invalid_fields
        ],
        "ambiguous_fields": [
            field_name
            for field_name in allowed_fields
            if field_name in ambiguous_fields
        ],
        "advisory": True,
        "confirmed_fact": False,
    }


def _windows_event_closed_authentication_fields(
    value: Any,
    allowed_fields: set[str],
) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {
        item
        for item in value
        if isinstance(item, str) and item in allowed_fields
    }


def _windows_event_authentication_value(
    field_name: str,
    value: Any,
    secret_values: tuple[str, ...],
) -> tuple[bool, Any | None]:
    if field_name in _WINDOWS_EVENT_AUTHENTICATION_TEXT_LIMITS:
        if not isinstance(value, str):
            return False, None
        normalized = value.strip()
        if (
            not normalized
            or normalized == "-"
            or len(normalized)
            > _WINDOWS_EVENT_AUTHENTICATION_TEXT_LIMITS[field_name]
            or any(
                unicode_category(character) == "Cc"
                for character in normalized
            )
        ):
            return False, None
        return True, _model_text(
            normalized,
            secret_values,
            limit=_WINDOWS_EVENT_AUTHENTICATION_TEXT_LIMITS[field_name],
        )
    if field_name == "source_ip":
        if not isinstance(value, str):
            return False, None
        normalized = value.strip()
        if not normalized or len(normalized) > 64 or "%" in normalized:
            return False, None
        try:
            return True, str(ip_address(normalized))
        except ValueError:
            return False, None
    if field_name == "logon_type":
        parsed = _windows_event_bounded_decimal(value, maximum=255)
        return (True, parsed) if parsed is not None else (False, None)
    if field_name == "source_port":
        parsed = _windows_event_bounded_decimal(value, maximum=65535)
        return (True, parsed) if parsed is not None else (False, None)
    if field_name in {"status", "sub_status"}:
        parsed = _windows_event_uint32_status(value)
        return (True, parsed) if parsed is not None else (False, None)
    return False, None


def _windows_event_authentication_status_semantic(
    field_name: str,
    status_code: str,
) -> str:
    if field_name == "sub_status" and status_code == "0x00000000":
        return "no_additional_status"
    return _WINDOWS_EVENT_AUTHENTICATION_STATUS_SEMANTICS.get(
        status_code,
        "unknown",
    )


def _windows_event_bounded_decimal(value: Any, *, maximum: int) -> int | None:
    if type(value) is int:
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if (
            len(text) > len(str(maximum))
            or not text.isascii()
            or not text.isdecimal()
        ):
            return None
        parsed = int(text, 10)
    else:
        return None
    return parsed if 0 <= parsed <= maximum else None


def _windows_event_uint32_status(value: Any) -> str | None:
    if type(value) is int:
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if text.startswith(("0x", "0X")):
            digits = text[2:]
            if (
                not 1 <= len(digits) <= 8
                or not digits.isascii()
                or any(
                    character not in "0123456789abcdefABCDEF"
                    for character in digits
                )
            ):
                return None
            parsed = int(digits, 16)
        elif (
            len(text) <= 10
            and text.isascii()
            and text.isdecimal()
        ):
            parsed = int(text, 10)
        else:
            return None
    else:
        return None
    if not 0 <= parsed <= 0xFFFFFFFF:
        return None
    return f"0x{parsed:08X}"


def _windows_event_record_anchor(
    value: Any,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    return {
        "evidence_id": _model_text(
            raw.get("evidence_id"), secret_values, limit=256
        ),
        "record_index": _safe_nonnegative_int(raw.get("record_index")),
        "record_uid": _model_text(
            raw.get("record_uid"), secret_values, limit=256
        ),
        "event_time": _model_text(
            raw.get("event_time"), secret_values, limit=64
        ),
        "time_uncertain": raw.get("time_uncertain") is True,
        "event_id": _safe_optional_nonnegative_int(raw.get("event_id")),
        "channel": _model_text(raw.get("channel"), secret_values, limit=128),
        "provider": _model_text(raw.get("provider"), secret_values, limit=256),
        "computer": _model_text(raw.get("computer"), secret_values, limit=256),
        "level": _model_text(raw.get("level"), secret_values, limit=64),
    }


def _windows_event_context_from_anchor(anchor: dict[str, Any]) -> str:
    channel = str(anchor.get("channel") or "").strip().casefold()
    provider = str(anchor.get("provider") or "").strip().casefold()
    if (
        channel == "security"
        and provider == "microsoft-windows-security-auditing"
    ):
        return "security_auditing"
    if channel == "system" and provider in {
        "service control manager",
        "microsoft-windows-servicecontrolmanager",
    }:
        return "service_control_manager"
    if provider in {"microsoft-windows-powershell", "powershell"} and channel in {
        "microsoft-windows-powershell/operational",
        "windowspowershell",
    }:
        return "powershell"
    return "unclassified"


def _windows_event_classification_from_anchor(
    anchor: dict[str, Any],
) -> tuple[str, str, str] | None:
    event_id = anchor.get("event_id")
    context = _windows_event_context_from_anchor(anchor)
    security_categories = {
        4624: ("authentication_success", "info"),
        4625: ("authentication_failure", "medium"),
        4688: ("process_creation", "info"),
        4697: ("service_install", "medium"),
        4698: ("scheduled_task_created", "medium"),
        4720: ("account_created", "medium"),
        1102: ("audit_log_cleared", "high"),
        4719: ("audit_policy_changed", "medium"),
    }
    if context == "security_auditing" and event_id in security_categories:
        category, severity = security_categories[event_id]
        return category, severity, context
    if context == "service_control_manager" and event_id == 7045:
        return "service_install", "medium", context
    if context == "powershell" and event_id == 4104:
        return "powershell_script_block", "medium", context
    return None


def _safe_nonnegative_int(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _safe_optional_nonnegative_int(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _evidence_search_result(
    item: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    snippets = item.get("snippets") if isinstance(item.get("snippets"), list) else []
    projected_snippets: list[dict[str, Any]] = []
    for snippet in snippets[:MODEL_SEARCH_MAX_SNIPPETS]:
        if not isinstance(snippet, dict):
            continue
        line = snippet.get("line")
        projected_snippets.append(
            {
                "source": _model_text(snippet.get("source"), secret_values, limit=128),
                "line": line if type(line) is int and line >= 1 else None,
                "text": _model_text(
                    snippet.get("text"),
                    secret_values,
                    limit=MODEL_SEARCH_MAX_SNIPPET_CHARS,
                ),
            }
        )
    matched_fields = item.get("matched_fields")
    if not isinstance(matched_fields, list):
        matched_fields = []
    return {
        "evidence_id": _model_text(item.get("evidence_id"), secret_values, limit=256),
        "source_type": _model_text(item.get("source_type"), secret_values, limit=128),
        "original_filename": _model_text(
            item.get("original_filename"), secret_values, limit=512
        ),
        "stored_rel_path": _model_text(item.get("stored_rel_path"), secret_values),
        "sha256": _model_text(item.get("sha256"), secret_values, limit=64),
        "related_task_id": _optional_model_text(
            item.get("related_task_id"), secret_values, limit=256
        ),
        "related_command_id": _optional_model_text(
            item.get("related_command_id"), secret_values, limit=256
        ),
        "matched_fields": [
            _model_text(value, secret_values, limit=128)
            for value in matched_fields[:8]
        ],
        "snippets": projected_snippets,
        "scanned": item.get("scanned") is True,
        "skipped_reason": _optional_model_text(
            item.get("skipped_reason"), secret_values, limit=256
        ),
    }


def _notebook_model_details(
    notebook: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    guidance = (
        notebook.get("workflow_guidance")
        if isinstance(notebook.get("workflow_guidance"), dict)
        else {}
    )
    return {
        "content_type": "advisory_investigation_summary",
        "advisory_only": True,
        "confirmed_fact": False,
        "investigation_state": _project_mapping(
            notebook.get("investigation_state"),
            ("current_phase", "has_blockers", "has_recent_ai_context", "has_progress_note"),
            secret_values,
        ),
        "summary_counts": _project_mapping(
            notebook.get("summary_counts"),
            ("evidence", "tasks", "commands", "blockers", "graph_nodes", "graph_edges"),
            secret_values,
        ),
        "blockers": _project_mapping_list(
            notebook.get("blockers"),
            (
                "task_id", "title", "status", "blocker_reason", "reason",
                "required_evidence", "evidence_ids", "related_evidence_id",
            ),
            secret_values,
        ),
        "recommended_next_actions": _project_mapping_list(
            guidance.get("recommended_next_actions"),
            (
                "action_id", "action_type", "title", "reason", "priority",
                "task_refs", "evidence_refs", "context_refs", "advisory",
                "confirmed_fact", "requires_explicit_operator_action",
            ),
            secret_values,
        ),
        "required_inputs": _project_mapping_list(
            guidance.get("required_inputs"),
            (
                "input_id", "source", "title", "task_id", "evidence_ids",
                "advisory", "confirmed_fact",
            ),
            secret_values,
        ),
        "recent_evidence": _project_mapping_list(
            notebook.get("recent_evidence"),
            (
                "evidence_id", "source_type", "original_filename", "stored_rel_path",
                "sha256", "related_task_id", "related_command_id",
            ),
            secret_values,
        ),
        "recent_commands": _project_mapping_list(
            notebook.get("recent_commands"),
            (
                "command_id", "command_text", "shell_type", "exit_code", "evidence_id",
                "output_sha256", "stdout_rel_path", "stderr_rel_path",
            ),
            secret_values,
        ),
    }


def _notebook_delivery_readiness_details(
    readiness: Any,
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    if not isinstance(readiness, dict):
        return {
            "schema_version": "traceusb.case_dossier.delivery_readiness.v2",
            "status": "unavailable",
            "stages": [],
            "reason_codes": ["delivery_readiness_unavailable"],
            "next_actions": [],
            "advisory": True,
            "confirmed_fact": False,
        }
    stages = []
    for item in readiness.get("stages", [])[:5] if isinstance(readiness.get("stages"), list) else []:
        if not isinstance(item, dict):
            continue
        actions = []
        for action in item.get("next_actions", [])[:5] if isinstance(item.get("next_actions"), list) else []:
            if not isinstance(action, dict):
                continue
            actions.append(
                _project_mapping(
                    action,
                    ("action_code", "owner"),
                    secret_values,
                )
            )
        refs = item.get("refs") if isinstance(item.get("refs"), dict) else {}
        stages.append(
            {
                "stage_id": _model_text(item.get("stage_id"), secret_values, limit=64),
                "status": _model_text(item.get("status"), secret_values, limit=32),
                "reason_codes": [
                    _model_text(value, secret_values, limit=96)
                    for value in item.get("reason_codes", [])[:10]
                    if str(value)
                ] if isinstance(item.get("reason_codes"), list) else [],
                "next_actions": actions,
                "refs": _project_mapping(
                    refs,
                    (
                        "review_id", "report_id", "format", "variant", "rel_path",
                        "sha256", "handoff_id", "included_artifact_count", "verified_count",
                        "guidance_count", "manual_review_count", "run_id", "state", "result_status",
                    ),
                    secret_values,
                ),
                "authority": _model_text(item.get("authority"), secret_values, limit=160),
                "advisory": item.get("advisory") is True,
                # The model-visible projection is advisory by contract.  Do
                # not turn an upstream false flag into the boolean value
                # ``True`` through an identity check.
                "confirmed_fact": False,
            }
        )
    return {
        "schema_version": "traceusb.case_dossier.delivery_readiness.v2",
        "status": _model_text(readiness.get("status"), secret_values, limit=32),
        "stages": stages,
        "reason_codes": [
            _model_text(value, secret_values, limit=96)
            for value in readiness.get("reason_codes", [])[:20]
            if str(value)
        ] if isinstance(readiness.get("reason_codes"), list) else [],
        "next_actions": [
            _project_mapping(item, ("action_code", "owner"), secret_values)
            for item in readiness.get("next_actions", [])[:12]
            if isinstance(item, dict)
        ] if isinstance(readiness.get("next_actions"), list) else [],
        "authority": _model_text(readiness.get("authority"), secret_values, limit=160),
        "advisory": readiness.get("advisory") is True,
        # Delivery readiness is a read-only advisory projection, never a
        # confirmed fact.  Keep this explicit instead of mirroring a false
        # input via ``is False`` (which would produce True).
        "confirmed_fact": False,
    }


def _project_mapping_list(
    value: Any,
    keys: tuple[str, ...],
    secret_values: tuple[str, ...],
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [
        _project_mapping(item, keys, secret_values)
        for item in value[:MODEL_NOTEBOOK_MAX_ITEMS]
        if isinstance(item, dict)
    ]


def _project_mapping(
    value: Any,
    keys: tuple[str, ...],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {
        key: _project_detail_value(value[key], secret_values)
        for key in keys
        if key in value
    }


def _project_detail_value(value: Any, secret_values: tuple[str, ...]) -> Any:
    if value is None or type(value) in {bool, int, float}:
        return value
    if isinstance(value, str):
        return _model_text(value, secret_values)
    if isinstance(value, list):
        return [
            _project_detail_value(item, secret_values)
            for item in value[:MODEL_NOTEBOOK_MAX_ITEMS]
            if item is None or type(item) in {bool, int, float, str}
        ]
    return _model_text(value, secret_values)


def _bounded_model_value(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    depth: int = 0,
    max_depth: int = 6,
) -> Any:
    if depth > max_depth:
        return None
    if value is None or type(value) in {bool, int, float}:
        return value
    if isinstance(value, str):
        return _model_text(value, secret_values, limit=2_000)
    if isinstance(value, list):
        return [
            _bounded_model_value(
                item,
                secret_values,
                depth=depth + 1,
                max_depth=max_depth,
            )
            for item in value[:100]
        ]
    if isinstance(value, dict):
        return {
            _model_text(key, secret_values, limit=128): _bounded_model_value(
                item,
                secret_values,
                depth=depth + 1,
                max_depth=max_depth,
            )
            for key, item in islice(value.items(), 100)
        }
    return _model_text(value, secret_values, limit=2_000)


def _optional_model_text(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    limit: int = MODEL_DETAIL_TEXT_CHARS,
) -> str | None:
    if value is None or value == "":
        return None
    return _model_text(value, secret_values, limit=limit)


def _model_text(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    limit: int = MODEL_DETAIL_TEXT_CHARS,
) -> str:
    safe = redact_system_secrets(str(value or ""), secret_values)
    return safe[:limit]


def _validated_output(definition: _ToolDefinition, outcome: ToolOutcome) -> ToolOutcome:
    try:
        validated = definition.output_model.model_validate(outcome.model_dump(mode="python"), strict=True)
    except (AttributeError, ValidationError, TypeError, ValueError) as exc:
        raise ToolRegistryError("Durable tool returned an invalid typed outcome") from exc
    if not isinstance(validated, ToolOutcome):
        raise ToolRegistryError("Durable tool returned an unexpected output model")
    return validated


def _artifact(
    runtime: RuntimePaths,
    case_id: str,
    kind: str,
    rel_path: Any,
    expected_sha256: Any,
    budget: _ArtifactBudget,
) -> ArtifactRef | None:
    if budget.refs >= MAX_COLLECTED_REFS:
        return None
    rel = str(rel_path or "")
    expected = str(expected_sha256 or "").lower()
    if not rel or len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected):
        return None
    identity = (rel, expected)
    assert budget.seen_identities is not None
    assert budget.emitted_paths is not None
    if identity in budget.seen_identities or rel in budget.emitted_paths:
        return None
    budget.seen_identities.add(identity)
    try:
        resolved = runtime.abs_from_rel(rel)
        resolved.relative_to(safe_case_dir(runtime, case_id))
        if not io_path(resolved).is_file():
            return None
        size = io_path(resolved).stat().st_size
        if size > MAX_ARTIFACT_FILE_BYTES:
            return None
        assert budget.hash_cache is not None
        actual = budget.hash_cache.get(resolved)
        if actual is None:
            if budget.hashed_bytes + size > MAX_ARTIFACT_TOTAL_BYTES:
                return None
            actual = _sha256_file(resolved)
            budget.hash_cache[resolved] = actual
            budget.hashed_bytes += size
        if actual != expected:
            return None
        budget.refs += 1
        budget.emitted_paths.add(rel)
        return ArtifactRef(kind=kind[:128] or "case_artifact", rel_path=rel, sha256=actual)
    except (OSError, ValueError):
        return None


def _audit_refs(value: dict[str, Any]) -> list[str]:
    audit = value.get("audit") if isinstance(value.get("audit"), dict) else {}
    audit_id = str(audit.get("audit_id") or "")
    return [audit_id] if audit_id else []


def _collect_evidence_refs(value: Any) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()
    queue = deque([(value, 0)])
    nodes = 0
    while queue and nodes < MAX_COLLECTOR_NODES and len(refs) < MAX_COLLECTED_REFS:
        current, depth = queue.popleft()
        nodes += 1
        if depth > MAX_COLLECTOR_DEPTH:
            continue
        if isinstance(current, dict):
            remaining = max(0, MAX_COLLECTOR_NODES - nodes - len(queue))
            for key, item in islice(current.items(), remaining):
                if key in {"evidence_id", "related_evidence_id"} and str(item).startswith("EV-"):
                    ref = str(item)
                    if ref not in seen:
                        seen.add(ref)
                        refs.append(ref)
                elif key in {"evidence_ids", "evidence_refs"} and isinstance(item, list):
                    for entry in item[:MAX_COLLECTED_REFS]:
                        if len(refs) >= MAX_COLLECTED_REFS:
                            break
                        ref = str(entry)
                        if ref.startswith("EV-") and ref not in seen:
                            seen.add(ref)
                            refs.append(ref)
                else:
                    queue.append((item, depth + 1))
        elif isinstance(current, list):
            remaining = max(0, MAX_COLLECTOR_NODES - nodes - len(queue))
            queue.extend((item, depth + 1) for item in islice(current, remaining))
    return refs[:MAX_COLLECTED_REFS]


def _collect_artifact_refs(
    runtime: RuntimePaths,
    case_id: str,
    value: Any,
    budget: _ArtifactBudget | None = None,
) -> list[ArtifactRef]:
    refs: list[ArtifactRef] = []
    shared_budget = budget or _ArtifactBudget()
    queue = deque([(value, 0)])
    while queue and shared_budget.nodes < MAX_COLLECTOR_NODES and shared_budget.refs < MAX_COLLECTED_REFS:
        current, depth = queue.popleft()
        shared_budget.nodes += 1
        if depth > MAX_COLLECTOR_DEPTH:
            continue
        if isinstance(current, dict):
            rel_path = current.get("rel_path")
            expected_sha = current.get("sha256")
            if rel_path and expected_sha:
                ref = _artifact(
                    runtime,
                    case_id,
                    str(current.get("kind") or current.get("category") or "case_artifact"),
                    rel_path,
                    expected_sha,
                    shared_budget,
                )
                if ref is not None:
                    refs.append(ref)
            remaining = max(0, MAX_COLLECTOR_NODES - shared_budget.nodes - len(queue))
            queue.extend(
                (item, depth + 1)
                for _key, item in islice(current.items(), remaining)
            )
        elif isinstance(current, list):
            remaining = max(0, MAX_COLLECTOR_NODES - shared_budget.nodes - len(queue))
            queue.extend((item, depth + 1) for item in islice(current, remaining))
    deduped: list[ArtifactRef] = []
    seen: set[tuple[str, str]] = set()
    for ref in refs:
        marker = (ref.kind, ref.rel_path)
        if marker not in seen:
            seen.add(marker)
            deduped.append(ref)
    return deduped[:MAX_COLLECTED_REFS]


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with io_path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_identifier(value: Any, secret_values: tuple[str, ...]) -> str:
    return redact_system_secrets(str(value or ""), secret_values)[:256]


__all__ = [
    "DURABLE_TOOL_VERSION",
    "EmptyInput",
    "EvidenceImportStagedInput",
    "EvidenceSearchInput",
    "FinalReportDraftInput",
    "FinalReportExportInput",
    "InvestigationToolRegistry",
    "PcapAnalyzeInput",
    "PcapFilterInput",
    "RUNTIME_BUNDLE_MAX_COPIED_BYTES",
    "RUNTIME_BUNDLE_MAX_ITEM_COUNT",
    "RUNTIME_BUNDLE_MAX_MANIFEST_BYTES",
    "StagedAttachmentListInput",
    "TimelineReadInput",
    "TriageCorrelationAnalyzeInput",
    "WebLogAnalyzeInput",
    "LinuxTriageAnalyzeInput",
    "PersistenceAnalyzeInput",
    "PersistenceIndicatorInput",
    "WindowsEventAnalyzeInput",
    "YaraXScanInput",
    "ToolInputInvalid",
    "ToolNotFound",
    "ToolRegistryError",
    "WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS",
    "WindowsCommandExecuteInput",
]
