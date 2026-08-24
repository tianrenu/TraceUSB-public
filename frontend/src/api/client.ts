export interface MiniMaxSettings {
  configured: boolean;
  base_url?: string;
  model?: string;
}

export interface RuntimeAvailableCase {
  case_id: string;
  name: string;
  customer_name: string;
  status: string;
  case_dir_abs?: string;
  case_dir_rel?: string;
  created_at?: string;
  updated_at?: string;
}

export interface RuntimeSettings {
  minimax: MiniMaxSettings;
  traceusb_home_abs: string;
  cases_root_abs: string;
  default_cases_root_abs: string;
  admin: {
    is_admin: boolean;
  };
  agent_loop_max_steps: number;
  active_case_id: string | null;
  available_cases: RuntimeAvailableCase[];
  recent_case_ids: string[];
  warnings: string[];
}

export interface CreateCaseRequest {
  case_id: string;
  name: string;
  customer_name: string;
}

export interface CreateCaseResponse extends RuntimeAvailableCase {
  case_dir_abs: string;
  case_dir_rel: string;
  created: true;
}

export interface CaseBootstrapSideEffects {
  writes_case_db: boolean;
  writes_audit_log: boolean;
  calls_llm: boolean;
  executes_command: boolean;
  creates_evidence: boolean;
  creates_confirmed_fact: boolean;
}

export interface CaseBootstrapAuthority {
  bootstrap_id: string;
  operator_label: string;
  authorization_basis: string;
  authorized_target_scope: string;
  investigation_objective: string;
  authorization_confirmed: true;
  action_policy_profile: string;
  payload_sha256: string;
  completed_at: string;
  workflow_state_only: true;
  confirmed_fact: false;
  audit: {
    audit_id: string;
    action_type: "case.bootstrap.completed" | string;
  };
  replayed: boolean;
}

export interface CaseBootstrapResponse {
  schema_version: "traceusb.case_bootstrap.v1" | string;
  case_id: string;
  status: "pending" | "completed" | string;
  completed: boolean;
  bootstrap: CaseBootstrapAuthority | null;
  side_effects: CaseBootstrapSideEffects;
}

export interface CompleteCaseBootstrapRequest {
  operator_label: string;
  authorization_basis: string;
  authorized_target_scope: string;
  investigation_objective: string;
  authorization_confirmed: true;
}

export interface SystemReadinessCheck {
  id: string;
  label: string;
  status: "pass" | "warning" | "error" | string;
  description: string;
}

export interface SystemReadinessGuidance {
  id: string;
  title: string;
  status: "pass" | "warning" | "error" | "manual_check" | "next" | string;
  evidence_key: string;
  action: string;
  confirmed_fact: boolean;
}

export interface SystemReadinessResponse {
  schema_version: string;
  generated_at: string;
  overall_status: "ready" | "warning" | "error" | string;
  traceusb_home_abs: string;
  traceusb_home_rel: string;
  cases_root_abs: string;
  cases_root_rel: string;
  backend: Record<string, unknown>;
  runtime: {
    status: string;
    python_abs_path: string;
    python_rel_path: string;
    runtime_kind: string;
    python_under_home: boolean;
    is_embedded: boolean;
    runtime_info_rel_path: string;
    runtime_info_valid: boolean;
    warnings: string[];
  };
  manifest: {
    status: string;
    verified: boolean;
    file_count: number;
    missing_count: number;
    mismatch_count: number;
    unexpected_count: number;
    error: string;
  };
  config: {
    status: string;
    config_dir_abs: string;
    config_dir_rel: string;
    file_names: string[];
    local_env_example_present: boolean;
    local_env_present: boolean;
    runtime_settings_present: boolean;
    warnings: string[];
  };
  minimax: MiniMaxSettings;
  action_policy: {
    policy_version: string;
    profile: "prototype_full_access" | "commercial_5a" | string;
    commercial_5a_enabled: boolean;
  };
  tshark_protocol_analysis: {
    component: "tshark_protocol_analysis";
    status: "ready" | "missing" | "invalid" | "unsupported" | string;
    reason_code: string;
    engine_version: string;
    expected_version: string;
    pack_manifest_sha256: string;
    file_count: number;
    total_bytes: number;
    header_pcap_analysis_available: boolean;
    deep_protocol_analysis_available: boolean;
  };
  registry_hive_analysis: {
    component: "registry_hive_analysis";
    status: "ready" | "missing" | "invalid" | "unsupported" | string;
    reason_code: string;
    expected_commit: string;
    pack_manifest_sha256: string;
    file_count: number;
    total_bytes: number;
    transaction_log_recovery_included: false;
    network_required: false;
    analysis_available: boolean;
    preparation_script_rel_path: string;
  };
  yara_x_scan: {
    component: "yara_x_scan";
    status: "ready" | "missing" | "invalid" | "unsupported" | string;
    reason_code: string;
    engine_version: string;
    source_commit: string;
    pack_manifest_sha256: string;
    file_count: number;
    total_bytes: number;
    binary_authenticode_signed: false;
    code_signing_verified: false;
    public_binary_ready: false;
    transitive_dependency_license_review_complete: false;
    network_required: false;
    analysis_available: boolean;
    preparation_script_rel_path: string;
  };
  admin: {
    is_admin: boolean;
    status: string;
  };
  checklist: SystemReadinessCheck[];
  operator_guidance: SystemReadinessGuidance[];
  side_effects: Record<string, boolean>;
}

export type ShellType = "powershell" | "cmd";

export interface RunCommandRequest {
  case_id: string;
  command_id: string;
  shell_type: ShellType;
  command_text: string;
  timeout_seconds: number;
  target?: string;
  purpose?: string;
  evidence_ids?: string[];
  task_ids?: string[];
  policy_approval_id?: string;
}

export interface CommandResult {
  command_id: string;
  case_id: string;
  command_text: string;
  shell_type: ShellType | string;
  traceusb_home_abs: string;
  case_dir_abs: string;
  cwd_abs: string;
  cwd_rel: string;
  stdout_abs_path: string;
  stderr_abs_path: string;
  stdout_rel_path: string;
  stderr_rel_path: string;
  evidence_abs_path: string;
  evidence_rel_path: string;
  output_sha256: string;
  exit_code: number;
  started_at: string;
  finished_at: string;
  evidence_id: string;
  disposition?: string;
  audit_id?: string;
  policy_approval_id?: string;
  policy_audit_ids?: string[];
}

export interface ArtifactViewRequest {
  ref_type: "evidence" | "command" | "rel_path";
  ref: string;
  artifact: "raw" | "stdout" | "stderr" | "evidence" | "file";
  offset?: number;
  limit?: number;
}

export interface ArtifactViewResponse {
  case_id: string;
  ref_type: string;
  ref: string;
  artifact: string;
  rel_path: string;
  abs_path: string;
  filename: string;
  size: number;
  sha256: string;
  offset: number;
  limit: number;
  returned_bytes: number;
  next_offset: number | null;
  truncated: boolean;
  is_binary: boolean;
  encoding: string;
  content_text: string;
  warnings: string[];
  side_effects: Record<string, boolean>;
}

export interface EvidencePackRetrieveRequest {
  query: string;
  limit?: number;
  snippet_chars?: number;
}

export interface EvidencePackResult {
  rank: number;
  score: number;
  source_type: string;
  source_ref: string;
  title: string;
  rel_path: string;
  abs_path?: string;
  sha256?: string;
  evidence_ids: string[];
  matched_terms: string[];
  snippet: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface EvidencePackResponse {
  schema_version: string;
  case_id: string;
  query: string;
  limit: number;
  snippet_chars: number;
  results: EvidencePackResult[];
  side_effects: Record<string, boolean>;
  warnings: string[];
}

export type LoopStatus = "stopped" | "llm_parse_error" | "max_steps_reached";

export interface DirectCommandLoopRequest {
  case_id: string;
  objective: string;
  max_steps: number;
  use_evidence_pack?: boolean;
  evidence_pack_query?: string;
}

export interface DirectCommandLoopStep {
  step_index: number;
  action: "run_command" | "stop";
  command_id?: string;
  command_text?: string;
  shell_type?: ShellType | string;
  reason?: string;
  prompt_context_id?: string;
  exit_code?: number | null;
  evidence_id?: string;
  stdout_rel_path?: string;
  stderr_rel_path?: string;
  evidence_rel_path?: string;
  output_sha256?: string;
  stdout_head?: string;
  stdout_tail?: string;
  stderr_head?: string;
  stderr_tail?: string;
  summary?: string;
  next_steps?: string[];
}

export interface AgentLoopContextArtifact {
  context_id: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit?: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface AgentLoopContextSummary {
  context_id: string;
  rel_path: string;
  abs_path: string;
  sha256: string;
  objective: string;
  status: LoopStatus;
  step_count: number;
  evidence_ids: string[];
  created_at?: string;
}

export interface AgentLoopContextPacket {
  schema_version: string;
  context_id: string;
  case_id: string;
  objective: string;
  status: LoopStatus;
  max_steps: number;
  summary: string;
  evidence_ids: string[];
  steps: Array<
    DirectCommandLoopStep & {
      ai_reason?: string;
      advisory_fields?: string[];
      evidence_rel_path?: string;
    }
  >;
  progress_note: string;
  review_notes: string[];
  side_effects: Record<string, boolean>;
}

export interface AgentLoopContextListResponse {
  case_id: string;
  contexts: AgentLoopContextSummary[];
  warnings: string[];
}

export interface DirectCommandLoopResponse {
  case_id: string;
  objective: string;
  status: LoopStatus;
  max_steps: number;
  steps: DirectCommandLoopStep[];
  summary: string;
  progress_note: string;
  evidence_ids: string[];
  context_packet?: AgentLoopContextArtifact;
  evidence_pack?: EvidencePackResponse;
}

export interface AgentChatRequest {
  case_id: string;
  message: string;
  conversation_context?: Array<{ turn_id: string }>;
  material_refs?: AgentTurnMaterialRef[];
}

export type AgentTurnMaterialKind = "attachment" | "evidence";

export interface AgentTurnMaterialRef {
  kind: AgentTurnMaterialKind;
  id: string;
}

export type StagedAttachmentStatus =
  | "staged"
  | "importing"
  | "imported"
  | "invalid"
  | "outcome_unknown";

export interface StagedAttachment {
  attachment_id: string;
  case_id: string;
  original_filename: string;
  stored_filename: string;
  staged_rel_path: string;
  sha256: string;
  size: number;
  status: StagedAttachmentStatus;
  claim_tool_call_id: string;
  claimed_source_type: string;
  evidence_id: string;
  import_audit_id: string;
  error_code: string;
  error_detail: string;
  created_at: string;
  updated_at: string;
  audit_id?: string | null;
}

export interface StagedAttachmentListResponse {
  attachments: StagedAttachment[];
}

export type AgentConfirmationStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "orphaned";

export interface AgentConfirmation {
  schema_version: string;
  confirmation_id: string;
  status: AgentConfirmationStatus;
  question?: string;
  context?: string;
  requested_action?: string;
  evidence_ids?: string[];
  source_run_id?: string;
  source_tool_call_id?: string;
  request_audit_id?: string;
  decision_note?: string;
  resolve_audit_id?: string | null;
  created_at?: string;
  resolved_at?: string | null;
  advisory_only: boolean;
  confirmed_fact: false;
  workflow_state_not_confirmed_fact?: boolean;
  diagnostic?: string;
}

export interface AgentConfirmationListResponse {
  schema_version: string;
  case_id: string;
  confirmations: AgentConfirmation[];
  invalid_count: number;
  advisory_only: boolean;
  confirmed_fact: false;
}

export interface AgentConfirmationResolveResponse {
  confirmation: AgentConfirmation;
  evidence_refs: string[];
  audit_refs: string[];
  already_resolved: boolean;
  continuation_message: string;
}

export type ActionApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "consumed"
  | "expired"
  | "orphaned";

export interface ActionApprovalAction {
  policy_version: string;
  policy_profile: "commercial_5a" | string;
  tool_name: string;
  origin: "runtime" | "direct_command" | string;
  command_text: string;
  shell_type: ShellType | string;
  timeout_seconds: number;
  cwd_rel: string;
  target: string;
  purpose: string;
  evidence_ids: string[];
  task_ids: string[];
}

export interface ActionApproval {
  schema_version: string;
  approval_id: string;
  case_id?: string;
  source_type: "runtime" | "direct_command" | string;
  source_ref: string;
  source_run_id?: string;
  source_tool_call_id?: string;
  tool_name?: string;
  policy_version?: string;
  policy_profile?: "commercial_5a" | string;
  action_digest?: string;
  action?: ActionApprovalAction;
  target?: string;
  purpose?: string;
  risk_tier?: "state_change" | "critical" | string;
  risk_categories?: string[];
  risk_summary?: string;
  evidence_ids?: string[];
  task_ids?: string[];
  status: ActionApprovalStatus;
  durable_status?: "pending" | "approved" | "rejected" | "consumed" | string;
  expired?: boolean;
  operator_label?: string;
  operator_label_is_self_declared?: true;
  operator_label_is_authenticated_identity?: false;
  decision_note?: string;
  request_audit_id?: string;
  resolve_audit_id?: string | null;
  consume_audit_id?: string | null;
  result_audit_id?: string | null;
  consuming_source_ref?: string;
  result_status?: string;
  result_command_id?: string;
  result_evidence_id?: string;
  created_at?: string;
  resolved_at?: string | null;
  approval_expires_at?: string | null;
  consumed_at?: string | null;
  result_at?: string | null;
  one_action?: true;
  one_use?: true;
  ttl_seconds?: number;
  workflow_security_state?: true;
  confirmed_fact: false;
  diagnostic?: string;
}

export interface ActionApprovalListResponse {
  schema_version: string;
  case_id: string;
  approvals: ActionApproval[];
  invalid_count: number;
  orphaned_count: number;
  operator_label_is_self_declared: true;
  operator_label_is_authenticated_identity: false;
  confirmed_fact: false;
}

export interface ActionApprovalResolveResponse {
  approval: ActionApproval;
  already_resolved: boolean;
  audit_refs: string[];
  operator_label_is_self_declared: true;
  operator_label_is_authenticated_identity: false;
}

export type CloudEvidenceDataCategory =
  | "security_log"
  | "network_capture_text"
  | "host_triage_text"
  | "event_record_text"
  | "configuration_text"
  | "customer_note"
  | "other_text";

export type CloudEvidenceAuthorizationStatus = "active" | "revoked" | "expired";

export interface CloudEvidenceAuthorization {
  case_id: string;
  authorization_id: string;
  policy_version: "traceusb.cloud_evidence_egress.v1" | string;
  status: CloudEvidenceAuthorizationStatus | string;
  authorization_source: string;
  authorization_source_ref: string;
  operator_label: string;
  self_declared_operator: true;
  authenticated_identity: false;
  allowed_data_categories: CloudEvidenceDataCategory[];
  allowed_evidence_ids: string[];
  max_excerpt_bytes: number;
  max_total_bytes: number;
  bytes_committed: number;
  remaining_bytes: number;
  valid_from: string;
  expires_at: string;
  created_at: string;
  updated_at: string;
  revoked_at?: string | null;
  create_audit_id: string;
  revoke_audit_id?: string | null;
  raw_excerpt_in_audit: false;
}

export interface CloudEvidenceAuthorizationPolicy {
  policy_version: "traceusb.cloud_evidence_egress.v1" | string;
  default_deny: true;
  max_authorization_ttl_seconds: number;
  max_excerpt_bytes: number;
  max_total_bytes: number;
  data_categories: CloudEvidenceDataCategory[];
}

export interface CloudEvidenceAuthorizationListResponse {
  authorizations: CloudEvidenceAuthorization[];
  policy: CloudEvidenceAuthorizationPolicy;
  raw_excerpt_in_response: false;
}

export interface CloudEvidenceAuthorizationCreateRequest {
  case_id: string;
  authorization_source: string;
  authorization_source_ref: string;
  operator_label: string;
  allowed_data_categories: CloudEvidenceDataCategory[];
  allowed_evidence_ids: string[];
  expires_at: string;
  max_excerpt_bytes: number;
  max_total_bytes: number;
}

export type CloudEvidenceTransferStatus =
  | "prepared"
  | "sending"
  | "sent"
  | "outcome_unknown";

export interface CloudEvidenceTransfer {
  case_id: string;
  authorization_id: string;
  transfer_id: string;
  run_id: string;
  tool_call_id: string;
  evidence_id: string;
  evidence_sha256: string;
  data_category: CloudEvidenceDataCategory | string;
  byte_start: number;
  byte_length: number;
  excerpt_sha256: string;
  purpose: string;
  status: CloudEvidenceTransferStatus | string;
  committed_bytes: number;
  prepare_audit_id: string;
  send_audit_id?: string | null;
  created_at: string;
  sending_at?: string | null;
  sent_at?: string | null;
  raw_excerpt_in_audit: false;
  raw_excerpt_in_payload: false;
}

export interface CloudEvidenceTransferListResponse {
  transfers: CloudEvidenceTransfer[];
  raw_excerpt_in_response: false;
}

export interface CommandApprovalRequiredDetail {
  code: "action_approval_required";
  message: string;
  approval: {
    approval_id: string;
    status: "pending";
    policy_version: string;
    policy_profile: "commercial_5a" | string;
    action_digest: string;
    target: string;
    purpose: string;
    risk_tier: string;
    risk_categories: string[];
    approval_expires_at?: string | null;
    one_action: true;
    one_use: true;
  };
  audit_refs: string[];
  command_executed: false;
}

export class CommandApprovalRequiredError extends Error {
  readonly detail: CommandApprovalRequiredDetail;

