from dataclasses import dataclass
import hashlib
from typing import Sequence


CURRENT_SCHEMA_VERSION = 6


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: Sequence[str]

    @property
    def checksum(self) -> str:
        canonical = "\n".join(statement.strip() for statement in self.statements)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


V1_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE schema_migrations (
        version INTEGER NOT NULL PRIMARY KEY,
        name TEXT NOT NULL,
        checksum TEXT NOT NULL,
        applied_at TEXT NOT NULL
    )""",
    """CREATE TABLE investigation_runs (
        run_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        goal TEXT NOT NULL,
        status TEXT NOT NULL,
        planner_mode TEXT NOT NULL,
        fallback_reason TEXT NOT NULL,
        bootstrap_refs_json TEXT NOT NULL,
        plan_revision INTEGER NOT NULL,
        max_steps INTEGER NOT NULL,
        completed_step_count INTEGER NOT NULL,
        owner_instance_id TEXT NOT NULL,
        lease_expires_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        error_code TEXT NOT NULL,
        error_detail TEXT NOT NULL
    )""",
    "CREATE INDEX ix_investigation_runs_case_id ON investigation_runs (case_id)",
    "CREATE INDEX ix_investigation_runs_case_status ON investigation_runs (case_id, status)",
    "CREATE INDEX ix_investigation_runs_case_updated ON investigation_runs (case_id, updated_at)",
    """CREATE TABLE investigation_steps (
        step_id TEXT NOT NULL PRIMARY KEY,
        run_id TEXT NOT NULL,
        case_id TEXT NOT NULL,
        plan_revision INTEGER NOT NULL,
        sequence INTEGER NOT NULL,
        title TEXT NOT NULL,
        tool_name TEXT NOT NULL,
        tool_version TEXT NOT NULL,
        arguments_json TEXT NOT NULL,
        depends_on_json TEXT NOT NULL,
        status TEXT NOT NULL,
        idempotency_key TEXT NOT NULL,
        result_summary TEXT NOT NULL,
        error_code TEXT NOT NULL,
        error_detail TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        CONSTRAINT uq_investigation_steps_run_revision_sequence UNIQUE (run_id, plan_revision, sequence),
        CONSTRAINT uq_investigation_steps_case_idempotency UNIQUE (case_id, idempotency_key)
    )""",
    "CREATE INDEX ix_investigation_steps_run_id ON investigation_steps (run_id)",
    "CREATE INDEX ix_investigation_steps_case_id ON investigation_steps (case_id)",
    """CREATE TABLE agent_tool_calls (
        tool_call_id TEXT NOT NULL PRIMARY KEY,
        run_id TEXT NOT NULL,
        step_id TEXT NOT NULL,
        case_id TEXT NOT NULL,
        attempt_no INTEGER NOT NULL,
        tool_name TEXT NOT NULL,
        tool_version TEXT NOT NULL,
        category TEXT NOT NULL,
        status TEXT NOT NULL,
        idempotency_key TEXT NOT NULL,
        input_json TEXT NOT NULL,
        input_sha256 TEXT NOT NULL,
        result_summary_json TEXT NOT NULL,
        evidence_refs_json TEXT NOT NULL,
        artifact_refs_json TEXT NOT NULL,
        audit_refs_json TEXT NOT NULL,
        side_effects_json TEXT NOT NULL,
        evidence_gate_status TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        error_code TEXT NOT NULL,
        error_detail TEXT NOT NULL,
        CONSTRAINT uq_agent_tool_calls_step_attempt UNIQUE (step_id, attempt_no)
    )""",
    "CREATE INDEX ix_agent_tool_calls_run_id ON agent_tool_calls (run_id)",
    "CREATE INDEX ix_agent_tool_calls_step_id ON agent_tool_calls (step_id)",
    "CREATE INDEX ix_agent_tool_calls_case_id ON agent_tool_calls (case_id)",
)


V2_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE investigation_runs ADD COLUMN runtime_thread_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE investigation_runs ADD COLUMN runtime_turn_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE investigation_runs ADD COLUMN owner_generation INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE investigation_runs ADD COLUMN owner_observed_pid INTEGER",
    "ALTER TABLE investigation_runs ADD COLUMN terminal_artifact_rel_path TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE investigation_runs ADD COLUMN terminal_artifact_sha256 TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE investigation_runs ADD COLUMN terminal_audit_id TEXT NOT NULL DEFAULT ''",
    """CREATE UNIQUE INDEX uq_investigation_runs_runtime_turn
        ON investigation_runs (case_id, runtime_thread_id, runtime_turn_id)
        WHERE runtime_thread_id <> '' AND runtime_turn_id <> ''""",
    """CREATE UNIQUE INDEX uq_investigation_runs_case_runtime_owner
        ON investigation_runs (case_id)
        WHERE planner_mode = 'codex_runtime' AND owner_instance_id <> ''""",
    "ALTER TABLE investigation_steps ADD COLUMN runtime_call_id TEXT NOT NULL DEFAULT ''",
    """CREATE UNIQUE INDEX uq_investigation_steps_run_runtime_call
        ON investigation_steps (run_id, runtime_call_id)
        WHERE runtime_call_id <> ''""",
    "ALTER TABLE agent_tool_calls ADD COLUMN outcome_json TEXT NOT NULL DEFAULT '{}'",
    "ALTER TABLE agent_tool_calls ADD COLUMN owner_instance_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE agent_tool_calls ADD COLUMN owner_generation INTEGER NOT NULL DEFAULT 0",
)

V3_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE staged_attachments (
        attachment_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        original_filename TEXT NOT NULL,
        stored_filename TEXT NOT NULL,
        staged_abs_path TEXT NOT NULL,
        staged_rel_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        size INTEGER NOT NULL,
        status TEXT NOT NULL,
        claim_tool_call_id TEXT NOT NULL,
        claimed_source_type TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        import_audit_id TEXT NOT NULL,
        error_code TEXT NOT NULL,
        error_detail TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    "CREATE INDEX ix_staged_attachments_case_id ON staged_attachments (case_id)",
    """CREATE INDEX ix_staged_attachments_case_status_created
        ON staged_attachments (case_id, status, created_at)""",
)

V4_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE agent_confirmations (
        confirmation_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        source_run_id TEXT NOT NULL,
        source_tool_call_id TEXT NOT NULL,
        question TEXT NOT NULL,
        context TEXT NOT NULL,
        requested_action TEXT NOT NULL,
        evidence_ids_json TEXT NOT NULL,
        status TEXT NOT NULL,
        decision_note TEXT NOT NULL,
        request_audit_id TEXT NOT NULL,
        resolve_audit_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        resolved_at TEXT,
        CONSTRAINT uq_agent_confirmations_case_source_call
            UNIQUE (case_id, source_tool_call_id)
    )""",
    "CREATE INDEX ix_agent_confirmations_case_id ON agent_confirmations (case_id)",
    "CREATE INDEX ix_agent_confirmations_source_run_id ON agent_confirmations (source_run_id)",
    "CREATE INDEX ix_agent_confirmations_source_tool_call_id ON agent_confirmations (source_tool_call_id)",
    """CREATE INDEX ix_agent_confirmations_case_status_created
        ON agent_confirmations (case_id, status, created_at)""",
)

