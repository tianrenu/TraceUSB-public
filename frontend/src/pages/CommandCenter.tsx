import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Col,
  Divider,
  Form,
  Input,
  InputNumber,
  List,
  Row,
  Select,
  Space,
  Tag,
  Typography
} from "antd";
import { PlayCircleOutlined, RobotOutlined } from "@ant-design/icons";
import ArtifactViewerDrawer from "../components/ArtifactViewerDrawer";
import CommandOutput from "../components/CommandOutput";
import {
  getSettings,
  listAgentLoopContexts,
  runCommand,
  runDirectCommandLoop,
  runWindowsQuickTriage,
  type ArtifactViewRequest,
  type AgentLoopContextSummary,
  CommandApprovalRequiredError,
  type CommandApprovalRequiredDetail,
  type CommandResult,
  type DirectCommandLoopResponse,
  type DirectCommandLoopStep,
  type RunCommandRequest,
  type WindowsQuickTriageResponse,
  type WindowsQuickTriageStep
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { DEFAULT_CASE_ID, useCaseContext } from "../state/CaseContext";
import { useWorkspaceNavigation } from "../state/WorkspaceContext";

const { TextArea } = Input;

interface CommandFormValues {
  case_id: string;
  command_id: string;
  shell_type: RunCommandRequest["shell_type"];
  command_text: string;
  timeout_seconds: number;
  target?: string;
  purpose?: string;
  evidence_ids_text?: string;
  task_ids_text?: string;
  policy_approval_id?: string;
}

const initialValues: CommandFormValues = {
  case_id: DEFAULT_CASE_ID,
  command_id: "CMD-UI-0001",
  shell_type: "powershell",
  command_text: "Get-Date",
  timeout_seconds: 120
};

interface LoopFormValues {
  case_id: string;
  objective: string;
  max_steps: number;
  use_evidence_pack?: boolean;
  evidence_pack_query?: string;
}

interface QuickTriageFormValues {
  case_id: string;
  target_host?: string;
}

const loopInitialValues: LoopFormValues = {
  case_id: DEFAULT_CASE_ID,
  objective: "",
  max_steps: 3,
  use_evidence_pack: false,
  evidence_pack_query: ""
};

const quickTriageInitialValues: QuickTriageFormValues = {
  case_id: DEFAULT_CASE_ID,
  target_host: "WIN-FIN-023"
};

const loopStatusColor: Record<string, string> = {
  stopped: "green",
  llm_parse_error: "red",
  max_steps_reached: "gold"
};

function CommandCenter() {
  const { t } = useI18n();
  const { openWorkspace } = useWorkspaceNavigation();
  const { caseId, setCaseId, setLatestProgressNote } = useCaseContext();
  const [form] = Form.useForm<CommandFormValues>();
  const [loopForm] = Form.useForm<LoopFormValues>();
  const [quickTriageForm] = Form.useForm<QuickTriageFormValues>();
  const [running, setRunning] = useState(false);
  const [loopRunning, setLoopRunning] = useState(false);
  const [quickTriageRunning, setQuickTriageRunning] = useState(false);
  const [result, setResult] = useState<CommandResult | null>(null);
  const [approvalRequired, setApprovalRequired] =
    useState<CommandApprovalRequiredDetail | null>(null);
  const [loopResult, setLoopResult] = useState<DirectCommandLoopResponse | null>(null);
  const [quickTriageResult, setQuickTriageResult] =
    useState<WindowsQuickTriageResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loopError, setLoopError] = useState<string | null>(null);
  const [quickTriageError, setQuickTriageError] = useState<string | null>(null);
  const [minimaxConfigured, setMinimaxConfigured] = useState<boolean | null>(null);
  const [agentLoopMaxSteps, setAgentLoopMaxSteps] = useState(10);
  const [contextList, setContextList] = useState<AgentLoopContextSummary[]>([]);
  const [contextListError, setContextListError] = useState<string | null>(null);

  const submitCommand = async (values: CommandFormValues) => {
    setRunning(true);
    setError(null);
    setResult(null);
    setApprovalRequired(null);
    try {
      const normalizedCaseId = values.case_id.trim();
      const payload = await runCommand({
        case_id: normalizedCaseId,
        command_id: values.command_id.trim(),
        shell_type: values.shell_type,
        command_text: values.command_text,
        timeout_seconds: values.timeout_seconds,
        target: values.target?.trim() || undefined,
        purpose: values.purpose?.trim() || undefined,
        evidence_ids: parseIdentifierList(values.evidence_ids_text),
        task_ids: parseIdentifierList(values.task_ids_text),
        policy_approval_id: values.policy_approval_id?.trim() || undefined
      });
      setResult(payload);
      setCaseId(normalizedCaseId);
    } catch (currentError) {
      if (currentError instanceof CommandApprovalRequiredError) {
        setApprovalRequired(currentError.detail);
        setCaseId(values.case_id.trim());
        return;
      }
      setError(
        currentError instanceof Error
          ? currentError.message
          : "command request failed"
      );
    } finally {
      setRunning(false);
    }
  };

  const submitQuickTriage = async (values: QuickTriageFormValues) => {
    const normalizedCaseId = values.case_id.trim();
    if (!normalizedCaseId) {
      setQuickTriageError(t("command.validation.caseRequired"));
      return;
    }

    setQuickTriageRunning(true);
    setQuickTriageError(null);
    setQuickTriageResult(null);
    try {
      const payload = await runWindowsQuickTriage({
        case_id: normalizedCaseId,
        target_host: values.target_host?.trim() || undefined
      });
      setQuickTriageResult(payload);
      setCaseId(normalizedCaseId);
      if (payload.progress_note) {
        setLatestProgressNote(payload.progress_note);
      }
    } catch (currentError) {
      setQuickTriageError(
        currentError instanceof Error
          ? currentError.message
          : "windows quick triage request failed"
      );
    } finally {
      setQuickTriageRunning(false);
    }
  };

  const refreshContextList = async (targetCaseId = caseId) => {
    const normalizedCaseId = targetCaseId.trim();
    if (!normalizedCaseId) {
      setContextList([]);
      setContextListError(null);
      return;
    }

    try {
      const payload = await listAgentLoopContexts(normalizedCaseId);
      setContextList(payload.contexts);
      setContextListError(payload.warnings.join("; ") || null);
    } catch (currentError) {
      setContextListError(
        currentError instanceof Error ? currentError.message : "AI context list failed"
      );
    }
  };

  const submitLoop = async (values: LoopFormValues) => {
    const normalizedCaseId = values.case_id.trim();
    if (!normalizedCaseId) {
      setLoopError(t("command.validation.caseRequired"));
      return;
    }

    setLoopRunning(true);
    setLoopError(null);
    setLoopResult(null);
    try {
      const payload = await runDirectCommandLoop({
        case_id: normalizedCaseId,
        objective: values.objective.trim(),
        max_steps: values.max_steps,
        use_evidence_pack: Boolean(values.use_evidence_pack),
        evidence_pack_query: values.evidence_pack_query?.trim() || undefined
      });
      setLoopResult(payload);
      setCaseId(normalizedCaseId);
      await refreshContextList(normalizedCaseId);
      if (payload.progress_note) {
        setLatestProgressNote(payload.progress_note);
      }
    } catch (currentError) {
      setLoopError(
        currentError instanceof Error
          ? currentError.message
          : "direct command loop request failed"
      );
    } finally {
      setLoopRunning(false);
    }
  };

  useEffect(() => {
    form.setFieldsValue({ case_id: caseId });
    loopForm.setFieldsValue({ case_id: caseId });
    quickTriageForm.setFieldsValue({ case_id: caseId });
  }, [caseId, form, loopForm, quickTriageForm]);

  useEffect(() => {
    void getSettings()
      .then((settings) => {
        setMinimaxConfigured(settings.minimax.configured);
        setAgentLoopMaxSteps(settings.agent_loop_max_steps);
        loopForm.setFieldsValue({ max_steps: Math.min(3, settings.agent_loop_max_steps) });
      })
      .catch(() => {
        setMinimaxConfigured(false);
      });
  }, [loopForm]);

  return (
    <section className="page-section" id="command-center">
      <div className="section-heading">
        <Typography.Title level={4}>{t("command.title")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("command.subtitle")}
        </Typography.Text>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={9}>
          <div className="panel command-form-panel">
            <div className="panel-heading">
              <Typography.Title level={5}>{t("command.runTitle")}</Typography.Title>
            </div>

            <Form
              form={form}
              layout="vertical"
              initialValues={initialValues}
              onFinish={submitCommand}
            >
              <Row gutter={12}>
                <Col xs={24} md={12}>
                  <Form.Item
                    label="case_id"
                    name="case_id"
                    rules={[{ required: true, message: t("command.validation.caseRequired") }]}
                  >
                    <Input placeholder={DEFAULT_CASE_ID} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item
                    label="command_id"
                    name="command_id"
                    rules={[{ required: true, message: t("command.validation.commandIdRequired") }]}
                  >
                    <Input placeholder="CMD-UI-0001" />
                  </Form.Item>
                </Col>
              </Row>

              <Row gutter={12}>
                <Col xs={24} md={12}>
                  <Form.Item label="shell_type" name="shell_type">
                    <Select
                      options={[
                        { label: "PowerShell", value: "powershell" },
                        { label: "cmd", value: "cmd" }
                      ]}
                    />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item
                    label="timeout_seconds"
                    name="timeout_seconds"
                    rules={[{ required: true, message: t("command.validation.timeoutRequired") }]}
                  >
                    <InputNumber min={1} precision={0} className="full-width" />
                  </Form.Item>
                </Col>
              </Row>

              <Form.Item
                label="command_text"
                name="command_text"
                rules={[{ required: true, message: t("command.validation.commandTextRequired") }]}
              >
                <TextArea
                  rows={7}
                  spellCheck={false}
                  placeholder="Get-NetTCPConnection | Select-Object -First 20"
                />
              </Form.Item>

              <Alert
                type="info"
                showIcon
                className="command-loop-alert"
                message={t("command.policyTitle")}
                description={t("command.policyDescription")}
              />

              <Row gutter={12}>
                <Col xs={24} md={12}>
                  <Form.Item label="target" name="target">
                    <Input placeholder={t("command.targetPlaceholder")} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item label="purpose" name="purpose">
                    <Input placeholder={t("command.purposePlaceholder")} />
                  </Form.Item>
                </Col>
              </Row>

              <Row gutter={12}>
                <Col xs={24} md={12}>
                  <Form.Item label="Evidence IDs" name="evidence_ids_text">
                    <Input placeholder={t("command.evidenceIdsPlaceholder")} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item label="Task IDs" name="task_ids_text">
                    <Input placeholder={t("command.taskIdsPlaceholder")} />
                  </Form.Item>
                </Col>
              </Row>

              <Form.Item label={t("command.approvalIdLabel")} name="policy_approval_id">
                <Input placeholder="APRV-..." />
              </Form.Item>

              <Space wrap>
                <Button
                  type="primary"
                  htmlType="submit"
                  icon={<PlayCircleOutlined />}
                  loading={running}
                >
                  {t("command.execute")}
                </Button>
                <Button
                  onClick={() => {
                    form.resetFields();
                    setResult(null);
                    setError(null);
                    setApprovalRequired(null);
                  }}
                >
                  {t("command.reset")}
                </Button>
              </Space>
            </Form>
          </div>
        </Col>

        <Col xs={24} xl={15}>
          <div className="panel command-result-panel">
            {running ? (
              <Alert
                type="info"
                showIcon
                message={t("command.running")}
                description={t("command.runningDescription")}
              />
            ) : approvalRequired ? (
              <Alert
                type="warning"
                showIcon
                message={t("command.approvalRequired")}
                description={
                  <Space direction="vertical" className="full-width" size={6}>
                    <Typography.Text copyable code>
                      {approvalRequired.approval.approval_id}
                    </Typography.Text>
                    <Typography.Text>
                      {approvalRequired.approval.risk_tier} /{" "}
                      {approvalRequired.approval.risk_categories.join(", ")}
                    </Typography.Text>
                    <Typography.Text type="secondary">
                      {t("command.approvalInstructions")}
                    </Typography.Text>
                  </Space>
                }
                action={
                  <Button
                    onClick={() => openWorkspace("ai-investigation-console")}
                  >
                    {t("command.viewApprovals")}
                  </Button>
                }
              />
            ) : error ? (
              <Alert
                type="error"
                showIcon
                message={t("command.failed")}
                description={error}
              />
            ) : result ? (
              <CommandOutput result={result} />
            ) : (
              <div className="empty-workspace">
                <Typography.Title level={5}>{t("command.emptyTitle")}</Typography.Title>
                <Typography.Text type="secondary">
                  {t("command.emptyDescription")}
                </Typography.Text>
              </div>
            )}
          </div>
        </Col>

        <Col xs={24} xl={9}>
          <div className="panel command-form-panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Windows Quick Triage</Typography.Title>
              <Tag>Playbook</Tag>
            </div>

            <Alert
              type="info"
              showIcon
              className="command-loop-alert"
              message={t("command.quickTriageBoundaryTitle")}
              description={t("command.quickTriageBoundaryDescription")}
            />

            <Form
              form={quickTriageForm}
              layout="vertical"
              initialValues={quickTriageInitialValues}
              onFinish={submitQuickTriage}
            >
              <Form.Item
                label="case_id"
                name="case_id"
                rules={[{ required: true, message: t("command.validation.caseRequired") }]}
              >
                <Input placeholder={DEFAULT_CASE_ID} />
              </Form.Item>
              <Form.Item label="target_host" name="target_host">
                <Input placeholder="WIN-FIN-023" />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                icon={<PlayCircleOutlined />}
                loading={quickTriageRunning}
              >
                {t("command.quickTriageRun")}
              </Button>
            </Form>
          </div>
        </Col>

        <Col xs={24} xl={15}>
          <div className="panel command-result-panel">
            <QuickTriageResultPanel
              running={quickTriageRunning}
              error={quickTriageError}
              result={quickTriageResult}
            />
          </div>
        </Col>

        <Col xs={24} xl={9}>
          <div className="panel command-form-panel">
            <div className="panel-heading">
              <Typography.Title level={5}>AI Direct Command Loop</Typography.Title>
              <Tag>{agentLoopMaxSteps} max steps</Tag>
            </div>

            {minimaxConfigured === false && (
              <Alert
                type="warning"
                showIcon
                className="command-loop-alert"
                message={t("command.minimaxMissing")}
                description={t("command.minimaxMissingDescription")}
              />
            )}

            <Form
              form={loopForm}
              layout="vertical"
              initialValues={{
                ...loopInitialValues,
                objective: t("command.loopDefaultObjective")
              }}
              onFinish={submitLoop}
            >
              <Form.Item
                label="case_id"
                name="case_id"
                rules={[{ required: true, message: t("command.validation.caseRequired") }]}
              >
                <Input placeholder={DEFAULT_CASE_ID} />
              </Form.Item>
              <Form.Item
                label="objective"
                name="objective"
                rules={[{ required: true, message: t("command.validation.objectiveRequired") }]}
              >
                <TextArea rows={6} spellCheck={false} />
              </Form.Item>
              <Form.Item
                label="max_steps"
                name="max_steps"
                rules={[{ required: true, message: t("command.validation.maxStepsRequired") }]}
              >
                <InputNumber
                  min={1}
                  max={agentLoopMaxSteps}
                  precision={0}
                  className="full-width"
                />
              </Form.Item>
              <Form.Item
                name="use_evidence_pack"
                valuePropName="checked"
              >
                <Checkbox>{t("command.useEvidencePack")}</Checkbox>
              </Form.Item>
              <Form.Item label="evidence_pack_query" name="evidence_pack_query">
                <Input placeholder={t("command.evidencePackQueryPlaceholder")} />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                icon={<RobotOutlined />}
                loading={loopRunning}
                disabled={minimaxConfigured === false}
              >
                {t("command.loopStart")}
              </Button>
            </Form>
          </div>
        </Col>

        <Col xs={24} xl={15}>
          <div className="panel command-result-panel">
            <LoopResultPanel
              running={loopRunning}
              error={loopError}
              result={loopResult}
              contextList={contextList}
              contextListError={contextListError}
            />
          </div>
        </Col>
      </Row>
    </section>
  );
}