  constructor(detail: CommandApprovalRequiredDetail) {
    super(detail.message);
    this.name = "CommandApprovalRequiredError";
    this.detail = detail;
  }
}

export class ApiRequestError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(message: string, status: number, detail: unknown = null) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.detail = detail;
  }
}

export interface AgentArtifactRef {
  kind: string;
  rel_path: string;
  sha256: string;
}

export interface AgentBlocker {
  blocker_id?: string;
  source?: string;
  tool_name?: string;
  title: string;
  message: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface AgentPlanStep {
  step: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  status: string;
}

export interface AgentImageOcrRegion {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface AgentToolCall {
  tool_call_id: string;
  tool_name: string;
  status: string;
  arguments_summary: Record<string, unknown>;
  result_summary: string;
  evidence_refs: string[];
  artifact_refs: AgentArtifactRef[];
  audit_refs: string[];
  blockers: AgentBlocker[];
  graph_refs?: {
    node_id: string;
    edge_ids: string[];
    classification: "hypothesis";
    advisory: true;
    confirmed_fact: false;
  };
  confirmation_request?: AgentConfirmation;
  pcap_protocol_result?: {
    schema_version: "traceusb.pcap_protocol_console_result.v1";
    status: string;
    error_code: string;
    coverage: {
      requested_packet_start?: number | null;
      page_packet_start?: number | null;
      page_packet_end?: number | null;
      page_packet_count?: number | null;
      page_size?: number | null;
      has_more?: boolean;
      next_packet_start?: number | null;
      capture_eof_observed?: boolean;
      scan_boundary_reached?: boolean;
      coverage_complete_for_capture?: boolean;
      page_start_beyond_last_packet?: boolean;
      page_boundary_may_limit_reassembly?: boolean;
    };
    page_request: {
      packet_start?: number | null;
      page_size?: number | null;
      page_end?: number | null;
      read_endpoint?: number | null;
    };
    observation_counts: Partial<
      Record<
        | "protocols"
        | "flows"
        | "arp"
        | "icmp"
        | "dns"
        | "tls"
        | "http"
        | "hint_matches",
        number
      >
    >;
    limitations: string[];
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    incident_attribution: false;
  };
  windows_host_collection_result?: {
    schema_version: "traceusb.windows_host_collection_console_result.v1";
    status: string;
    error_code: string;
    collection_id: string;
    host_name: string;
    observed_start: string;
    observed_end: string;
    collection_status: string;
    sections: Array<{
      collector: "processes" | "tcp_connections" | "services";
      status: "completed" | "failed";
      error_code: string;
      row_limit: number;
      row_count: number;
      has_more: boolean;
      evidence_id: string;
      source_command_id: string;
      source_command_evidence_id: string;
    }>;
    coverage: {
      requested_collectors?: number | null;
      completed_collectors?: number | null;
      failed_collectors?: number | null;
      row_limit_reached?: boolean;
      tcp_only?: boolean;
    };
    limitations: string[];
    advisory_only: true;
    confirmed_fact: false;
    host_compromise_confirmed: false;
    incident_attribution: false;
    raw_command_output_returned: false;
  };
  windows_persistence_collection_result?: {
    schema_version: "traceusb.windows_persistence_collection_console_result.v1";
    status: string;
    error_code: string;
    collection_id: string;
    host_name: string;
    observed_start: string;
    observed_end: string;
    collection_status: "completed" | "partial" | "failed" | "";
    sections: Array<{
      collector:
        | "scheduled_tasks"
        | "startup_commands"
        | "run_keys"
        | "wmi_persistence";
      status: "completed" | "failed";
      error_code: string;
      row_limit: number;
      row_count: number;
      has_more: boolean;
      observed_at: string;
      evidence_id: string;
      source_type: string;
      source_command_id: string;
      source_command_evidence_id: string;
      command_audit_id: string;
    }>;
    coverage: {
      requested_collectors?: number | null;
      completed_collectors?: number | null;
      failed_collectors?: number | null;
      row_limit_reached?: boolean;
      run_keys_loaded_hives_best_effort?: boolean;
      wmi_namespace?: "root\\subscription";
    };
    limitations: string[];
    adopted: boolean;
    snapshot_only: true;
    remote_execution: false;
    credential_use: false;
    host_state_changed: false;
    raw_command_output_returned: false;
    raw_stderr_returned: false;
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    incident_attribution: false;
    host_compromise_confirmed: false;
  };
  windows_authenticode_result?: {
    schema_version: "traceusb.windows_authenticode_console_result.v1";
    status: string;
    error_code: string;
    observed_at: string;
    trust: {
      status:
        | "valid"
        | "not_signed"
        | "hash_mismatch"
        | "untrusted_root"
        | "expired"
        | "revoked"
        | "wrong_usage"
        | "explicit_distrust"
        | "subject_not_trusted"
        | "chain_error"
        | "unsupported"
        | "trust_error"
        | "";
      hresult: string;
      signature_present: boolean;
      signature_integrity_valid: boolean | null;
      current_host_trust_accepted: boolean;
    } | null;
    signer_certificate: {
      subject: string;
      issuer: string;
      thumbprint_sha1: string;
      certificate_sha256: string;
      serial_number: string;
      not_before_utc: string;
      not_after_utc: string;
      signature_algorithm_oid: string;
      public_key_algorithm_oid: string;
      enhanced_key_usages: Array<{
        oid: string;
        name: string;
      }>;
    } | null;
    engine: {
      name?: string;
      powershell_version?: string;
      script_sha256?: string;
      job_object_used?: boolean;
    };
    coverage: Partial<
      Record<
        | "source_evidence_verified_before"
        | "source_evidence_verified_after"
        | "embedded_signature_checked"
        | "catalog_signature_checked"
        | "primary_signature_only"
        | "network_retrieval_disabled"
        | "revocation_checked"
        | "current_host_trust_store_used"
        | "sample_executed"
        | "external_lookup_performed",
        boolean
      >
    >;
    limitations: string[];
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    host_infection_confirmed: false;
    incident_attribution: false;
    sample_executed: false;
    external_lookup_performed: false;
    raw_payload_not_returned: true;
    host_path_not_returned: true;
  };
  image_ocr_result?: {
    schema_version: "traceusb.image_ocr_console_result.v1";
    status: string;
    error_code: string;
    evidence_id: string;
    observed_at: string;
    engine: {
      name?: string;
      powershell_version?: string;
      script_sha256?: string;
      recognizer_language?: string;
      available_recognizer_languages?: string[];
      max_image_dimension?: number;
      job_object_used?: boolean;
    };
    available_recognizer_languages: string[];
    image: {
      format: "png" | "jpeg";
      width: number;
      height: number;
      pixel_count: number;
    } | null;
    text_chunks: string[];
    text_observed: boolean;
    text_character_count: number;
    returned_text_character_count: number;
    text_truncated: boolean;
    text_angle_degrees: number | null;
    line_count: number;
    returned_line_count: number;
    lines_truncated: boolean;
    word_count: number;
    returned_word_count: number;
    words_truncated: boolean;
    lines: Array<{
      line_index: number;
      text: string;
      text_truncated: boolean;
      region: AgentImageOcrRegion | null;
      words: Array<{
        word_index: number;
        text: string;
        region: AgentImageOcrRegion;
      }>;
    }>;
    ioc_candidates: Array<{
      candidate_id: string;
      kind: "ipv4" | "domain" | "url" | "hash" | "email";
      value: string;
      line_index: number;
      region: AgentImageOcrRegion | null;
      ocr_derived: true;
      confirmed_fact: false;
    }>;
    coverage: Partial<
      Record<
        | "source_evidence_verified_before"
        | "source_evidence_verified_after"
        | "image_byte_limit"
        | "image_dimension_limit"
        | "image_pixel_limit"
        | "text_character_limit"
        | "line_limit"
        | "word_limit"
        | "line_word_limit"
        | "network_used"
        | "language_or_model_downloaded"
        | "raw_image_returned",
        number | boolean | null
      >
    >;
    limitations: string[];
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    host_infection_confirmed: false;
    incident_attribution: false;
    external_lookup_performed: false;
    network_used: false;
    raw_image_not_returned: true;
    host_path_not_returned: true;
    ocr_text_is_not_original_image_fact: true;
    ioc_candidates_are_ocr_derived: true;
    zero_text_is_not_absence_proof: true;
  };
  registry_hive_result?: {
    schema_version: "traceusb.registry_hive_console_result.v1";
    status: string;
    error_code: string;
    evidence_id: string;
    requested_key_paths: string[];
    observed_at: string;
    engine: {
      name?: string;
      commit?: string;
      engine_commit?: string;
      pack_manifest_sha256?: string;
      pack_lock_sha256?: string;
      helper_sha256?: string;
      request_sha256?: string;
      job_object_used?: boolean;
      peak_private_commit_bytes?: number;
    };
    hive: {
      hive_type: string;
      format_major: number | null;
      format_minor: number | null;
      primary_file: boolean;
      sequence1: number | null;
      sequence2: number | null;
      sequence_numbers_match: boolean;
      checksum_valid: boolean;
      recovery_required_header: boolean;
      recovery_required_data: boolean;
      base_hive_may_be_stale_or_inconsistent: boolean;
      transaction_logs_applied: false;
      modification_time_utc: string;
    } | null;
    keys: Array<{
      requested_path: string;
      found: boolean;
      last_write_time_utc: string;
      total_subkey_count: number | null;
      returned_subkey_count: number | null;
      subkeys_truncated: boolean;
      direct_subkeys: string[];
      total_value_count: number | null;
      returned_value_count: number | null;
      values_truncated: boolean;
      values: Array<{
        name: string;
        name_truncated: boolean;
        type_code: number | null;
        type_name: string;
        kind:
          | "string"
          | "multi_string"
          | "integer"
          | "boolean"
          | "binary"
          | "opaque";
        data: string | string[] | number | boolean | null;
        data_length: number | null;
        data_sha256: string;
        truncated: boolean;
      }>;
    }>;
    ioc_candidates: Array<{
      candidate_id: string;
      kind: "ipv4" | "domain" | "url" | "hash" | "email";
      value: string;
      key_path: string;
      value_name: string;
      multi_string_index: number | null;
      registry_string_derived: true;
      confirmed_fact: false;
    }>;
    coverage: Partial<
      Record<
        | "requested_key_count"
        | "found_key_count"
        | "key_limit"
        | "direct_subkey_limit_per_key"
        | "value_limit_per_key"
        | "total_value_limit"
        | "ioc_candidate_limit"
        | "source_evidence_verified_before"
        | "source_evidence_verified_after"
        | "tool_pack_verified_before"
        | "tool_pack_verified_after"
        | "helper_verified_before"
        | "helper_verified_after"
        | "request_verified_before"
        | "request_verified_after"
        | "transaction_logs_applied"
        | "base_hive_may_be_stale_or_inconsistent"
        | "network_used"
        | "raw_hive_returned",
        number | boolean | null
      >
    >;
    limitations: string[];
    gate_warnings: string[];
    captured_stdout_bytes: number | null;
    captured_stderr_bytes: number | null;
    peak_private_commit_bytes: number | null;
    partial_result_returned: false;
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    host_infection_confirmed: false;
    persistence_confirmed: false;
    incident_attribution: false;
    external_lookup_performed: false;
    network_used: false;
    transaction_logs_applied: false;
    raw_hive_not_returned: true;
    raw_binary_values_not_returned: true;
    host_path_not_returned: true;
    internal_hive_path_not_returned: true;
    missing_key_is_not_absence_proof: true;
    registry_observation_is_not_malware_verdict: true;
  };
  yara_x_result?: {
    schema_version: "traceusb.yara_x_console_result.v1";
    status: string;
    error_code: string;
    sample_evidence_id: string;
    ruleset_evidence_id: string;
    sample: {
      evidence_id: string;
      size: number;
      sha256: string;
    } | null;
    ruleset: {
      evidence_id: string;
      pack_size: number;
      pack_sha256: string;
      name: string;
      version: string;
      namespace: string;
      source: {
        kind?: string;
        uri?: string;
        revision?: string;
        provenance_status?: string;
      };
      license: {
        expression?: string;
        review_status?: string;
        sha256?: string;
        redistribution_in_traceusb: false;
      };
      compile_policy: {
        includes_allowed: false;
        external_variables_allowed: false;
        module_data_allowed: false;
        imported_modules: string[];
      };
      rule_file_count: number;
      total_rule_bytes: number;
      payload_files_manifest_sha256: string;
      operator_declaration_only: true;
      license_legality_not_verified: true;
    } | null;
    engine: {
      name?: string;
      version?: string;
      tag?: string;
      source_commit?: string;
      pack_manifest_sha256?: string;
      binary_authenticode_signed: false;
      public_binary_ready: false;
      transitive_dependency_license_review_complete: false;
      network_required: false;
    };
    matching_rule_count: number;
    matches: Array<{
      identifier: string;
      namespace: string;
      tags: string[];
      meta: Array<{
        key: string;
        value: string | number | boolean;
      }>;
      strings: Array<{
        identifier: string;
        offset: number;
        match_length: number;
        matched_bytes_returned: false;
      }>;
    }>;
    coverage: {
      sample_bytes?: number | null;
      sample_sha256?: string;
      ruleset_pack_sha256?: string;
      rule_source_file_count?: number | null;
      rule_source_total_bytes?: number | null;
      imported_modules?: string[];
      include_allowed?: boolean;
      external_variables_used?: boolean;
      module_data_used?: boolean;
      namespace?: string;
      max_matches_per_pattern?: number | null;
      matching_rule_limit?: number | null;
      string_occurrence_limit?: number | null;
      match_bytes_returned?: boolean;
      sample_scan_complete?: boolean;
      result_truncated?: boolean;
      captured_stdout_bytes?: number | null;
      captured_stderr_bytes?: number | null;
      peak_private_commit_bytes?: number | null;
    };
    limitations: string[];
    gate_warnings: string[];
    ruleset_pack_sha256: string;
    captured_stdout_bytes: number;
    captured_stderr_bytes: number;
    peak_private_commit_bytes: number;
    partial_results_discarded: boolean;
    partial_result_returned: false;
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    host_infection_confirmed: false;
    incident_attribution: false;
    sample_executed: false;
    network_used: false;
    external_lookup_performed: false;
    raw_sample_not_returned: true;
    raw_rules_not_returned: true;
    matched_bytes_not_returned: true;
    host_path_not_returned: true;
    rule_match_is_not_malware_verdict: true;
    no_match_is_not_safety_or_absence_proof: true;
    ruleset_provenance_is_operator_declaration: true;
    license_legality_not_verified: true;
  };
  safe_archive_inventory_result?: {
    schema_version: "traceusb.safe_archive_inventory_console_result.v2";
    status: string;
    error_code: string;
    evidence_id: string;
    archive: {
      format?: string;
      member_count?: number;
      file_count?: number;
      directory_count?: number;
      link_member_count?: number;
      encrypted_member_count?: number;
      nested_archive_candidate_count?: number;
      unsafe_path_member_count?: number;
      unsupported_compression_member_count?: number;
      prefix_bytes?: number;
      local_header_consistent_member_count?: number;
      local_header_inconsistent_member_count?: number;
      member_extent_overlap_count?: number;
      data_descriptor_member_count?: number;
      total_compressed_bytes?: number;
      total_uncompressed_bytes?: number;
      zip64?: boolean;
      unbounded_compression_ratio_observed?: boolean;
      max_compression_ratio?: number;
      collision_group_counts?: {
        exact_duplicate?: number;
        casefold?: number;
        unicode_nfc?: number;
      };
    };
    members: Array<{
      index: number;
      normalized_path: string;
      entry_kind: "file" | "directory" | "link";
      compressed_size: number;
      uncompressed_size: number;
      compression_ratio: number;
      compression_ratio_unbounded: boolean;
      compression_method: {
        code: number;
        name: string;
        supported_by_v1: boolean;
      };
      crc32: string;
      encrypted: boolean;
      nested_archive_candidate: boolean;
      path_issues: string[];
      exact_duplicate: boolean;
      casefold_collision: boolean;
      unicode_nfc_collision: boolean;
      local_header: {
        status: "consistent" | "inconsistent" | "";
        issues: string[];
        uses_data_descriptor: boolean;
      };
    }>;
    coverage: {
      central_directory_complete?: boolean;
      members_total?: number;
      members_returned?: number;
      members_truncated?: boolean;
      collision_groups_total?: number;
      collision_groups_returned?: number;
      collision_groups_truncated?: boolean;
      declared_expansion_threshold_exceeded?: boolean;
      local_headers_scanned?: number;
      local_headers_complete?: boolean;
      local_headers_consistent?: boolean;
      local_headers_validated?: boolean;
      local_header_name_bytes_read?: number;
      local_header_bytes_read?: number;
      local_extra_bytes_skipped?: number;
      local_header_read_limit_bytes?: number;
      member_content_read?: boolean;
      crc_verified?: boolean;
      nested_members_opened?: boolean;
    };
    extraction_policy: {
      blocked: boolean;
      reason_codes: string[];
      safe_to_extract_confirmed: false;
    };
    limitations: string[];
    advisory_only: true;
    confirmed_fact: false;
    malware_confirmed: false;
    incident_attribution: false;
    member_content_read: false;
    members_extracted: false;
  };
}

export interface AgentTurnArtifact extends AgentArtifactRef {
  abs_path: string;
}

export type AgentFailureGuidanceCategory =
  | "runtime_setup"
  | "runtime_listener"
  | "runtime_persistence"
  | "runtime_background"
  | "runtime_turn_control"
  | "runtime_transport"
  | "runtime_protocol"
  | "runtime_process"
  | "unknown_runtime_failure"
  | string;

export type AgentFailureGuidancePhase =
  | "component_resolve"
  | "gateway_listener_start"
  | "mcp_listener_start"
  | "config_materialization"
  | "process_initialize"
  | "task_registration"
  | "background_task"
  | "thread_start"
  | "turn_start"
  | "turn_control"
  | "event_stream"
  | "gateway_listener"
  | "mcp_listener"
  | "durable_store"
  | "process"
  | "unknown"
  | string;

export type AgentFailureGuidanceNextAction =
  | "review_unknown_outcome"
  | "review_runtime_status"
  | "start_new_turn_after_review"
  | string;

export interface AgentFailureGuidance {
  schema_version: "traceusb.agent_run_failure_guidance.v1" | string;
  code: string;
  category: AgentFailureGuidanceCategory;
  phase: AgentFailureGuidancePhase;
  diagnostic_reason?: string;
  durable_tool_call_count: number;
  completed_tool_call_count: number;
  outcome_unknown_tool_call_count: number;
  failed_tool_call_count: number;
  operator_next_action: AgentFailureGuidanceNextAction;
  automatic_retry: false;
  advisory: true;
  confirmed_fact: false;
  raw_error_detail_exposed: false;
  raw_error_detail_included: false;
}

export interface AgentChatResponse {
  schema_version: string;
  case_id: string;
  turn_id: string;
  user_message: string;
  assistant_message: string;
  plan: AgentPlanStep[];
  tool_calls: AgentToolCall[];
  evidence_refs: string[];
  artifact_refs: AgentArtifactRef[];
  audit_refs: string[];
  blockers: AgentBlocker[];
  next_suggestions: string[];
  advisory: boolean;
  confirmed_fact: boolean;
  side_effects: Record<string, boolean>;
  turn_artifact?: AgentTurnArtifact;
  runtime_context?: AgentRuntimeContext;
  terminal_artifact?: AgentTurnArtifact;
  truncated_counts?: Record<string, number>;
  failure_guidance?: AgentFailureGuidance;
}

export interface AgentRuntimeContext {
  run_id: string;
  thread_id: string;
  turn_id: string;
  status: string;
  conversation_context?: {
    schema_version: "traceusb.runtime_conversation_context.v1";
    count: number;
    turn_ids: string[];
    sha256: string;
  };
  turn_materials?: {
    schema_version: "traceusb.runtime_turn_materials.v1";
    count: number;
    refs: AgentTurnMaterialRef[];
    sha256: string;
    advisory: true;
    confirmed_fact: false;
  };
}

export interface AgentRunAccepted {
  schema_version: "traceusb.agent_run.v1";
  case_id: string;
  run_id: string;
  status: string;
  terminal: false;
  poll_url: string;
  retry_after_ms: number;
}

export interface AgentRunCancellation {
  schema_version: "traceusb.runtime_cancellation.v1" | string;
  phase:
    | "requested"
    | "cancelling"
    | "cancelled"
    | "interrupted"
    | "completed_race"
    | "unavailable"
    | string;
  source: "operator" | string;
  request_audit_id: string;
  disposition_audit_id?: string;
  audit_refs?: string[];
  active_side_effecting_child: boolean;
  retry_allowed: false;
  automatic_replay: false;
  confirmed_fact: false;
  audit_mirror_status?: string;
  decision_committed?: boolean;
  retry_requires_exact_payload?: boolean;
  callback_error?: string;
}

export interface AgentRunStatus {
  schema_version: "traceusb.agent_run.v1";
  case_id: string;
  run_id: string;
  status: string;
  terminal: boolean;
  runtime_context: AgentRuntimeContext;
  retry_after_ms?: number;
  result?: AgentChatResponse;
  result_status?: "available" | "outcome_unknown" | "invalid" | string;
  failure_guidance?: AgentFailureGuidance;
  cancellation?: AgentRunCancellation;
}

export interface AgentRunCancelResponse {
  schema_version: "traceusb.agent_run_cancel.v1" | string;
  case_id: string;
  run_id: string;
  status: string;
  terminal: boolean;
  poll_url?: string;
  retry_after_ms?: number;
  cancellation: AgentRunCancellation;
}

export interface AgentRunHistoryItem extends AgentRunStatus {
  created_at: string;
  updated_at: string;
  finished_at?: string | null;
  result_status: "available" | "not_terminal" | "outcome_unknown" | "invalid";
}

export interface AgentRunHistoryResponse {
  schema_version: "traceusb.agent_run_history.v1";
  case_id: string;
  limit: number;
  total: number;
  returned: number;
  truncated: boolean;
  history_integrity_status: "pass" | "degraded";
  invalid_count: number;
  invalid_run_ids: string[];
  runs: AgentRunHistoryItem[];
}

export interface WindowsQuickTriageRequest {
  case_id: string;
  run_id?: string;
  target_host?: string;
}

export interface WindowsQuickTriageStep {
  step_index: number;
  step_name: string;
  command_id: string;
  shell_type: ShellType | string;
  command_text: string;
  requires_admin: boolean;
  status: "completed" | "failed" | "timeout" | string;
  exit_code?: number | null;
  evidence_id?: string;
  stdout_rel_path?: string;
  stderr_rel_path?: string;
  evidence_rel_path?: string;
  output_sha256?: string;
  error?: string;
}

export interface WindowsQuickTriageResponse {
  run_id: string;
  case_id: string;
  target_host: string;
  status: "completed" | "partial" | string;
  started_at: string;
  finished_at: string;
  commands: WindowsQuickTriageStep[];
  steps: WindowsQuickTriageStep[];
  manifest_evidence_id: string;
  manifest_abs_path: string;
  manifest_rel_path: string;
  manifest_sha256: string;
  evidence_ids: string[];
  summary: string;
  progress_note: string;
  completed_task_ids: string[];
}

export interface ProgressNoteResponse {
  markdown: string;
}

export interface AiRecommendationsRequest {
  case_id: string;
  focus?: string;
  use_evidence_pack?: boolean;
  evidence_pack_query?: string;
}

export interface AiRecommendationsResponse {
  case_id: string;
  status: string;
  focus: string;
  confirmed_facts: string[];
  high_confidence_judgments: string[];
  hypotheses: string[];
  missing_info: string[];
  recommended_tasks: string[];
  recommended_commands: string[];
  evidence_refs: string[];
  warnings: string[];
  json_abs_path: string;
  json_rel_path: string;
  markdown_abs_path: string;
  markdown_rel_path: string;
  evidence_pack?: EvidencePackResponse;
}

export interface ImportSourceTypesResponse {
  source_types: string[];
}

export type MappingSourceType = "firewall_log" | "router_nat" | "dhcp_inventory";
export type MappingTransformType = "regex_extract" | "split_part" | "merge" | "value_map";

export interface MappingTransformConfig {
  type: MappingTransformType;
  source_column?: string;
  source_columns?: string[];
  pattern?: string;
  group?: number;
  separator?: string;
  index?: number;
  mapping?: Record<string, string>;
  default?: string;
}

export interface MappingTransformPreviewItem {
  line_number: number;
  canonical_field: string;
  transform_type: MappingTransformType | string;
  input: Record<string, string>;
  output: string;
}

export interface MappingTransformWarning extends MappingTransformPreviewItem {
  message: string;
}

export interface MappingSourceSchema {
  source_type: MappingSourceType;
  required_for_import: string[];
  consumed_by_nat_trace: string[];
  optional: string[];
  normalized_csv_fields: string[];
}

export interface MappingSchemaResponse {
  canonical_schema_version: string;
  source_types: Record<MappingSourceType, MappingSourceSchema>;
}

export interface MappingRequest {
  evidence_id: string;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  transforms: Record<string, MappingTransformConfig>;
  time_format?: string;
  preview_limit: number;
}

export interface MappingTimeParseWarning {
  line_number?: number;
  value?: string;
  time_format?: string;
  error?: string;
  [key: string]: unknown;
}

export interface MappingPreviewResponse {
  case_id: string;
  source_evidence_id: string;
  target_source_type: MappingSourceType;
  preview_rows: Record<string, unknown>[];
  missing_required_fields: string[];
  unknown_canonical_fields: string[];
  missing_source_columns: string[];
  unmapped_source_columns: string[];
  time_parse_warnings: MappingTimeParseWarning[];
  transform_preview: MappingTransformPreviewItem[];
  transform_warnings: MappingTransformWarning[];
  transforms: Record<string, MappingTransformConfig>;
  row_count_total: number;
  row_count_previewed: number;
  source_sha256?: string;
}

export interface MappingApplyResponse extends MappingPreviewResponse {
  profile_id: string;
  normalized_abs_path: string;
  normalized_rel_path: string;
  normalized_sha256: string;
  profile_abs_path: string;
  profile_rel_path: string;
  profile_sha256: string;
  row_count: number;
  lineage: {
    kind: string;
    source_evidence_id: string;
  };
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface MappingTemplateRequest {
  name: string;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  transforms: Record<string, MappingTransformConfig>;
  time_format?: string;
}

export interface MappingTemplateRecord extends MappingTemplateRequest {
  case_id: string;
  template_id: string;
  canonical_schema_version: string;
  created_at: string;
  template_abs_path: string;
  template_rel_path: string;
  template_sha256: string;
  audit?: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface MappingTemplateListResponse {
  case_id: string;
  templates: MappingTemplateRecord[];
  warnings: Array<Record<string, unknown>>;
}

export interface BuiltinMappingTemplateRecord {
  template_id: string;
  name: string;
  description: string;
  source: "builtin";
  kind: "builtin_generic";
  verified_vendor: false;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string | null;
  canonical_schema_version: string;
  sample_basis: string;
  warnings: string[];
}

export interface BuiltinMappingTemplateListResponse {
  canonical_schema_version: string;
  templates: BuiltinMappingTemplateRecord[];
  warnings: Array<Record<string, unknown>>;
}

export interface MappingSuggestRequest {
  evidence_id: string;
  preview_limit?: number;
}

export interface MappingFieldSuggestion {
  canonical_field: string;
  source_column: string;
  confidence: string;
  matched_by: string;
  rationale: string;
}

export interface MappingSourceTypeCandidate {
  target_source_type: MappingSourceType;
  confidence: string;
  matched_required_count: number;
  required_count: number;
  matched_optional_count: number;
  score: number;
  missing_required_fields: string[];
}

export interface MappingSuggestResponse {
  case_id: string;
  source_evidence_id: string;
  source_sha256: string;
  detected_format: string;
  canonical_schema_version: string;
  suggested_target_source_type: MappingSourceType | null;
  suggested_confidence: string;
  source_headers: string[];
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string | null;
  field_suggestions: MappingFieldSuggestion[];
  candidate_source_types: MappingSourceTypeCandidate[];
  unmatched_source_columns: string[];
  warnings: string[];
  side_effects: {
    writes_case_db: boolean;
    writes_files: boolean;
    writes_audit: boolean;
    calls_llm: boolean;
  };
}

export interface ImportEvidenceRequest {
  case_id: string;
  source_path: string;
  source_type: string;
}

export interface UploadEvidenceRequest {
  case_id: string;
  source_type: string;
  file: File;
}

export interface UploadBundleRequest {
  case_id: string;
  source_type: string;
  file: File;
}

export interface PasteEvidenceRequest {
  case_id: string;
  text: string;
  source_type: string;
  filename?: string;
}

export interface ImportedEvidenceResponse {
  evidence_id: string;
  case_id: string;
  source_type: string;
  original_filename: string;
  source_abs_path: string;
  source_rel_path?: string | null;
  stored_abs_path: string;
  stored_rel_path: string;
  sha256: string;
  size: number;
  imported_at: string;
  parser_status: string;
  detected_format: string;
  ioc_summary: Record<string, string[]>;
  raw_preview: Record<string, unknown>;
  warnings: string[];
}

export interface BundleSkippedEntry {
  zip_entry: string;
  reason: string;
  detail?: string;
}

export interface BundleImportedEntry {
  zip_entry: string;
  extracted_abs_path: string;
  extracted_rel_path: string;
  evidence_id: string;
  source_type: string;
  stored_abs_path: string;
  stored_rel_path: string;
  sha256: string;
  detected_format: string;
  ioc_summary: Record<string, string[]>;
  warnings: string[];
}

export interface BundleImportResponse {
  case_id: string;
  bundle_id: string;
  status: string;
  source_type: string;
  original_filename: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  zip_size: number;
  manifest_abs_path: string;
  manifest_rel_path: string;
  manifest_sha256: string;
  imported: BundleImportedEntry[];
  skipped: BundleSkippedEntry[];
  warnings: string[];
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface PromoteIocRequest {
  case_id: string;
  evidence_id: string;
  ioc_type: string;
  value: string;
}

export interface PromoteIocResponse {
  node: LoadedScenarioGraphNode;
}

export interface ScenarioSummary {
  id: string;
  path: string;
  file_count: number;
  description: string;
}

export interface ScenarioListResponse {
  scenarios: ScenarioSummary[];
}

export interface ScenarioFileEntry {
  name: string;
  rel_path: string;
  size: number;
  sha256: string;
}

export interface ScenarioGoldenAnalysisSummary {
  expected_finding_types?: string[];
  expected_hypothesis_types?: string[];
  expected_timeline_source_type?: string;
}

export interface ScenarioGoldenSummary {
  scenario_id?: string;
  expected_result?: string;
  nat_preview_expected_match_count?: number;
  nat_preview_required_blockers?: string[];
  nat_commit_expected_committed?: boolean;
  nat_commit_expected_blocker_committed?: boolean;
  required_task_status?: string;
  negative_assertions?: Record<string, unknown>;
  web_log_analysis?: ScenarioGoldenAnalysisSummary;
  linux_triage_analysis?: ScenarioGoldenAnalysisSummary;
}

export interface ScenarioSideEffects {
  writes_case_db?: boolean;
  writes_files?: boolean;
  writes_audit?: boolean;
  calls_llm: boolean;
  executes_commands: boolean;
  writes_verification_case?: boolean;
  writes_active_case?: boolean;
}

export interface ScenarioDetailResponse {
  id: string;
  path: string;
  file_count: number;
  description: string;
  has_topology: boolean;
  has_golden_assertions: boolean;
  topology_rel_path: string;
  golden_rel_path: string;
  files: ScenarioFileEntry[];
  golden_summary: ScenarioGoldenSummary;
  warnings: string[];
  side_effects: ScenarioSideEffects;
}

export interface ScenarioVerifyRequest {
  case_id?: string;
  keep_case?: boolean;
}

export interface ScenarioVerifyAssertion {
  name: string;
  passed: boolean;
  expected: unknown;
  actual: unknown;
}

export interface ScenarioVerifyResponse {
  scenario_id: string;
  case_id: string;
  status: string;
  cleanup_completed: boolean;
  verification_case_retained: boolean;
  loaded_evidence_count: number;
  evidence_source_type_count: number;
  required_source_types_present?: boolean;
  nat_preview_match_count: number;
  nat_preview_blockers: string[];
  nat_ambiguity_blocker?: boolean;
  nat_commit_committed: boolean;
  nat_commit_blocker_committed: boolean;
  required_task_status_present: boolean;
  no_confirmed_downstream_host_edge: boolean;
  web_analysis_status?: string;
  web_hypothesis_not_confirmed?: boolean;
  linux_analysis_status?: string;
  linux_hypothesis_not_confirmed?: boolean;
  web_event_in_timeline?: boolean;
  linux_event_in_timeline?: boolean;
  no_confirmed_compromise?: boolean;
  assertions: ScenarioVerifyAssertion[];
  audit_id?: string | null;
  evidence_lines: string[];
  side_effects: ScenarioSideEffects;
}

export interface LoadScenarioRequest {
  case_id?: string;
  case_name?: string;
  customer_name?: string;
}

export interface LoadedScenarioCase {
  case_id: string;
  name: string;
  customer_name: string;
  case_dir_abs: string;
  case_dir_rel: string;
}

export interface LoadedScenarioSummary {
  foreign_ioc: string;
  public_egress_ip: string;
  router_interface: string;
  downstream_host_ip: string;
  hostname: string;
  suspicious_process: string;
}

export interface LoadedScenarioEvidence {
  evidence_id: string;
  case_id: string;
  source_type: string;
  original_filename: string;
  stored_abs_path: string;
  stored_rel_path: string;
  sha256: string;
  size: number;
}

export interface LoadedScenarioTask {
  task_id: string;
  title: string;
  status: string;
  priority: number;
  blocker_reason: string;
  related_evidence_id: string | null;
  source?: string;
  source_ref?: string;
}

export interface CreateTaskRequest {
  title: string;
  status?: string;
  priority?: number;
  blocker_reason?: string;
  related_evidence_id?: string | null;
  source?: string;
  source_ref?: string;
}

export interface TaskMutationResponse {
  task: LoadedScenarioTask;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
  from_status?: string;
  to_status?: string;
  allowed_next_status?: string[];
}

export interface TransitionTaskRequest {
  to_status: string;
  blocker_reason?: string;
  note?: string;
  new_evidence_id?: string | null;
}

export interface UpdateTaskMetadataRequest {
  title?: string;
  priority?: number;
  blocker_reason?: string;
  related_evidence_id?: string | null;
  source_ref?: string;
}

export interface SaveProgressNoteArtifactResponse {
  case_id: string;
  markdown: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export type ReportVariant = "full" | "brief";

export interface FinalReportArtifactMeta {
  schema_version: string;
  report_id: string;
  variant: ReportVariant | string;
  side_effects: Record<string, boolean>;
}

export interface SaveFinalReportDraftResponse extends FinalReportArtifactMeta {
  case_id: string;
  markdown: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export type FinalReportDeliveryStatus =
  | "verified"
  | "stale"
  | "conflict"
  | "legacy_unverifiable"
  | string;

export interface FinalReportDeliveryAuthority {
  available: boolean;
  schema_version: string;
  digest_sha256: string;
  verified_claim_count: number;
  evidence_ref_count: number;
}

export interface FinalReportDeliveryArtifact {
  report_id: string;
  format: "markdown" | "docx" | "pdf" | string;
  variant: ReportVariant | string;
  rel_path: string;
  sha256: string;
  size: number;
  audit_id: string;
  created_at: string;
  status: FinalReportDeliveryStatus;
  reason_codes: string[];
  can_download: boolean;
  authority: FinalReportDeliveryAuthority;
}

export interface FinalReportDeliveryResponse {
  schema_version: "traceusb.final_report_delivery.v1" | string;
  case_id: string;
  status: FinalReportDeliveryStatus;
  current_claim_authority: FinalReportDeliveryAuthority;
  artifacts: FinalReportDeliveryArtifact[];
  summary: {
    artifact_count: number;
    verified_count: number;
    stale_count: number;
    conflict_count: number;
    legacy_unverifiable_count: number;
    history_truncated: boolean;
  };
  side_effects: Record<string, boolean>;
}

export interface CustomerRequestPackItem {
  item_id: string;
  category: string;
  priority: number;
  question: string;
  why_needed: string;
  source_type: string;
  source_ref: string;
  task_id: string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface CustomerRequestPackResponse {
  case_id: string;
  markdown: string;
  pack: {
    schema_version: string;
    case_id: string;
    generated_at: string;
    summary_counts: CaseStatusCounts;
    items: CustomerRequestPackItem[];
    operator_note: string;
    side_effects: Record<string, boolean>;
    warnings: string[];
  };
  md_abs_path: string;
  md_rel_path: string;
  md_sha256: string;
  json_abs_path: string;
  json_rel_path: string;
  json_sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface BlockerRecoveryLinkRequest {
  evidence_id: string;
  task_id: string;
  request_pack_rel_path?: string;
  request_item_id?: string;
  request_item_source_ref?: string;
  operator_note?: string;
}

export interface BlockerRecoveryResumeHint {
  can_resume: boolean;
  reason: string;
  transition_endpoint: string;
  recommended_payload: {
    to_status?: string;
    new_evidence_id?: string;
    note?: string;
  };
}

export interface BlockerRecoveryLinkResponse {
  case_id: string;
  link: {
    schema_version: string;
    link_id: string;
    case_id: string;
    created_at: string;
    reply_evidence: {
      evidence_id: string;
      source_type: string;
      stored_rel_path: string;
      sha256: string;
    };
    target: {
      task_id: string;
      task_status: string;
      blocker_reason: string;
      request_pack_rel_path: string;
      request_item_id: string;
      request_item_source_ref: string;
      request_item_category: string;
    };
    resume_hint: BlockerRecoveryResumeHint;
    operator_note: string;
    advisory: boolean;
    confirmed_fact: boolean;
    side_effects: {
      writes_files: boolean;
      writes_audit: boolean;
      writes_task: boolean;
      writes_graph: boolean;
      writes_evidence_record: boolean;
      writes_command: boolean;
      creates_confirmed_fact: boolean;
      calls_llm: boolean;
      executes_commands: boolean;
      auto_resumes_task: boolean;
    };
    warnings: string[];
  };
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface WebLogAnalysisRequest {
  commit: boolean;
  assume_year?: number;
}

export interface WebLogAnalysisEvent {
  event_uid: string;
  event_time: string;
  source_ip: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_line: string;
  method?: string;
  uri?: string;
  status?: number;
  bytes_sent?: number | null;
  user_agent?: string;
  username?: string;
  result?: string;
  service?: string;
  hostname?: string;
}

export interface WebLogAnalysisFinding {
  finding_id: string;
  kind: string;
  title: string;
  severity: string;
  source_ip: string;
  event_uids: string[];
  evidence_ids: string[];
  reason: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface WebLogAnalysisCorrelation {
  correlation_id: string;
  hypothesis_type: string;
  title: string;
  severity: string;
  source_ip: string;
  finding_ids: string[];
  event_uids: string[];
  evidence_ids: string[];
  reason: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface WebLogAnalysisResponse {
  schema_version: string;
  case_id: string;
  commit: boolean;
  generated_at: string;
  summary: {
    input_evidence_count: number;
    web_event_count: number;
    auth_event_count: number;
    finding_count: number;
    correlation_count: number;
    skipped_count: number;
  };
  web_events: WebLogAnalysisEvent[];
  auth_events: WebLogAnalysisEvent[];
  findings: WebLogAnalysisFinding[];
  correlations: WebLogAnalysisCorrelation[];
  blockers: string[];
  hypotheses: WebLogAnalysisCorrelation[];
  artifact: {
    abs_path: string;
    rel_path: string;
    sha256: string;
  } | null;
  audit: {
    action_type: string;
    audit_id?: string | null;
  } | null;
  side_effects: Record<string, boolean>;
  warnings: string[];
}

export interface LinuxTriageAnalysisRequest {
  commit: boolean;
  assume_year?: number;
}

export interface LinuxTriageProcess {
  event_uid: string;
  source_type: string;
  user: string;
  pid: number;
  command: string;
  process_path: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_line: string;
}

export interface LinuxTriageNetworkConnection {
  event_uid: string;
  source_type: string;
  protocol: string;
  state: string;
  local_address: string;
  local_ip: string;
  local_port?: number | null;
  remote_address: string;
  remote_ip: string;
  remote_port?: number | null;
  process: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_line: string;
}

export interface LinuxTriageCronEntry {
  event_uid: string;
  source_type: string;
  schedule: string;
  command: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_line: string;
}

export interface LinuxTriageSystemdUnit {
  event_uid: string;
  source_type: string;
  unit_name: string;
  enabled: boolean;
  exec_start: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_lines: string[];
}

export interface LinuxTriageAuthEvent {
  event_uid: string;
  source_type: string;
  event_time: string;
  source_ip: string;
  username: string;
  result: string;
  service: string;
  hostname: string;
  evidence_id: string;
  line_number: number;
  severity: string;
  raw_line: string;
}

export interface LinuxTriageFinding {
  finding_id: string;
  kind: string;
  title: string;
  severity: string;
  event_uids: string[];
  evidence_ids: string[];
  reason: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface LinuxTriageHypothesis {
  hypothesis_id: string;
  hypothesis_type: string;
  title: string;
  severity: string;
  finding_id: string;
  event_uids: string[];
  evidence_ids: string[];
  reason: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface LinuxTriageAnalysisResponse {
  schema_version: string;
  case_id: string;
  commit: boolean;
  generated_at: string;
  summary: {
    input_evidence_count: number;
    process_count: number;
    network_connection_count: number;
    cron_entry_count: number;
    systemd_unit_count: number;
    auth_event_count: number;
    finding_count: number;
    hypothesis_count: number;
    skipped_count: number;
  };
  processes: LinuxTriageProcess[];
  network_connections: LinuxTriageNetworkConnection[];
  cron_entries: LinuxTriageCronEntry[];
  systemd_units: LinuxTriageSystemdUnit[];
  auth_events: LinuxTriageAuthEvent[];
  findings: LinuxTriageFinding[];
  hypotheses: LinuxTriageHypothesis[];
  blockers: string[];
  artifact: {
    abs_path: string;
    rel_path: string;
    sha256: string;
  } | null;
  audit: {
    action_type: string;
    audit_id?: string | null;
  } | null;
  side_effects: Record<string, boolean>;
  warnings: string[];
}

export interface SaveFinalReportDocxResponse extends FinalReportArtifactMeta {
  case_id: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  size: number;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface SaveFinalReportPdfResponse extends FinalReportArtifactMeta {
  case_id: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  size: number;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface SaveAuditLogExportResponse {
  case_id: string;
  count: number;
  json_abs_path: string;
  json_rel_path: string;
  json_sha256: string;
  md_abs_path: string;
  md_rel_path: string;
  md_sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface CaseEvidenceBundleItem {
  item_id: string;
  category: string;
  label: string;
  source_rel_path: string;
  source_abs_path: string;
  bundle_rel_path: string;
  size: number;
  sha256: string;
  inclusion: "copied" | "manifest_only" | string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
  source_type?: string;
  original_filename?: string;
}

export interface CaseEvidenceBundleResponse {
  schema_version: string;
  case_id: string;
  bundle_id: string;
  created_at: string;
  bundle_dir_abs_path: string;
  bundle_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_abs_path: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  included_file_count: number;
  manifest_only_count: number;
  items: CaseEvidenceBundleItem[];
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface CaseEvidenceBundleListItem {
  bundle_id: string;
  created_at: string;
  status:
    | "ready"
    | "incomplete"
    | "invalid_manifest"
    | "unverified_audit"
    | "integrity_metadata_mismatch"
    | "invalid_path"
    | string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_rel_path: string;
  zip_sha256: string;
  included_file_count: number;
  manifest_only_count: number;
  audit_id: string;
  download_verifies_sha256: boolean;
  warnings: string[];
}

export interface CaseEvidenceBundleListResponse {
  schema_version: string;
  case_id: string;
  bundle_root_rel_path: string;
  total_count: number;
  returned_count: number;
  skipped_entry_count: number;
  truncated: boolean;
  bundles: CaseEvidenceBundleListItem[];
  side_effects: Record<string, boolean>;
}

export type CaseEvidenceBundleDownloadArtifact =
  | "manifest_json"
  | "manifest_md"
  | "zip";

export interface CaseArchiveExportResponse {
  schema_version: string;
  case_id: string;
  archive_id: string;
  created_at?: string;
  archive_dir_abs_path: string;
  archive_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_abs_path: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  file_count: number;
  total_bytes: number;
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface CaseArchiveRestoreResponse {
  schema_version: string;
  case_id: string;
  archive_id: string;
  restored_case_dir_abs: string;
  restored_case_dir_rel: string;
  archive_sha256: string;
  verified_file_count: number;
  path_rewrite_counts: {
    cases: number;
    evidence: number;
    commands: number;
  };
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface CaseArchiveListItem {
  archive_id: string;
  created_at: string;
  status: "ready" | "incomplete" | "invalid_manifest" | string;
  archive_dir_abs_path: string;
  archive_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_abs_path: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  file_count: number;
  total_bytes: number;
  warnings: string[];
}

export interface CaseArchiveListResponse {
  schema_version: string;
  case_id: string;
  archive_root_abs_path: string;
  archive_root_rel_path: string;
  archives: CaseArchiveListItem[];
  side_effects: Record<string, boolean>;
}

export type CaseArchiveDownloadArtifact = "manifest_json" | "manifest_md" | "zip";

export interface InvestigationHandoffArchiveSummary {
  archive_id: string;
  schema_version: string;
  zip_sha256: string;
  file_count: number;
  total_bytes: number;
}

export interface InvestigationHandoffExportResponse {
  schema_version: "traceusb.investigation_handoff.v1" | string;
  case_id: string;
  handoff_id: string;
  created_at: string;
  handoff_dir_abs_path: string;
  handoff_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  snapshot_json_abs_path: string;
  snapshot_json_rel_path: string;
  snapshot_json_sha256: string;
  readme_zh_abs_path: string;
  readme_zh_rel_path: string;
  readme_zh_sha256: string;
  readme_en_abs_path: string;
  readme_en_rel_path: string;
  readme_en_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  zip_size: number;
  component_count: number;
  case_archive: InvestigationHandoffArchiveSummary;
  open_snapshot_summary: Record<string, number>;
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface InvestigationHandoffListItem {
  handoff_id: string;
  case_id: string;
  created_at: string | null;
  status:
    | "ready"
    | "incomplete"
    | "invalid_manifest"
    | "unverified_audit"
    | "integrity_metadata_mismatch"
    | "invalid_path"
    | string;
  warnings: string[];
  handoff_dir_rel_path: string;
  manifest_json_rel_path: string;
  snapshot_json_rel_path: string;
  readme_zh_rel_path: string;
  readme_en_rel_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  zip_size: number;
  case_archive_id: string;
  case_archive_file_count: number;
  case_archive_total_bytes: number;
  open_snapshot_summary: Record<string, number>;
  integrity_verification: "deferred_until_download" | string;
  continuation_readiness?: {
    schema_version: "traceusb.investigation_handoff.readiness.v1" | string;
    status: "ready" | "review_required" | "unavailable" | string;
    reason_codes: string[];
    claim_refs: string[];
    evidence_refs: string[];
    task_refs: string[];
    audit_refs: string[];
    next_actions: string[];
    advisory: boolean;
    confirmed_fact: boolean;
  };
  audit: {
    action_type?: string;
    audit_id?: string | null;
  } | null;
}

export interface InvestigationHandoffListResponse {
  schema_version: "traceusb.investigation_handoff.list.v2" | string;
  case_id: string;
  handoff_root_abs_path: string;
  handoff_root_rel_path: string;
  limit: number;
  total: number;
  returned: number;
  truncated: boolean;
  skipped_entry_count: number;
  handoffs: InvestigationHandoffListItem[];
  side_effects: Record<string, boolean>;
}

export interface InvestigationHandoffRestoreResponse {
  schema_version: "traceusb.investigation_handoff.restore.v1" | string;
  case_id: string;
  handoff_id: string;
  handoff_zip_sha256: string;
  restored_case_dir_abs: string;
  restored_case_dir_rel: string;
  verified_file_count: number;
  path_rewrite_counts: {
    cases: number;
    evidence: number;
    commands: number;
  };
  case_archive_restore_audit: {
    action_type: string;
    audit_id?: string | null;
  };
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
  warnings: string[];
  side_effects: Record<string, boolean>;
}

export type InvestigationHandoffDownloadArtifact =
  | "manifest_json"
  | "snapshot_json"
  | "readme_zh"
  | "readme_en"
  | "zip";

export interface InvestigationReviewSummary {
  trace_path_count: number;
  timeline_highlight_count: number;
  total_timeline_event_count: number;
  confirmed_fact_count: number;
  hypothesis_count: number;
  blocker_count: number;
  artifact_ref_count: number;
  evidence_ref_count: number;
}

export interface InvestigationReviewItem {
  fact_id?: string;
  hypothesis_id?: string;
  trace_id?: string;
  kind?: string;
  title?: string;
  source_ref?: string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
  [key: string]: unknown;
}

export interface InvestigationReviewResponse {
  schema_version: "traceusb.investigation_review.v1" | string;
  case_id: string;
  review_id: string;
  generated_at: string;
  review: {
    schema_version: "traceusb.investigation_review.v1" | string;
    case_id: string;
    review_id: string;
    generated_at: string;
    summary: InvestigationReviewSummary;
    trace_paths: InvestigationReviewItem[];
    timeline_highlights: InvestigationReviewItem[];
    confirmed_facts: InvestigationReviewItem[];
    hypotheses: InvestigationReviewItem[];
    blockers: unknown[];
    artifact_refs: InvestigationReviewItem[];
    evidence_refs: InvestigationReviewItem[];
    boundary: Record<string, boolean>;
    side_effects: Record<string, boolean>;
    warnings: string[];
    [key: string]: unknown;
  };
  json_abs_path: string;
  json_rel_path: string;
  json_sha256: string;
  md_abs_path: string;
  md_rel_path: string;
  md_sha256: string;
  summary: InvestigationReviewSummary;
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface InvestigationReviewConsumerSummary {
  trace_path_count: number;
  timeline_highlight_count: number;
  total_timeline_event_count: number;
  confirmed_fact_count: number;
  finding_count: number;
  hypothesis_count: number;
  blocker_count: number;
  artifact_ref_count: number;
  evidence_ref_count: number;
}

export interface InvestigationReviewConsumerArtifactRef {
  category: string;
  rel_path: string;
  size: number;
  sha256: string;
  evidence_ids: string[];
  advisory: true;
  confirmed_fact: false;
}

export interface InvestigationReviewConsumerClaimAuthority {
  schema_version: string;
  source: "verified_claim_projection" | string;
  verified_claim_ids: string[];
  verified_claim_count: number;
  evidence_ids: string[];
  source_tool_call_ids: string[];
  claim_audit_ids: string[];
}

export interface InvestigationReviewConsumerResponse {
  schema_version: "traceusb.investigation_review_consumer.v1" | string;
  review_schema_version: "traceusb.investigation_review.v1" | string;
  case_id: string;
  review_id: string;
  summary: InvestigationReviewConsumerSummary;
  artifact_refs: InvestigationReviewConsumerArtifactRef[];
  claim_authority: InvestigationReviewConsumerClaimAuthority;
  advisory: true;
  confirmed_fact: false;
  side_effects: {
    writes_files: false;
    writes_audit: false;
    writes_case_db: false;
    calls_llm: false;
    executes_commands: false;
  };
}

export interface LoadedScenarioGraphNode {
  node_id: string;
  node_type: string;
  label: string;
  status: string;
  properties: {
    evidence_ids?: string[];
    [key: string]: unknown;
  };
}

export interface LoadedScenarioGraphEdge {
  edge_id: string;
  source_node_id: string;
  target_node_id: string;
  edge_type: string;
  evidence_id: string;
}

export interface LoadedScenarioGraph {
  nodes: LoadedScenarioGraphNode[];
  edges: LoadedScenarioGraphEdge[];
}

export interface LoadedScenario {
  scenario_id: string;
  case: LoadedScenarioCase;
  summary: LoadedScenarioSummary;
  evidence: LoadedScenarioEvidence[];
  tasks: LoadedScenarioTask[];
  graph: LoadedScenarioGraph;
  progress_note: string;
}

export interface CaseListResponse {
  cases: LoadedScenarioCase[];
}

export interface CaseEvidenceResponse {
  evidence: LoadedScenarioEvidence[];
}

export interface CaseTasksResponse {
  tasks: LoadedScenarioTask[];
}

export interface CaseCommandsResponse {
  commands: CommandResult[];
}

export interface CaseAuditEvent {
  audit_id: string;
  case_id?: string | null;
  action_type: string;
  target: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface CaseAuditResponse {
  audit_events: CaseAuditEvent[];
}

export interface CaseStatusCounts {
  evidence: number;
  tasks: number;
  commands: number;
  ioc: number;
  graph_nodes: number;
  graph_edges: number;
  blockers: number;
  audit_events: number;
}

export interface CaseStatusBlocker {
  type: string;
  severity: string;
  task_id: string;
  title: string;
  message: string;
  evidence_ids: string[];
}

export interface CaseTaskGroup {
  status: string;
  label: string;
  count: number;
  tasks: LoadedScenarioTask[];
}

export interface CaseStatusResponse {
  case: LoadedScenarioCase & {
    status: string;
    created_at: string;
    updated_at: string;
  };
  summary_counts: CaseStatusCounts;
  task_groups: CaseTaskGroup[];
  top_recommended_tasks: LoadedScenarioTask[];
  blockers: CaseStatusBlocker[];
  recent_evidence: LoadedScenarioEvidence[];
  recent_commands: CommandResult[];
  recent_audits: CaseAuditEvent[];
  progress_note_markdown: string;
}

export interface CaseTimelineEvent {
  ts: string | null;
  kind: "evidence" | "command" | "audit" | string;
  ref_id: string;
  title: string;
  summary: string;
  evidence_ids: string[];
  source_type: string;
  audit_action: string;
  command_id: string;
  task_id: string;
  rel_path: string;
  abs_path: string;
  severity: string;
  sort_index: number;
}

export interface CaseTimelineResponse {
  case_id: string;
  events: CaseTimelineEvent[];
  source_types: string[];
  total_events: number;
}

export interface InvestigationState {
  current_phase: string;
  has_blockers: boolean;
  has_recent_ai_context: boolean;
  has_progress_note: boolean;
}

export interface RecentAiContextSummary {
  context_id: string;
  objective: string;
  status: LoopStatus | string;
  step_count: number;
  evidence_ids: string[];
  rel_path: string;
  abs_path: string;
  sha256: string;
  created_at: string;
  advisory_fields: string[];
  stop_summary: string;
  next_steps: string[];
}

export interface AdvisoryTaskDraft {
  draft_id: string;
  title: string;
  source: string;
  source_ref: string;
  evidence_ids: string[];
  advisory: boolean;
  requires_explicit_create: boolean;
  create_payload: CreateTaskRequest;
}

export interface WorkflowGuidanceAction {
  action_id: string;
  action_type: string;
  title: string;
  reason: string;
  priority: number;
  task_refs: string[];
  evidence_refs: string[];
  context_refs: string[];
  artifact_refs: Array<{
    kind: string;
    rel_path: string;
    sha256: string;
  }>;
  advisory: boolean;
  confirmed_fact: boolean;
  requires_explicit_operator_action: boolean;
}

export interface WorkflowGuidanceRef {
  reason_id?: string;
  input_id?: string;
  source: string;
  severity?: string;
  task_id: string;
  title: string;
  message?: string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface WorkflowGuidance {
  schema_version: string;
  current_phase: string;
  phase_label: string;
  summary: string;
  recommended_next_actions: WorkflowGuidanceAction[];
  blocking_reasons: WorkflowGuidanceRef[];
  required_inputs: WorkflowGuidanceRef[];
  advisory: boolean;
  confirmed_fact: boolean;
  requires_operator_decision: boolean;
  side_effects: Record<string, boolean>;
}

export type OperatorChecklistStatus = "done" | "active" | "pending" | "manual_check" | string;

export interface OperatorChecklistStage {
  stage_id: string;
  label: string;
  status: OperatorChecklistStatus;
  reason: string;
  next_action: string;
  target_section: string;
  target_label: string;
  target_panel?: string;
  task_refs: string[];
  evidence_refs: string[];
  context_refs: string[];
  audit_actions: string[];
  requires_operator_check: boolean;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface OperatorChecklist {
  schema_version: string;
  current_phase: string;
  summary: string;
  stages: OperatorChecklistStage[];
  advisory: boolean;
  confirmed_fact: boolean;
  requires_operator_decision: boolean;
  side_effects: Record<string, boolean>;
}

export type MissionPhase =
  | "intake"
  | "collection"
  | "correlation"
  | "conclusion"
  | "delivery"
  | string;

export type MissionStatus =
  | "idle"
  | "running"
  | "waiting_input"
  | "blocked"
  | "completed"
  | "degraded"
  | string;

export interface MissionAction {
  action_id: string;
  action_type: string;
  title: string;
  reason: string;
  priority: number;
  task_refs: string[];
  evidence_refs: string[];
  context_refs?: string[];
  artifact_refs?: Array<Record<string, string>>;
  advisory: boolean;
  confirmed_fact: boolean;
  requires_explicit_operator_action: boolean;
}

export interface CaseMissionResponse {
  schema_version: "traceusb.mission_control.v1";
  mission_id: string;
  case_id: string;
  objective: string;
  objective_source: string;
  objective_authority_ref: string;
  phase: MissionPhase;
  phase_basis: string[];
  status: MissionStatus;
  run_summary: {
    total: number;
    returned: number;
    active_count: number;
    terminal_count: number;
    outcome_unknown_count: number;
    status_counts: Record<string, number>;
    latest_run_id: string;
    latest_run_status: string;
    latest_updated_at: string;
    latest_run_ref: {
      run_id: string;
      status: string;
      updated_at: string;
      poll_url: string;
      authority: "runtime_run_endpoint" | string;
    } | null;
    history_integrity_status: "pass" | "degraded" | string;
    invalid_count: number;
  };
  coverage: {
    evidence_count: number;
    verified_claim_count: number;
    task_count: number;
    command_count: number;
    blocker_count: number;
    graph_node_count: number;
    graph_edge_count: number;
    review_saved: boolean;
    final_report_saved: boolean;
    archive_exported: boolean;
    bundle_exported: boolean;
  };
  blockers: MissionBlocker[];
  pending_confirmations: { count: number; invalid_count: number };
  pending_approvals: {
    count: number;
    invalid_count: number;
    orphaned_count: number;
  };
  next_actions: MissionAction[];
  authority: Record<string, string>;
  warnings: string[];
  updated_at: string;
  advisory: boolean;
  confirmed_fact: boolean;
  requires_operator_decision: boolean;
  side_effects: Record<string, boolean>;
}

export interface MissionBlocker {
  type: string;
  severity: string;
  task_id: string;
  title: string;
  message: string;
  evidence_ids: string[];
  run_id?: string;
  advisory?: boolean;
  confirmed_fact?: boolean;
}

export interface CaseFindingCoverage {
  time_range: { start: string | null; end: string | null };
  data_source_evidence_ids: string[];
  targets: string[];
  query_or_method: string;
  collection_position: string | null;
  known_limitations: string[];
}

export interface CaseFindingSemanticMetadata {
  finding_category: string;
  disposition: string;
  coverage: CaseFindingCoverage;
}

export interface CaseFinding {
  finding_id: string;
  claim_id: string;
  text: string;
  decision: string;
  classification: {
    requested: string;
    effective: string;
  };
  finding: CaseFindingSemanticMetadata | null;
  evidence_refs: string[];
  source_tool_call_ids: string[];
  audit_id: string;
  authority: {
    case_id: string;
    run_id: string;
    tool_call_id: string;
    claim_id: string;
  };
  report_surface: string;
  report_eligible: boolean;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface CaseFindingsResponse {
  schema_version: "traceusb.case_findings.v1";
  case_id: string;
  findings: CaseFinding[];
  summary: {
    total: number;
    confirmed_count: number;
    advisory_count: number;
    semantic_count: number;
    legacy_count: number;
    invalid_count: number;
    by_category: Record<string, number>;
    by_disposition: Record<string, number>;
  };
  warnings: string[];
  authority: "verified_claim_projection" | string;
  advisory: true;
  confirmed_fact: false;
  side_effects: Record<string, boolean>;
}

export type ResponseGuidanceStatus = "ready" | "review_required" | "degraded" | string;

export interface ResponseGuidanceCoverage {
  time_range: {
    start: string | null;
    end: string | null;
  };
  data_source_evidence_ids: string[];
  targets: string[];
  collection_position: string | null;
  known_limitations: string[];
}

export interface ResponseGuidanceItem {
  guidance_id: string;
  claim_id: string;
  action_code: string;
  priority: string;
  title: string;
  summary: string;
  finding_category: string;
  disposition: string;
  evidence_ids: string[];
  coverage: ResponseGuidanceCoverage;
  preconditions: string[];
  advisory: true;
  confirmed_fact: false;
  executed: false;
  requires_operator_decision: true;
}

export interface ResponseGuidanceManualReview {
  claim_id: string;
  evidence_ids: string[];
  reason_code: string;
  advisory: true;
  confirmed_fact: false;
  executed: false;
  requires_operator_decision: true;
}

export interface ResponseGuidanceResponse {
  schema_version: "traceusb.response_guidance.v1" | string;
  case_id: string;
  status: ResponseGuidanceStatus;
  guidance: ResponseGuidanceItem[];
  manual_review: ResponseGuidanceManualReview[];
  summary: {
    guidance_count: number;
    manual_review_count: number;
    source_finding_count: number;
    confirmed_finding_count: number;
  };
  authority: string;
  observed_at: string;
  advisory: true;
  confirmed_fact: false;
  side_effects: Record<string, boolean>;
  warnings: string[];
}

export type CaseDossierRunState =
  | "none"
  | "active"
  | "completed"
  | "cancelled"
  | "outcome_unknown"
  | "completed_race"
  | "authority_degraded"
  | string;

export interface CaseDossierLatestRun {
  run_id: string;
  status: string;
  state: CaseDossierRunState;
  terminal: boolean;
  result_status: string;
  updated_at: string;
  cancellation_phase: string;
  poll_url: string;
  authority: string;
  advisory: true;
  confirmed_fact: false;
}

export type CaseDossierHandoffStatus =
  | "ready"
  | "review_required"
  | "unavailable"
  | string;

export interface CaseDossierLatestHandoff {
  handoff_id: string;
  created_at: string | null;
  artifact_status: string;
  continuation_status: CaseDossierHandoffStatus;
  reason_codes: string[];
  claim_refs: string[];
  evidence_refs: string[];
  task_refs: string[];
  audit_refs: string[];
  next_actions: string[];
  warnings?: string[];
  authority: string;
  advisory: true;
  confirmed_fact: false;
}

export type CaseDeliveryReadinessStatus =
  | "ready"
  | "review_required"
  | "unavailable"
  | string;

export interface CaseDeliveryReadinessAction {
  action_code: string;
  owner: "agent_existing_tool" | "operator" | string;
}

export interface CaseDeliveryReadinessStage {
  stage_id: "run" | "review" | "report" | "response_guidance" | "handoff" | string;
  status: CaseDeliveryReadinessStatus;
  reason_codes: string[];
  next_actions: CaseDeliveryReadinessAction[];
  refs: Record<string, unknown>;
  authority: string;
  advisory: true;
  confirmed_fact: false;
}

export interface CaseDeliveryReadiness {
  schema_version: "traceusb.case_dossier.delivery_readiness.v2";
  case_id: string;
  status: CaseDeliveryReadinessStatus;
  stages: CaseDeliveryReadinessStage[];
  reason_codes: string[];
  next_actions: CaseDeliveryReadinessAction[];
  authority: string;
  observed_at: string;
  advisory: true;
  confirmed_fact: false;
  side_effects: Record<string, boolean>;
}

export interface CaseDossierResponse {
  schema_version: "traceusb.case_dossier.v2";
  legacy_schema_version: "traceusb.case_dossier.v1";
  case_id: string;
  case: {
    name: string;
    customer_name: string;
    status: string;
    created_at?: string | null;
    updated_at?: string | null;
  };
  summary: {
    confirmed_count: number;
    advisory_count: number;
    hypothesis_count: number;
    blocker_count: number;
    case_blocker_count: number;
    run_blocker_count: number;
    refs: {
      confirmed_claim_ids: string[];
      advisory_claim_ids: string[];
      hypothesis_claim_ids: string[];
      finding_ids: string[];
      evidence_ids: string[];
      task_ids: string[];
      run_ids: string[];
    };
  };
  latest_run: CaseDossierLatestRun;
  latest_handoff: CaseDossierLatestHandoff;
  report_review: {
    review_saved: boolean;
    review_audit_refs: string[];
    final_draft_saved: boolean;
    final_draft_count: number;
    final_draft_variants: string[];
    audit_refs: string[];
    latest: {
      action_type: string;
      audit_id: string;
      created_at?: string | null;
    } | null;
    authority: string;
    warnings: string[];
    advisory: true;
    confirmed_fact: false;
  };
  authority: Record<string, string>;
  delivery_readiness: CaseDeliveryReadiness;
  warnings: string[];
  observed_at: string;
  advisory: true;
  confirmed_fact: false;
  side_effects: Record<string, boolean>;
}

export interface CaseNotebookResponse {
  case_id: string;
  case: CaseStatusResponse["case"];
  summary_counts: CaseStatusCounts;
  investigation_state: InvestigationState;
  blockers: CaseStatusBlocker[];
  top_recommended_tasks: LoadedScenarioTask[];
  task_groups: CaseTaskGroup[];
  recent_evidence: LoadedScenarioEvidence[];
  recent_commands: CommandResult[];
  recent_ai_context: RecentAiContextSummary | null;
  workflow_guidance: WorkflowGuidance;
  operator_checklist: OperatorChecklist;
  mission: CaseMissionResponse;
  timeline_highlights: CaseTimelineEvent[];
  progress_note_markdown: string;
  advisory_task_drafts: AdvisoryTaskDraft[];
  side_effects: Record<string, boolean>;
  warnings: string[];
}

export interface TraceabilityFact {
  type: string;
  title: string;
  evidence_ids: string[];
  details?: Record<string, unknown>;
}

export interface TraceabilityHypothesis {
  type: string;
  title: string;
  evidence_ids: string[];
  details?: Record<string, unknown>;
}

export type TraceabilityGraphNode = Partial<LoadedScenarioGraphNode> &
  Record<string, unknown>;

export interface EdgeTraceabilityResponse {
  case_id: string;
  anchor: { type: "edge"; id: string };
  edge: LoadedScenarioGraphEdge;
  source_node: TraceabilityGraphNode;
  target_node: TraceabilityGraphNode;
  supporting_evidence: LoadedScenarioEvidence[];
  related_commands: CommandResult[];
  related_tasks: LoadedScenarioTask[];
  audit_events: CaseAuditEvent[];
  confirmed_facts: TraceabilityFact[];
  hypotheses: TraceabilityHypothesis[];
  deterministic_explanation: string;
}

export interface EvidenceTraceabilityResponse {
  case_id: string;
  anchor: { type: "evidence"; id: string };
  evidence: LoadedScenarioEvidence;
  related_edges: LoadedScenarioGraphEdge[];
  related_nodes: LoadedScenarioGraphNode[];
  related_commands: CommandResult[];
  related_tasks: LoadedScenarioTask[];
  audit_events: CaseAuditEvent[];
  confirmed_facts: TraceabilityFact[];
  hypotheses: TraceabilityHypothesis[];
  deterministic_explanation: string;
}

export interface EvidenceSearchSnippet {
  source: string;
  line: number;
  text: string;
}

export interface EvidenceSearchResult extends LoadedScenarioEvidence {
  case_id: string;
  size: number;
  parser_status: string;
  related_task_id?: string | null;
  related_command_id?: string | null;
  matched_fields: string[];
  snippets: EvidenceSearchSnippet[];
  snippet_count: number;
  scanned: boolean;
  skipped_reason?: string | null;
}

export interface EvidenceSearchSkippedDetail {
  evidence_id: string;
  reason: string;
}

export interface EvidenceSearchResponse {
  case_id: string;
  query: string;
  source_type?: string | null;
  limit: number;
  total_matched_evidence: number;
  truncated: boolean;
  results: EvidenceSearchResult[];
  scan_summary: {
    evidence_considered: number;
    evidence_scanned: number;
    evidence_skipped: number;
    skipped_details: EvidenceSearchSkippedDetail[];
    max_file_bytes: number;
    max_snippets_per_evidence: number;
  };
}

export interface NatTraceRequest {
  foreign_ioc?: string;
  public_egress_ip?: string;
  router_interface?: string;
  time_window_minutes: number;
  commit?: boolean;
}

export interface NatTraceBlocker {
  type: string;
  severity: string;
  message: string;
  evidence_refs: string[];
}

export interface NatTraceObservation {
  firewall_evidence_id: string;
  nat_evidence_id: string;
  dhcp_evidence_id: string;
  firewall: Record<string, unknown>;
  nat: Record<string, unknown>;
  dhcp: Record<string, unknown>;
  time_delta_seconds: number;
}

export interface NatTraceMatch {
  downstream_host_ip: string;
  hostname: string;
  mac: string;
  user: string;
  department: string;
  asset_owner: string;
  router_interface: string;
  foreign_ioc: string;
  public_egress_ip: string;
  protocol: string;
  confidence: string;
  evidence_refs: string[];
  matched_observations: number;
  time_delta_seconds: number;
  raw_rows: {
    observations: NatTraceObservation[];
  };
}

export interface NatTraceResponse {
  matches: NatTraceMatch[];
  blockers: NatTraceBlocker[];
  time_window_minutes: number;
  committed: boolean;
  blocker_committed: boolean;
  completed_task_ids?: string[];
  created_task_ids?: string[];
}

export interface TriageCorrelationRequest {
  commit: boolean;
}

export interface TriageCorrelationBlocker {
  type: string;
  severity: string;
  message: string;
  evidence_refs: string[];
}

export interface TriageCorrelationMatch {
  match_id: string;
  confidence: string;
  host_ip: string;
  hostname: string;
  remote_ip: string;
  remote_port: string;
  process_id: string;
  process_name: string;
  process_path: string;
  connection_evidence_id: string;
  process_evidence_id: string;
  supporting_evidence_ids: string[];
  graph_node_ids: string[];
  graph_edge_ids: string[];
}

export interface TriageCorrelationResponse {
  case_id: string;
  matches: TriageCorrelationMatch[];
  blockers: TriageCorrelationBlocker[];
  hypotheses: string[];
  committed: boolean;
  created_node_ids: string[];
  created_edge_ids: string[];
  audit_id?: string | null;
}

export interface PersistenceAnalysisRequest {
  commit: boolean;
}

export interface PersistenceAnalysisMatch {
  match_id: string;
  confidence: string;
  kind: string;
  name: string;
  command: string;
  path: string;
  user: string;
  location: string;
  evidence_id: string;
  matched_value: string;
  matched_node_id: string;
  matched_node_type: string;
  match_type: string;
  graph_node_id: string;
  graph_edge_id: string;
}

export interface PersistenceAnalysisHypothesis {
  hypothesis_id: string;
  type: string;
  severity: string;
  message: string;
  evidence_refs: string[];
  reasons: string[];
}

export interface PersistenceAnalysisBlocker {
  type: string;
  severity: string;
  message: string;
  evidence_refs: string[];
}

export interface PersistenceAnalysisResponse {
  case_id: string;
  matches: PersistenceAnalysisMatch[];
  hypotheses: PersistenceAnalysisHypothesis[];
  blockers: PersistenceAnalysisBlocker[];
  committed: boolean;
  created_node_ids: string[];
  created_edge_ids: string[];
  audit_id?: string | null;
}

async function readJsonOrThrow<T>(response: Response, label: string): Promise<T> {
  if (!response.ok) {
    let detail = `${label} request failed: ${response.status}`;
    let responseDetail: unknown = null;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      responseDetail = payload.detail ?? null;
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      } else if (
        payload.detail &&
        typeof payload.detail === "object" &&
        "message" in payload.detail &&
        typeof (payload.detail as { message?: unknown }).message === "string"
      ) {
        detail = (payload.detail as { message: string }).message;
      } else if (payload.detail) {
        detail = JSON.stringify(payload.detail);
      }
    } catch {
      // Keep the HTTP status message when the backend response is not JSON.
    }
    throw new ApiRequestError(detail, response.status, responseDetail);
  }
  return response.json() as Promise<T>;
}

export async function getSettings(): Promise<RuntimeSettings> {
  const response = await fetch("/api/settings");
  return readJsonOrThrow<RuntimeSettings>(response, "settings");
}

export async function createCase(
  request: CreateCaseRequest
): Promise<CreateCaseResponse> {
  const response = await fetch("/api/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<CreateCaseResponse>(response, "case create");
}

export async function getCaseBootstrap(
  caseId: string
): Promise<CaseBootstrapResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/bootstrap`
  );
  return readJsonOrThrow<CaseBootstrapResponse>(response, "case bootstrap");
}

export async function completeCaseBootstrap(
  caseId: string,
  request: CompleteCaseBootstrapRequest
): Promise<CaseBootstrapResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/bootstrap`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<CaseBootstrapResponse>(
    response,
    "case bootstrap complete"
  );
}

export async function getSystemReadiness(): Promise<SystemReadinessResponse> {
  const response = await fetch("/api/system/readiness");
  return readJsonOrThrow<SystemReadinessResponse>(response, "system readiness");
}

export async function setActiveCase(caseId: string): Promise<RuntimeSettings> {
  const response = await fetch("/api/settings/active-case", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id: caseId })
  });
  return readJsonOrThrow<RuntimeSettings>(response, "active case");
}

export async function runCommand(
  request: RunCommandRequest
): Promise<CommandResult> {
  const response = await fetch("/api/commands/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  if (response.status === 428) {
    try {
      const payload = (await response.clone().json()) as {
        detail?: CommandApprovalRequiredDetail;
      };
      if (
        payload.detail?.code === "action_approval_required" &&
        payload.detail.command_executed === false &&
        payload.detail.approval?.approval_id
      ) {
        throw new CommandApprovalRequiredError(payload.detail);
      }
    } catch (error) {
      if (error instanceof CommandApprovalRequiredError) {
        throw error;
      }
    }
  }
  return readJsonOrThrow<CommandResult>(response, "command");
}

export async function runDirectCommandLoop(
  request: DirectCommandLoopRequest
): Promise<DirectCommandLoopResponse> {
  const response = await fetch("/api/ai/direct-command-loop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<DirectCommandLoopResponse>(response, "direct command loop");
}

export async function sendAgentChat(
  request: AgentChatRequest
): Promise<AgentChatResponse | AgentRunAccepted> {
  const response = await fetch("/api/agent/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<AgentChatResponse | AgentRunAccepted>(response, "agent chat");
}

export async function uploadAgentAttachment(
  caseId: string,
  file: File
): Promise<StagedAttachment> {
  const formData = new FormData();
  formData.append("case_id", caseId);
  formData.append("file", file);
  const response = await fetch("/api/agent/attachments", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<StagedAttachment>(response, "agent attachment stage");
}

export async function listAgentAttachments(
  caseId: string,
  limit = 50
): Promise<StagedAttachmentListResponse> {
  const params = new URLSearchParams({
    case_id: caseId,
    limit: String(limit)
  });
  const response = await fetch(`/api/agent/attachments?${params.toString()}`);
  return readJsonOrThrow<StagedAttachmentListResponse>(
    response,
    "agent attachment list"
  );
}

export async function listAgentConfirmations(
  caseId: string,
  limit = 20
): Promise<AgentConfirmationListResponse> {
  const params = new URLSearchParams({
    case_id: caseId,
    limit: String(limit)
  });
  const response = await fetch(`/api/agent/confirmations?${params.toString()}`);
  return readJsonOrThrow<AgentConfirmationListResponse>(
    response,
    "agent confirmation list"
  );
}

export async function resolveAgentConfirmation(
  caseId: string,
  confirmationId: string,
  decision: "approved" | "rejected",
  note = ""
): Promise<AgentConfirmationResolveResponse> {
  const response = await fetch(
    `/api/agent/confirmations/${encodeURIComponent(confirmationId)}/resolve`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case_id: caseId,
        decision,
        note
      })
    }
  );
  return readJsonOrThrow<AgentConfirmationResolveResponse>(
    response,
    "agent confirmation resolve"
  );
}

export async function listActionApprovals(
  caseId: string,
  limit = 20
): Promise<ActionApprovalListResponse> {
  const params = new URLSearchParams({
    case_id: caseId,
    limit: String(limit)
  });
  const response = await fetch(`/api/agent/action-approvals?${params.toString()}`);
  return readJsonOrThrow<ActionApprovalListResponse>(
    response,
    "action approval list"
  );
}

export async function resolveActionApproval(
  caseId: string,
  approvalId: string,
  decision: "approved" | "rejected",
  operatorLabel: string,
  note = ""
): Promise<ActionApprovalResolveResponse> {
  const response = await fetch(
    `/api/agent/action-approvals/${encodeURIComponent(approvalId)}/resolve`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case_id: caseId,
        decision,
        operator_label: operatorLabel,
        note
      })
    }
  );
  return readJsonOrThrow<ActionApprovalResolveResponse>(
    response,
    "action approval resolve"
  );
}

export async function listCloudEvidenceAuthorizations(
  caseId: string
): Promise<CloudEvidenceAuthorizationListResponse> {
  const params = new URLSearchParams({ case_id: caseId });
  const response = await fetch(
    `/api/agent/cloud-evidence-authorizations?${params.toString()}`
  );
  return readJsonOrThrow<CloudEvidenceAuthorizationListResponse>(
    response,
    "cloud evidence authorization list"
  );
}

export async function createCloudEvidenceAuthorization(
  request: CloudEvidenceAuthorizationCreateRequest
): Promise<CloudEvidenceAuthorization> {
  const response = await fetch("/api/agent/cloud-evidence-authorizations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<CloudEvidenceAuthorization>(
    response,
    "cloud evidence authorization create"
  );
}

export async function revokeCloudEvidenceAuthorization(
  caseId: string,
  authorizationId: string,
  operatorLabel: string,
  reason: string
): Promise<CloudEvidenceAuthorization> {
  const response = await fetch(
    `/api/agent/cloud-evidence-authorizations/${encodeURIComponent(
      authorizationId
    )}/revoke`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case_id: caseId,
        operator_label: operatorLabel,
        reason
      })
    }
  );
  return readJsonOrThrow<CloudEvidenceAuthorization>(
    response,
    "cloud evidence authorization revoke"
  );
}

export async function listCloudEvidenceTransfers(
  caseId: string
): Promise<CloudEvidenceTransferListResponse> {
  const params = new URLSearchParams({ case_id: caseId });
  const response = await fetch(
    `/api/agent/cloud-evidence-transfers?${params.toString()}`
  );
  return readJsonOrThrow<CloudEvidenceTransferListResponse>(
    response,
    "cloud evidence transfer list"
  );
}

export async function getAgentRun(runId: string): Promise<AgentRunStatus> {
  const response = await fetch(`/api/agent/runs/${encodeURIComponent(runId)}`);
  return readJsonOrThrow<AgentRunStatus>(response, "agent run polling");
}

export async function cancelAgentRun(
  runId: string,
  caseId: string
): Promise<AgentRunCancelResponse> {
  const response = await fetch(
    `/api/agent/runs/${encodeURIComponent(runId)}/cancel`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: caseId })
    }
  );
  return readJsonOrThrow<AgentRunCancelResponse>(
    response,
    "agent run cancellation"
  );
}

export async function listAgentRuns(
  caseId: string,
  limit = 20
): Promise<AgentRunHistoryResponse> {
  const params = new URLSearchParams({
    case_id: caseId,
    limit: String(limit)
  });
  const response = await fetch(`/api/agent/runs?${params.toString()}`);
  return readJsonOrThrow<AgentRunHistoryResponse>(response, "agent run history");
}

export function isAgentRunAccepted(
  response: AgentChatResponse | AgentRunAccepted
): response is AgentRunAccepted {
  return (
    response.schema_version === "traceusb.agent_run.v1" &&
    "terminal" in response &&
    response.terminal === false &&
    "poll_url" in response
  );
}

export async function listAgentLoopContexts(
  caseId: string
): Promise<AgentLoopContextListResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/ai/contexts`
  );
  return readJsonOrThrow<AgentLoopContextListResponse>(response, "AI context list");
}

export async function getAgentLoopContext(
  caseId: string,
  contextId: string
): Promise<AgentLoopContextPacket> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/ai/contexts/${encodeURIComponent(contextId)}`
  );
  return readJsonOrThrow<AgentLoopContextPacket>(response, "AI context detail");
}

export async function runWindowsQuickTriage(
  request: WindowsQuickTriageRequest
): Promise<WindowsQuickTriageResponse> {
  const response = await fetch("/api/playbooks/windows-quick-triage/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<WindowsQuickTriageResponse>(response, "windows quick triage");
}

export async function getSampleProgressNote(): Promise<ProgressNoteResponse> {
  const response = await fetch("/api/ai/progress-note/sample", {
    method: "POST"
  });
  return readJsonOrThrow<ProgressNoteResponse>(response, "progress note");
}

export async function generateAiRecommendations(
  request: AiRecommendationsRequest
): Promise<AiRecommendationsResponse> {
  const response = await fetch("/api/ai/recommendations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<AiRecommendationsResponse>(response, "ai recommendations");
}

export async function listImportSourceTypes(): Promise<ImportSourceTypesResponse> {
  const response = await fetch("/api/imports/source-types");
  return readJsonOrThrow<ImportSourceTypesResponse>(response, "import source types");
}

export async function getMappingSchema(): Promise<MappingSchemaResponse> {
  const response = await fetch("/api/imports/mapping/schema");
  return readJsonOrThrow<MappingSchemaResponse>(response, "mapping schema");
}

export async function previewFieldMapping(
  caseId: string,
  request: MappingRequest
): Promise<MappingPreviewResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingPreviewResponse>(response, "mapping preview");
}

export async function applyFieldMapping(
  caseId: string,
  request: MappingRequest
): Promise<MappingApplyResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/apply`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingApplyResponse>(response, "mapping apply");
}

export async function saveMappingTemplate(
  caseId: string,
  request: MappingTemplateRequest
): Promise<MappingTemplateRecord> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/templates`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingTemplateRecord>(response, "mapping template save");
}

export async function listMappingTemplates(
  caseId: string
): Promise<MappingTemplateListResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/templates`
  );
  return readJsonOrThrow<MappingTemplateListResponse>(response, "mapping template list");
}

export async function getMappingTemplate(
  caseId: string,
  templateId: string
): Promise<MappingTemplateRecord> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/templates/${encodeURIComponent(templateId)}`
  );
  return readJsonOrThrow<MappingTemplateRecord>(response, "mapping template");
}

export async function listBuiltinMappingTemplates(): Promise<BuiltinMappingTemplateListResponse> {
  const response = await fetch("/api/imports/mapping/builtin-templates");
  return readJsonOrThrow<BuiltinMappingTemplateListResponse>(
    response,
    "built-in mapping templates"
  );
}

export async function suggestFieldMapping(
  caseId: string,
  request: MappingSuggestRequest
): Promise<MappingSuggestResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/suggest`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingSuggestResponse>(response, "mapping suggest");
}

export async function importEvidence(
  request: ImportEvidenceRequest
): Promise<ImportedEvidenceResponse> {
  const response = await fetch("/api/imports/evidence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<ImportedEvidenceResponse>(response, "evidence import");
}

export async function uploadEvidence(
  request: UploadEvidenceRequest
): Promise<ImportedEvidenceResponse> {
  const formData = new FormData();
  formData.append("case_id", request.case_id);
  formData.append("source_type", request.source_type);
  formData.append("file", request.file);
  const response = await fetch("/api/imports/upload", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<ImportedEvidenceResponse>(response, "evidence upload");
}

export async function uploadBundleEvidence(
  request: UploadBundleRequest
): Promise<BundleImportResponse> {
  const formData = new FormData();
  formData.append("case_id", request.case_id);
  formData.append("source_type", request.source_type);
  formData.append("file", request.file);
  const response = await fetch("/api/imports/upload-bundle", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<BundleImportResponse>(response, "bundle upload");
}

export async function pasteEvidence(
  request: PasteEvidenceRequest
): Promise<ImportedEvidenceResponse> {
  const response = await fetch("/api/imports/paste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<ImportedEvidenceResponse>(response, "paste import");
}

export async function promoteIoc(
  request: PromoteIocRequest
): Promise<PromoteIocResponse> {
  const response = await fetch("/api/imports/iocs/promote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<PromoteIocResponse>(response, "ioc promote");
}

export async function listScenarios(): Promise<ScenarioListResponse> {
  const response = await fetch("/api/imports/scenarios");
  return readJsonOrThrow<ScenarioListResponse>(response, "scenario list");
}

export async function getScenarioDetail(
  scenarioId: string
): Promise<ScenarioDetailResponse> {
  const response = await fetch(
    `/api/imports/scenarios/${encodeURIComponent(scenarioId)}`
  );
  return readJsonOrThrow<ScenarioDetailResponse>(response, "scenario detail");
}

export async function loadScenario(
  scenarioId: string,
  request: LoadScenarioRequest
): Promise<LoadedScenario> {
  const response = await fetch(`/api/imports/scenarios/${scenarioId}/load`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<LoadedScenario>(response, "scenario load");
}

export async function verifyScenario(
  scenarioId: string,
  request: ScenarioVerifyRequest
): Promise<ScenarioVerifyResponse> {
  const response = await fetch(
    `/api/imports/scenarios/${encodeURIComponent(scenarioId)}/verify`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<ScenarioVerifyResponse>(response, "scenario verify");
}

export async function listCases(): Promise<CaseListResponse> {
  const response = await fetch("/api/cases");
  return readJsonOrThrow<CaseListResponse>(response, "case list");
}

export async function getCase(caseId: string): Promise<LoadedScenarioCase> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}`);
  return readJsonOrThrow<LoadedScenarioCase>(response, "case detail");
}

export async function getCaseGraph(caseId: string): Promise<LoadedScenarioGraph> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/graph`);
  return readJsonOrThrow<LoadedScenarioGraph>(response, "case graph");
}

export async function getCaseEvidence(caseId: string): Promise<CaseEvidenceResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/evidence`);
  return readJsonOrThrow<CaseEvidenceResponse>(response, "case evidence");
}

export async function getCaseArtifact(
  caseId: string,
  request: ArtifactViewRequest
): Promise<ArtifactViewResponse> {
  const params = new URLSearchParams({
    ref_type: request.ref_type,
    ref: request.ref,
    artifact: request.artifact,
    offset: String(request.offset ?? 0),
    limit: String(request.limit ?? 65536)
  });
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/artifacts/view?${params.toString()}`
  );
  return readJsonOrThrow<ArtifactViewResponse>(response, "artifact viewer");
}

export async function searchEvidence(
  caseId: string,
  request: { q: string; source_type?: string; limit?: number }
): Promise<EvidenceSearchResponse> {
  const params = new URLSearchParams();
  params.set("q", request.q);
  if (request.source_type) {
    params.set("source_type", request.source_type);
  }
  if (request.limit) {
    params.set("limit", String(request.limit));
  }
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/evidence/search?${params.toString()}`
  );
  return readJsonOrThrow<EvidenceSearchResponse>(response, "evidence search");
}

export async function retrieveEvidencePack(
  caseId: string,
  request: EvidencePackRetrieveRequest
): Promise<EvidencePackResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/evidence-pack/retrieve`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<EvidencePackResponse>(response, "evidence pack");
}

export async function getCaseTasks(caseId: string): Promise<CaseTasksResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/tasks`);
  return readJsonOrThrow<CaseTasksResponse>(response, "case tasks");
}

export async function getCaseCommands(caseId: string): Promise<CaseCommandsResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/commands`);
  return readJsonOrThrow<CaseCommandsResponse>(response, "case commands");
}

export async function getCaseAudit(caseId: string): Promise<CaseAuditResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/audit`);
  return readJsonOrThrow<CaseAuditResponse>(response, "case audit");
}