V5_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE action_approvals (
        approval_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        source_type TEXT NOT NULL,
        source_ref TEXT NOT NULL,
        source_run_id TEXT NOT NULL,
        source_tool_call_id TEXT NOT NULL,
        tool_name TEXT NOT NULL,
        policy_version TEXT NOT NULL,
        policy_profile TEXT NOT NULL,
        action_digest TEXT NOT NULL,
        action_json TEXT NOT NULL,
        target TEXT NOT NULL,
        purpose TEXT NOT NULL,
        risk_tier TEXT NOT NULL,
        risk_categories_json TEXT NOT NULL,
        risk_summary TEXT NOT NULL,
        evidence_ids_json TEXT NOT NULL,
        task_ids_json TEXT NOT NULL,
        status TEXT NOT NULL,
        operator_label TEXT NOT NULL,
        decision_note TEXT NOT NULL,
        request_audit_id TEXT NOT NULL,
        resolve_audit_id TEXT NOT NULL,
        consume_audit_id TEXT NOT NULL,
        result_audit_id TEXT NOT NULL,
        consuming_source_ref TEXT NOT NULL,
        result_status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        resolved_at TEXT,
        approval_expires_at TEXT,
        consumed_at TEXT,
        result_at TEXT,
        CONSTRAINT uq_action_approvals_case_source
            UNIQUE (case_id, source_type, source_ref)
    )""",
    "CREATE INDEX ix_action_approvals_case_id ON action_approvals (case_id)",
    "CREATE INDEX ix_action_approvals_source_type ON action_approvals (source_type)",
    "CREATE INDEX ix_action_approvals_source_ref ON action_approvals (source_ref)",
    "CREATE INDEX ix_action_approvals_source_run_id ON action_approvals (source_run_id)",
    "CREATE INDEX ix_action_approvals_source_tool_call_id ON action_approvals (source_tool_call_id)",
    "CREATE INDEX ix_action_approvals_action_digest ON action_approvals (action_digest)",
    """CREATE INDEX ix_action_approvals_case_status_created
        ON action_approvals (case_id, status, created_at)""",
)

V6_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE cloud_evidence_authorizations (
        authorization_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        policy_version TEXT NOT NULL,
        status TEXT NOT NULL,
        authorization_source TEXT NOT NULL,
        authorization_source_ref TEXT NOT NULL,
        operator_label TEXT NOT NULL,
        allowed_data_categories_json TEXT NOT NULL,
        allowed_evidence_ids_json TEXT NOT NULL,
        max_excerpt_bytes INTEGER NOT NULL,
        max_total_bytes INTEGER NOT NULL,
        bytes_committed INTEGER NOT NULL,
        create_audit_id TEXT NOT NULL,
        revoke_audit_id TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revoked_at TEXT
    )""",
    "CREATE INDEX ix_cloud_evidence_authorizations_case_id ON cloud_evidence_authorizations (case_id)",
    """CREATE INDEX ix_cloud_evidence_authorizations_case_status_created
        ON cloud_evidence_authorizations (case_id, status, created_at)""",
    """CREATE TABLE cloud_evidence_transfers (
        transfer_id TEXT NOT NULL PRIMARY KEY,
        case_id TEXT NOT NULL,
        authorization_id TEXT NOT NULL,
        run_id TEXT NOT NULL,
        tool_call_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        evidence_sha256 TEXT NOT NULL,
        data_category TEXT NOT NULL,
        byte_start INTEGER NOT NULL,
        byte_length INTEGER NOT NULL,
        excerpt_sha256 TEXT NOT NULL,
        purpose TEXT NOT NULL,
        status TEXT NOT NULL,
        committed_bytes INTEGER NOT NULL,
        prepare_audit_id TEXT NOT NULL,
        send_audit_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        sending_at TEXT,
        sent_at TEXT,
        CONSTRAINT uq_cloud_evidence_transfers_case_tool_call
            UNIQUE (case_id, tool_call_id)
    )""",
    "CREATE INDEX ix_cloud_evidence_transfers_case_id ON cloud_evidence_transfers (case_id)",
    "CREATE INDEX ix_cloud_evidence_transfers_authorization_id ON cloud_evidence_transfers (authorization_id)",
    "CREATE INDEX ix_cloud_evidence_transfers_run_id ON cloud_evidence_transfers (run_id)",
    "CREATE INDEX ix_cloud_evidence_transfers_tool_call_id ON cloud_evidence_transfers (tool_call_id)",
    "CREATE INDEX ix_cloud_evidence_transfers_evidence_id ON cloud_evidence_transfers (evidence_id)",
    """CREATE INDEX ix_cloud_evidence_transfers_case_status_created
        ON cloud_evidence_transfers (case_id, status, created_at)""",
)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="durable_investigation_run_core", statements=V1_STATEMENTS),
    Migration(version=2, name="codex_runtime_projection_recovery", statements=V2_STATEMENTS),
    Migration(version=3, name="staged_attachment_import", statements=V3_STATEMENTS),
    Migration(
        version=4,
        name="runtime_conversational_confirmation",
        statements=V4_STATEMENTS,
    ),
    Migration(
        version=5,
        name="commercial_action_approval_authority",
        statements=V5_STATEMENTS,
    ),
    Migration(
        version=6,
        name="customer_authorized_cloud_evidence_egress",
        statements=V6_STATEMENTS,
    ),
)