function QuickTriageResultPanel({
  running,
  error,
  result
}: {
  running: boolean;
  error: string | null;
  result: WindowsQuickTriageResponse | null;
}) {
  const { t } = useI18n();
  if (running) {
    return (
      <Alert
        type="info"
        showIcon
        message={t("command.quickTriageRunning")}
        description={t("command.quickTriageRunningDescription")}
      />
    );
  }

  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message={t("command.quickTriageFailed")}
        description={error}
      />
    );
  }

  if (!result) {
    return (
      <div className="empty-workspace">
        <Typography.Title level={5}>{t("command.quickTriageEmptyTitle")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("command.quickTriageEmptyDescription")}
        </Typography.Text>
      </div>
    );
  }

  return (
    <Space direction="vertical" size={14} className="full-width">
      <Space wrap>
        <Tag color={result.status === "completed" ? "green" : "gold"}>
          {result.status}
        </Tag>
        <Tag>{result.steps.length} steps</Tag>
        <Tag color="blue">{result.manifest_evidence_id}</Tag>
        {result.completed_task_ids.length > 0 && (
          <Tag color="green">{result.completed_task_ids.length} tasks completed</Tag>
        )}
      </Space>
      <Typography.Paragraph className="command-text-block">
        {result.summary}
      </Typography.Paragraph>
      <Typography.Text copyable className="path-text">
        manifest: {result.manifest_rel_path}
      </Typography.Text>
      <List
        size="small"
        dataSource={result.steps}
        renderItem={(step) => <QuickTriageStepItem step={step} />}
      />
      <Divider />
      <div>
        <Typography.Text strong>Evidence IDs</Typography.Text>
        <div className="command-loop-evidence-list">
          <Space wrap>
            {result.evidence_ids.map((evidenceId) => (
              <Tag color="blue" key={evidenceId}>
                {evidenceId}
              </Tag>
            ))}
          </Space>
        </div>
      </div>
      <div>
        <Typography.Text strong>Progress Note</Typography.Text>
        <pre className="markdown-preview command-loop-progress-note">
          {result.progress_note}
        </pre>
      </div>
    </Space>
  );
}

function QuickTriageStepItem({ step }: { step: WindowsQuickTriageStep }) {
  const completed = step.status === "completed";
  return (
    <List.Item>
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Tag color={completed ? "green" : "red"}>{step.status}</Tag>
          <Typography.Text strong>{step.step_name}</Typography.Text>
          <Tag>{step.shell_type}</Tag>
          {step.exit_code !== undefined && step.exit_code !== null && (
            <Tag color={step.exit_code === 0 ? "green" : "gold"}>
              exit {step.exit_code}
            </Tag>
          )}
          {step.requires_admin && <Tag color="orange">admin</Tag>}
          {step.evidence_id && <Tag color="blue">{step.evidence_id}</Tag>}
        </Space>
        <Typography.Text className="command-text-block">
          {step.command_text}
        </Typography.Text>
        {step.error && (
          <Alert type="warning" showIcon message={step.error} />
        )}
        {step.stdout_rel_path && (
          <Typography.Text copyable className="path-text">
            stdout: {step.stdout_rel_path}
          </Typography.Text>
        )}
      </Space>
    </List.Item>
  );
}

function LoopResultPanel({
  running,
  error,
  result,
  contextList,
  contextListError
}: {
  running: boolean;
  error: string | null;
  result: DirectCommandLoopResponse | null;
  contextList: AgentLoopContextSummary[];
  contextListError: string | null;
}) {
  const { t } = useI18n();
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(null);

  const openArtifact = (request: ArtifactViewRequest) => {
    setArtifactRequest(request);
    setArtifactOpen(true);
  };

  if (running) {
    return (
      <Alert
        type="info"
        showIcon
        message={t("command.loopRunning")}
        description={t("command.loopRunningDescription")}
      />
    );
  }

  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message={t("command.loopFailed")}
        description={error}
      />
    );
  }

  if (!result) {
    return (
      <div className="empty-workspace">
        <Typography.Title level={5}>{t("command.loopEmptyTitle")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("command.loopEmptyDescription")}
        </Typography.Text>
      </div>
    );
  }

  return (
    <Space direction="vertical" size={14} className="full-width">
      <Space wrap>
        <Tag color={loopStatusColor[result.status] ?? "default"}>
          {result.status}
        </Tag>
        <Tag>{result.steps.length} steps</Tag>
        <Tag>{result.evidence_ids.length} Evidence IDs</Tag>
      </Space>
      <Typography.Paragraph className="command-text-block">
        {result.summary || t("command.summaryEmpty")}
      </Typography.Paragraph>
      {result.status === "llm_parse_error" && (
        <Alert
          type="warning"
          showIcon
          message="LLM parse error"
          description={t("command.parseErrorDescription")}
        />
      )}
      {result.status === "max_steps_reached" && (
        <Alert
          type="warning"
          showIcon
          message={t("command.maxStepsReached")}
          description={t("command.maxStepsDescription")}
        />
      )}
      {result.context_packet && (
        <Space direction="vertical" size={8} className="full-width">
          <Alert
            type="info"
            showIcon
            message={t("command.contextWorkbench")}
            description={t("command.contextBoundaryDescription")}
          />
          <Space direction="vertical" size={4} className="full-width">
            <Typography.Text copyable className="path-text">
              context_id: {result.context_packet.context_id}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              context_rel_path: {result.context_packet.rel_path}
            </Typography.Text>
            <Typography.Text copyable className="hash-text">
              context_sha256: {result.context_packet.sha256}
            </Typography.Text>
            <Typography.Text type="secondary">
              audit: {result.context_packet.audit?.action_type || "ai.context.saved"}
            </Typography.Text>
          </Space>
        </Space>
      )}
      {result.evidence_pack && (
        <EvidencePackContextPanel evidencePack={result.evidence_pack} />
      )}
      {contextListError && (
        <Alert
          type="warning"
          showIcon
            message={t("command.contextListWarning")}
          description={contextListError}
        />
      )}
      {contextList.length > 0 && (
        <div>
          <Typography.Text strong>{t("command.recentContexts")}</Typography.Text>
          <List
            size="small"
            dataSource={contextList.slice(0, 5)}
            renderItem={(item) => (
              <List.Item>
                <Space direction="vertical" size={2} className="full-width">
                  <Space wrap>
                    <Tag>{item.status}</Tag>
                    <Typography.Text copyable>{item.context_id}</Typography.Text>
                    <Tag>{item.step_count} steps</Tag>
                    <Tag>{item.evidence_ids.length} Evidence IDs</Tag>
                  </Space>
                  <Typography.Text type="secondary">{item.objective}</Typography.Text>
                  <Typography.Text copyable className="path-text">
                    {item.rel_path}
                  </Typography.Text>
                </Space>
              </List.Item>
            )}
          />
        </div>
      )}
      <List
        size="small"
        dataSource={result.steps}
        renderItem={(step) => (
          <LoopStepItem step={step} onOpenArtifact={openArtifact} />
        )}
      />
      <Divider />
      <div>
        <Typography.Text strong>Evidence IDs</Typography.Text>
        <div className="command-loop-evidence-list">
          {result.evidence_ids.length > 0 ? (
            <Space wrap>
              {result.evidence_ids.map((evidenceId) => (
                <Tag color="blue" key={evidenceId}>
                  {evidenceId}
                </Tag>
              ))}
            </Space>
          ) : (
            <Typography.Text type="secondary">{t("command.evidenceIdsEmpty")}</Typography.Text>
          )}
        </div>
      </div>
      <div>
        <Typography.Text strong>Progress Note</Typography.Text>
        <pre className="markdown-preview command-loop-progress-note">
          {result.progress_note}
        </pre>
      </div>
      <ArtifactViewerDrawer
        caseId={result.case_id}
        open={artifactOpen}
        request={artifactRequest}
        onClose={() => setArtifactOpen(false)}
      />
    </Space>
  );
}

function EvidencePackContextPanel({
  evidencePack
}: {
  evidencePack: NonNullable<DirectCommandLoopResponse["evidence_pack"]>;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={6} className="full-width">
      <Alert
        type="info"
        showIcon
        message={t("command.evidencePackContext")}
        description={t("command.evidencePackContextDescription")}
      />
      <Space wrap>
        <Tag>{evidencePack.query}</Tag>
        {evidencePack.results.map((item) => (
          <Tag color="blue" key={`${item.rank}-${item.source_ref}`}>
            {item.source_ref}
          </Tag>
        ))}
      </Space>
    </Space>
  );
}

function LoopStepItem({
  step,
  onOpenArtifact
}: {
  step: DirectCommandLoopStep;
  onOpenArtifact: (request: ArtifactViewRequest) => void;
}) {
  const { t } = useI18n();
  if (step.action === "stop") {
    return (
      <List.Item>
        <Space direction="vertical" size={6} className="full-width">
          <Space wrap>
            <Tag color="green">step {step.step_index}</Tag>
            <Typography.Text strong>stop</Typography.Text>
          </Space>
          <Typography.Text>{step.summary || "AI requested stop."}</Typography.Text>
          <Typography.Text type="secondary">
            {t("command.nextStepsBoundary")}
          </Typography.Text>
          {step.next_steps && step.next_steps.length > 0 && (
            <List
              size="small"
              dataSource={step.next_steps}
              renderItem={(item) => <List.Item>{item}</List.Item>}
            />
          )}
        </Space>
      </List.Item>
    );
  }

  return (
    <List.Item>
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Tag color={step.exit_code === 0 ? "green" : "red"}>
            exit {step.exit_code ?? "-"}
          </Tag>
          <Typography.Text strong>{step.command_id}</Typography.Text>
          <Tag>{step.shell_type}</Tag>
          {step.evidence_id && <Tag color="blue">{step.evidence_id}</Tag>}
        </Space>
        {step.reason && (
          <Typography.Text type="secondary">
            AI rationale advisory: {step.reason}
          </Typography.Text>
        )}
        <Typography.Text className="command-text-block">
        {step.command_text}
      </Typography.Text>
        {step.command_id && (
          <Space wrap>
            <Button
              size="small"
              disabled={!step.stdout_rel_path}
              onClick={() =>
                onOpenArtifact({
                  ref_type: "command",
                  ref: step.command_id || "",
                  artifact: "stdout"
                })
              }
            >
              {t("command.openStdout")}
            </Button>
            <Button
              size="small"
              disabled={!step.stderr_rel_path}
              onClick={() =>
                onOpenArtifact({
                  ref_type: "command",
                  ref: step.command_id || "",
                  artifact: "stderr"
                })
              }
            >
              {t("command.openStderr")}
            </Button>
            <Button
              size="small"
              disabled={!step.evidence_rel_path}
              onClick={() =>
                onOpenArtifact({
                  ref_type: "command",
                  ref: step.command_id || "",
                  artifact: "evidence"
                })
              }
            >
              {t("command.openEvidenceJson")}
            </Button>
          </Space>
        )}
        <Row gutter={[12, 12]}>
          <Col xs={24} lg={12}>
            <SnippetBlock title="stdout head" value={step.stdout_head} />
          </Col>
          <Col xs={24} lg={12}>
            <SnippetBlock title="stderr head" value={step.stderr_head} />
          </Col>
        </Row>
        {step.output_sha256 && (
          <Typography.Text copyable className="hash-text">
            output_sha256: {step.output_sha256}
          </Typography.Text>
        )}
        {step.stdout_rel_path && (
          <Typography.Text copyable className="path-text">
            stdout_rel_path: {step.stdout_rel_path}
          </Typography.Text>
        )}
        {step.stderr_rel_path && (
          <Typography.Text copyable className="path-text">
            stderr_rel_path: {step.stderr_rel_path}
          </Typography.Text>
        )}
        {step.evidence_rel_path && (
          <Typography.Text copyable className="path-text">
            evidence_rel_path: {step.evidence_rel_path}
          </Typography.Text>
        )}
      </Space>
    </List.Item>
  );
}

function SnippetBlock({ title, value }: { title: string; value?: string }) {
  return (
    <div className="command-loop-snippet">
      <Typography.Text strong>{title}</Typography.Text>
      <pre className="command-text-block">{value || "(empty)"}</pre>
    </div>
  );
}

export default CommandCenter;

function parseIdentifierList(value?: string): string[] {
  if (!value?.trim()) {
    return [];
  }
  return Array.from(
    new Set(
      value
        .split(/[\s,，;；]+/)
        .map((item) => item.trim())
        .filter(Boolean)
    )
  ).sort();
}