export async function getCaseStatus(caseId: string): Promise<CaseStatusResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/status`);
  return readJsonOrThrow<CaseStatusResponse>(response, "case status");
}

export async function getCaseNotebook(caseId: string): Promise<CaseNotebookResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/notebook`);
  return readJsonOrThrow<CaseNotebookResponse>(response, "case notebook");
}

export async function getCaseMission(caseId: string): Promise<CaseMissionResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/mission`);
  return readJsonOrThrow<CaseMissionResponse>(response, "case mission");
}

export async function getCaseFindings(caseId: string): Promise<CaseFindingsResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/findings`);
  return readJsonOrThrow<CaseFindingsResponse>(response, "case findings");
}

export async function getCaseResponseGuidance(
  caseId: string
): Promise<ResponseGuidanceResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/response-guidance`
  );
  return readJsonOrThrow<ResponseGuidanceResponse>(response, "response guidance");
}

export async function getCaseDossier(caseId: string): Promise<CaseDossierResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/dossier`);
  return readJsonOrThrow<CaseDossierResponse>(response, "case dossier");
}

export async function getInvestigationReviewConsumer(
  caseId: string
): Promise<InvestigationReviewConsumerResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/review/consumer`
  );
  return readJsonOrThrow<InvestigationReviewConsumerResponse>(
    response,
    "investigation review consumer"
  );
}

export async function getFinalReportDelivery(
  caseId: string,
  limit = 100
): Promise<FinalReportDeliveryResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-delivery?${params.toString()}`
  );
  return readJsonOrThrow<FinalReportDeliveryResponse>(
    response,
    "final report delivery"
  );
}

export function finalReportDeliveryDownloadUrl(
  caseId: string,
  reportId: string
): string {
  return `/api/cases/${encodeURIComponent(caseId)}/reports/final-delivery/${encodeURIComponent(
    reportId
  )}/download`;
}

export async function getCaseTimeline(
  caseId: string,
  sourceTypes?: string[]
): Promise<CaseTimelineResponse> {
  const params = new URLSearchParams();
  if (sourceTypes && sourceTypes.length > 0) {
    params.set("source_types", sourceTypes.join(","));
  }
  const query = params.toString();
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/timeline${query ? `?${query}` : ""}`
  );
  return readJsonOrThrow<CaseTimelineResponse>(response, "case timeline");
}

export async function getEdgeTraceability(
  caseId: string,
  edgeId: string
): Promise<EdgeTraceabilityResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/traceability/edges/${encodeURIComponent(edgeId)}`
  );
  return readJsonOrThrow<EdgeTraceabilityResponse>(response, "edge traceability");
}

export async function getEvidenceTraceability(
  caseId: string,
  evidenceId: string
): Promise<EvidenceTraceabilityResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/traceability/evidence/${encodeURIComponent(evidenceId)}`
  );
  return readJsonOrThrow<EvidenceTraceabilityResponse>(response, "evidence traceability");
}

export async function createTask(
  caseId: string,
  request: CreateTaskRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<TaskMutationResponse>(response, "task create");
}

export async function transitionTask(
  caseId: string,
  taskId: string,
  request: TransitionTaskRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/tasks/${encodeURIComponent(taskId)}/transition`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TaskMutationResponse>(response, "task transition");
}

export async function updateTaskMetadata(
  caseId: string,
  taskId: string,
  request: UpdateTaskMetadataRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/tasks/${encodeURIComponent(taskId)}/metadata`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TaskMutationResponse>(response, "task metadata");
}

export async function saveProgressNoteArtifact(
  caseId: string
): Promise<SaveProgressNoteArtifactResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/progress-note`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveProgressNoteArtifactResponse>(response, "progress note artifact");
}

function reportVariantQuery(variant?: ReportVariant): string {
  if (!variant) {
    return "";
  }
  const params = new URLSearchParams({ variant });
  return `?${params.toString()}`;
}

export async function saveFinalReportDraft(
  caseId: string,
  variant?: ReportVariant
): Promise<SaveFinalReportDraftResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft${reportVariantQuery(variant)}`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportDraftResponse>(response, "final report draft");
}

export async function saveCustomerRequestPack(
  caseId: string
): Promise<CustomerRequestPackResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/request-pack`,
    { method: "POST" }
  );
  return readJsonOrThrow<CustomerRequestPackResponse>(response, "customer request pack");
}

export async function linkBlockerRecoveryReply(
  caseId: string,
  request: BlockerRecoveryLinkRequest
): Promise<BlockerRecoveryLinkResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/blocker-recovery/link`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<BlockerRecoveryLinkResponse>(
    response,
    "blocker recovery link"
  );
}

export async function runWebLogAnalysis(
  caseId: string,
  request: WebLogAnalysisRequest
): Promise<WebLogAnalysisResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/web-log-analysis`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<WebLogAnalysisResponse>(response, "web log analysis");
}

export async function runLinuxTriageAnalysis(
  caseId: string,
  request: LinuxTriageAnalysisRequest
): Promise<LinuxTriageAnalysisResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/linux-triage-analysis`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<LinuxTriageAnalysisResponse>(
    response,
    "linux triage analysis"
  );
}

export async function saveFinalReportDocx(
  caseId: string,
  variant?: ReportVariant
): Promise<SaveFinalReportDocxResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft/docx${reportVariantQuery(variant)}`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportDocxResponse>(response, "final report docx");
}

export async function saveFinalReportPdf(
  caseId: string,
  variant?: ReportVariant
): Promise<SaveFinalReportPdfResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft/pdf${reportVariantQuery(variant)}`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportPdfResponse>(response, "final report pdf");
}

export async function saveAuditLogExport(
  caseId: string
): Promise<SaveAuditLogExportResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/exports/audit-log`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveAuditLogExportResponse>(response, "audit log export");
}

export async function saveCaseEvidenceBundle(
  caseId: string
): Promise<CaseEvidenceBundleResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/exports/bundle`,
    { method: "POST" }
  );
  return readJsonOrThrow<CaseEvidenceBundleResponse>(
    response,
    "case evidence bundle"
  );
}

export async function listCaseEvidenceBundles(
  caseId: string,
  limit = 50
): Promise<CaseEvidenceBundleListResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/exports/bundles?${params.toString()}`
  );
  return readJsonOrThrow<CaseEvidenceBundleListResponse>(
    response,
    "case evidence bundle list"
  );
}

export function caseEvidenceBundleDownloadUrl(
  caseId: string,
  bundleId: string,
  artifact: CaseEvidenceBundleDownloadArtifact
): string {
  const params = new URLSearchParams({ artifact });
  return `/api/cases/${encodeURIComponent(caseId)}/exports/bundles/${encodeURIComponent(
    bundleId
  )}/download?${params.toString()}`;
}

export async function exportCaseArchive(
  caseId: string
): Promise<CaseArchiveExportResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/archive`,
    { method: "POST" }
  );
  return readJsonOrThrow<CaseArchiveExportResponse>(
    response,
    "case archive export"
  );
}

export async function listCaseArchives(
  caseId: string
): Promise<CaseArchiveListResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/archives`);
  return readJsonOrThrow<CaseArchiveListResponse>(response, "case archive list");
}

export function caseArchiveDownloadUrl(
  caseId: string,
  archiveId: string,
  artifact: CaseArchiveDownloadArtifact
): string {
  const params = new URLSearchParams({ artifact });
  return `/api/cases/${encodeURIComponent(caseId)}/archives/${encodeURIComponent(
    archiveId
  )}/download?${params.toString()}`;
}

export async function restoreCaseArchive(
  file: File
): Promise<CaseArchiveRestoreResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch("/api/case-archives/restore", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<CaseArchiveRestoreResponse>(
    response,
    "case archive restore"
  );
}

export async function exportInvestigationHandoff(
  caseId: string
): Promise<InvestigationHandoffExportResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/handoffs`,
    { method: "POST" }
  );
  return readJsonOrThrow<InvestigationHandoffExportResponse>(
    response,
    "investigation handoff export"
  );
}

export async function listInvestigationHandoffs(
  caseId: string,
  limit = 20
): Promise<InvestigationHandoffListResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/handoffs?${params.toString()}`
  );
  return readJsonOrThrow<InvestigationHandoffListResponse>(
    response,
    "investigation handoff list"
  );
}

export function investigationHandoffDownloadUrl(
  caseId: string,
  handoffId: string,
  artifact: InvestigationHandoffDownloadArtifact
): string {
  const params = new URLSearchParams({ artifact });
  return `/api/cases/${encodeURIComponent(caseId)}/handoffs/${encodeURIComponent(
    handoffId
  )}/download?${params.toString()}`;
}

export async function restoreInvestigationHandoff(
  file: File
): Promise<InvestigationHandoffRestoreResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch("/api/investigation-handoffs/restore", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<InvestigationHandoffRestoreResponse>(
    response,
    "investigation handoff restore"
  );
}

export async function saveInvestigationReview(
  caseId: string
): Promise<InvestigationReviewResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/review`,
    { method: "POST" }
  );
  return readJsonOrThrow<InvestigationReviewResponse>(
    response,
    "investigation review"
  );
}

export async function runNatTrace(
  caseId: string,
  request: NatTraceRequest
): Promise<NatTraceResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/nat-trace`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<NatTraceResponse>(response, "nat trace");
}

export async function runTriageCorrelation(
  caseId: string,
  request: TriageCorrelationRequest
): Promise<TriageCorrelationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/triage-correlation`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TriageCorrelationResponse>(response, "triage correlation");
}

export async function runPersistenceAnalysis(
  caseId: string,
  request: PersistenceAnalysisRequest
): Promise<PersistenceAnalysisResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/persistence-analysis`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<PersistenceAnalysisResponse>(response, "persistence analysis");
}
