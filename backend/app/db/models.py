from datetime import datetime, timezone

from sqlalchemy import Column, Index, Integer, UniqueConstraint, text
from sqlalchemy.types import String, TypeDecorator
from sqlmodel import Field, SQLModel


class UTCDateTime(TypeDecorator):
    impl = String
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()

    def process_result_value(self, value: str | datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp for persisted records."""
    return datetime.now(timezone.utc)


class CaseRecord(SQLModel, table=True):
    __tablename__ = "cases"

    case_id: str = Field(primary_key=True)
    name: str
    customer_name: str = ""
    status: str = "active"
    case_dir_abs: str = ""
    case_dir_rel: str = ""
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))


class EvidenceRecord(SQLModel, table=True):
    __tablename__ = "evidence"

    evidence_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    source_type: str
    original_filename: str
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    size: int
    parser_status: str = "pending"
    related_task_id: str | None = None
    related_command_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    notes: str = ""


class CommandRecord(SQLModel, table=True):
    __tablename__ = "commands"

    command_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    task_id: str | None = None
    generated_by: str = "ai_direct_command"
    prompt_context_id: str | None = None
    command_text: str
    shell_type: str = "powershell"
    cwd_abs: str = ""
    cwd_rel: str = ""
    traceusb_home_abs: str = ""
    case_dir_abs: str = ""
    stdout_abs_path: str = ""
    stderr_abs_path: str = ""
    stdout_rel_path: str = ""
    stderr_rel_path: str = ""
    evidence_abs_path: str = ""
    evidence_rel_path: str = ""
    output_sha256: str = ""
    exit_code: int | None = None
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    evidence_id: str | None = None


class TaskRecord(SQLModel, table=True):
    __tablename__ = "tasks"

    task_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    title: str
    status: str = "ready"
    priority: int = 50
    blocker_reason: str = ""
    related_evidence_id: str | None = None
    source: str = "manual"
    source_ref: str = ""
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))


class GraphNodeRecord(SQLModel, table=True):
    __tablename__ = "graph_nodes"

    node_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    node_type: str
    label: str
    status: str = "active"
    properties_json: str = "{}"


class GraphEdgeRecord(SQLModel, table=True):
    __tablename__ = "graph_edges"

    edge_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    source_node_id: str
    target_node_id: str
    edge_type: str
    evidence_id: str | None = None


class AuditEventRecord(SQLModel, table=True):
    __tablename__ = "audit_events"

    audit_id: str = Field(primary_key=True)
    case_id: str | None = Field(default=None, index=True)
    action_type: str
    target: str = ""
    details_json: str = "{}"
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))


class StagedAttachmentRecord(SQLModel, table=True):
    __tablename__ = "staged_attachments"
    __table_args__ = (
        Index(
            "ix_staged_attachments_case_status_created",
            "case_id",
            "status",
            "created_at",
        ),
    )

    attachment_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    original_filename: str
    stored_filename: str
    staged_abs_path: str
    staged_rel_path: str
    sha256: str
    size: int
    status: str = "staged"
    claim_tool_call_id: str = ""
    claimed_source_type: str = ""
    evidence_id: str = ""
    import_audit_id: str = ""
    error_code: str = ""
    error_detail: str = ""
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )


class AgentConfirmationRecord(SQLModel, table=True):
    __tablename__ = "agent_confirmations"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "source_tool_call_id",
            name="uq_agent_confirmations_case_source_call",
        ),
        Index(
            "ix_agent_confirmations_case_status_created",
            "case_id",
            "status",
            "created_at",
        ),
    )

    confirmation_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    source_run_id: str = Field(index=True)
    source_tool_call_id: str = Field(index=True)
    question: str
    context: str = ""
    requested_action: str
    evidence_ids_json: str = "[]"
    status: str = "pending"
    decision_note: str = ""
    request_audit_id: str
    resolve_audit_id: str = ""
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    resolved_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )


class ActionApprovalRecord(SQLModel, table=True):
    __tablename__ = "action_approvals"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "source_type",
            "source_ref",
            name="uq_action_approvals_case_source",
        ),
        Index(
            "ix_action_approvals_case_status_created",
            "case_id",
            "status",
            "created_at",
        ),
    )

    approval_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    source_type: str = Field(index=True)
    source_ref: str = Field(index=True)
    source_run_id: str = Field(default="", index=True)
    source_tool_call_id: str = Field(default="", index=True)
    tool_name: str
    policy_version: str
    policy_profile: str
    action_digest: str = Field(index=True)
    action_json: str
    target: str
    purpose: str
    risk_tier: str
    risk_categories_json: str = "[]"
    risk_summary: str
    evidence_ids_json: str = "[]"
    task_ids_json: str = "[]"
    status: str = "pending"
    operator_label: str = ""
    decision_note: str = ""
    request_audit_id: str
    resolve_audit_id: str = ""
    consume_audit_id: str = ""
    result_audit_id: str = ""
    consuming_source_ref: str = ""
    result_status: str = ""
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    resolved_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )
    approval_expires_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )
    consumed_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )
    result_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )


class CloudEvidenceAuthorizationRecord(SQLModel, table=True):
    __tablename__ = "cloud_evidence_authorizations"
    __table_args__ = (
        Index(
            "ix_cloud_evidence_authorizations_case_status_created",
            "case_id",
            "status",
            "created_at",
        ),
    )

    authorization_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    policy_version: str
    status: str = "active"
    authorization_source: str
    authorization_source_ref: str
    operator_label: str
    allowed_data_categories_json: str = "[]"
    allowed_evidence_ids_json: str = "[]"
    max_excerpt_bytes: int
    max_total_bytes: int
    bytes_committed: int = 0
    create_audit_id: str
    revoke_audit_id: str = ""
    valid_from: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    expires_at: datetime = Field(sa_column=Column(UTCDateTime(), nullable=False))
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    revoked_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )


class CloudEvidenceTransferRecord(SQLModel, table=True):
    __tablename__ = "cloud_evidence_transfers"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "tool_call_id",
            name="uq_cloud_evidence_transfers_case_tool_call",
        ),
        Index(
            "ix_cloud_evidence_transfers_case_status_created",
            "case_id",
            "status",
            "created_at",
        ),
    )

    transfer_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    authorization_id: str = Field(index=True)
    run_id: str = Field(index=True)
    tool_call_id: str = Field(index=True)
    evidence_id: str = Field(index=True)
    evidence_sha256: str
    data_category: str
    byte_start: int
    byte_length: int
    excerpt_sha256: str
    purpose: str
    status: str = "prepared"
    committed_bytes: int = 0
    prepare_audit_id: str
    send_audit_id: str = ""
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(UTCDateTime(), nullable=False),
    )
    sending_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )
    sent_at: datetime | None = Field(
        default=None,
        sa_column=Column(UTCDateTime(), nullable=True),
    )


class SchemaMigrationRecord(SQLModel, table=True):
    __tablename__ = "schema_migrations"

    version: int = Field(primary_key=True)
    name: str
    checksum: str
    applied_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime(), nullable=False))


class InvestigationRunRecord(SQLModel, table=True):
    __tablename__ = "investigation_runs"
    __table_args__ = (
        Index("ix_investigation_runs_case_status", "case_id", "status"),
        Index("ix_investigation_runs_case_updated", "case_id", "updated_at"),
        Index(
            "uq_investigation_runs_runtime_turn",
            "case_id",
            "runtime_thread_id",
            "runtime_turn_id",
            unique=True,
            sqlite_where=text("runtime_thread_id <> '' AND runtime_turn_id <> ''"),
        ),
        Index(
            "uq_investigation_runs_case_runtime_owner",
            "case_id",
            unique=True,
            sqlite_where=text("planner_mode = 'codex_runtime' AND owner_instance_id <> ''"),
        ),
    )

    run_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    goal: str
    status: str
    planner_mode: str
    fallback_reason: str = ""
    bootstrap_refs_json: str = "[]"
    plan_revision: int = 1
    max_steps: int = 10
    completed_step_count: int = 0
    owner_instance_id: str = ""
    lease_expires_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime(), nullable=False))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime(), nullable=False))
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    error_code: str = ""
    error_detail: str = ""
    runtime_thread_id: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )
    runtime_turn_id: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )
    owner_generation: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )
    owner_observed_pid: int | None = Field(default=None, sa_column=Column(Integer, nullable=True))
    terminal_artifact_rel_path: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )
    terminal_artifact_sha256: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )
    terminal_audit_id: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )


class InvestigationStepRecord(SQLModel, table=True):
    __tablename__ = "investigation_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "plan_revision", "sequence", name="uq_investigation_steps_run_revision_sequence"),
        UniqueConstraint("case_id", "idempotency_key", name="uq_investigation_steps_case_idempotency"),
        Index(
            "uq_investigation_steps_run_runtime_call",
            "run_id",
            "runtime_call_id",
            unique=True,
            sqlite_where=text("runtime_call_id <> ''"),
        ),
    )

    step_id: str = Field(primary_key=True)
    run_id: str = Field(index=True)
    case_id: str = Field(index=True)
    plan_revision: int = 1
    sequence: int
    title: str
    tool_name: str
    tool_version: str
    arguments_json: str
    depends_on_json: str = "[]"
    status: str
    idempotency_key: str
    result_summary: str = ""
    error_code: str = ""
    error_detail: str = ""
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime(), nullable=False))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime(), nullable=False))
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    runtime_call_id: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )


class AgentToolCallRecord(SQLModel, table=True):
    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        UniqueConstraint("step_id", "attempt_no", name="uq_agent_tool_calls_step_attempt"),
    )

    tool_call_id: str = Field(primary_key=True)
    run_id: str = Field(index=True)
    step_id: str = Field(index=True)
    case_id: str = Field(index=True)
    attempt_no: int
    tool_name: str
    tool_version: str
    category: str
    status: str
    idempotency_key: str
    input_json: str
    input_sha256: str
    result_summary_json: str = "{}"
    evidence_refs_json: str = "[]"
    artifact_refs_json: str = "[]"
    audit_refs_json: str = "[]"
    side_effects_json: str = "{}"
    evidence_gate_status: str = "not_applicable"
    started_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(UTCDateTime(), nullable=True))
    error_code: str = ""
    error_detail: str = ""
    outcome_json: str = Field(
        default="{}",
        sa_column=Column(String, nullable=False, server_default=text("'{}'")),
    )
    owner_instance_id: str = Field(
        default="",
        sa_column=Column(String, nullable=False, server_default=text("''")),
    )
    owner_generation: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )
