import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  List,
  Result,
  Row,
  Skeleton,
  Space,
  Table,
  Tag,
  Typography
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  DatabaseOutlined,
  ImportOutlined,
  ReloadOutlined
} from "@ant-design/icons";
import {
  getScenarioDetail,
  listScenarios,
  loadScenario,
  setActiveCase,
  verifyScenario,
  type LoadedScenario,
  type LoadedScenarioEvidence,
  type LoadedScenarioTask,
  type LoadScenarioRequest,
  type ScenarioDetailResponse,
  type ScenarioFileEntry,
  type ScenarioSummary,
  type ScenarioVerifyResponse
} from "../api/client";
import InvestigationGraph from "../components/InvestigationGraph";
import { useI18n } from "../i18n/I18nContext";
import { DEFAULT_CASE_ID, useCaseContext } from "../state/CaseContext";

const defaultFormValues: LoadScenarioRequest = {
  case_id: DEFAULT_CASE_ID,
  case_name: "Multi-Hop Trace Demo",
  customer_name: "Synthetic Lab"
};

const summaryLabels: Record<keyof LoadedScenario["summary"], string> = {
  foreign_ioc: "Foreign IOC",
  public_egress_ip: "Public Egress IP",
  router_interface: "Router Interface",
  downstream_host_ip: "Downstream Host IP",
  hostname: "Hostname",
  suspicious_process: "Suspicious Process"
};

const taskStatusColor: Record<string, string> = {
  ready: "blue",
  completed: "green",
  waiting_customer: "orange",
  waiting_authorization: "gold",
  running: "processing",
  excluded: "default"
};

const verifyStatusColor: Record<string, string> = {
  passed: "green",
  failed: "red"
};

function groupTasks(tasks: LoadedScenarioTask[]) {
  return tasks.reduce<Record<string, LoadedScenarioTask[]>>((groups, task) => {
    const status = task.status || "unknown";
    groups[status] = [...(groups[status] ?? []), task];
    return groups;
  }, {});
}

function ScenarioImport() {
  const { t } = useI18n();
  const { caseId, setCaseId, refreshRuntimeSettings } = useCaseContext();
  const [form] = Form.useForm<LoadScenarioRequest>();
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [selectedScenarioId, setSelectedScenarioId] = useState<string | null>(null);
  const [scenarioLoading, setScenarioLoading] = useState(true);
  const [scenarioError, setScenarioError] = useState<string | null>(null);
  const [loadingResult, setLoadingResult] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadedScenario, setLoadedScenario] = useState<LoadedScenario | null>(
    null
  );
  const [scenarioDetail, setScenarioDetail] =
    useState<ScenarioDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [verifyResult, setVerifyResult] =
    useState<ScenarioVerifyResponse | null>(null);
  const [verifyLoading, setVerifyLoading] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const selectedScenario = scenarios.find(
    (scenario) => scenario.id === selectedScenarioId
  );

  const loadScenarioList = async () => {
    setScenarioLoading(true);
    setScenarioError(null);
    try {
      const payload = await listScenarios();
      setScenarios(payload.scenarios);
      const preferred =
        payload.scenarios.find(
          (scenario) => scenario.id === "multi-hop-trace-001"
        ) ?? payload.scenarios[0];
      setSelectedScenarioId(preferred?.id ?? null);
    } catch (currentError) {
      setScenarioError(
        currentError instanceof Error
          ? currentError.message
          : "scenario list request failed"
      );
    } finally {
      setScenarioLoading(false);
    }
  };

  const loadScenarioDetail = async (scenarioId: string) => {
    setDetailLoading(true);
    setDetailError(null);
    setVerifyResult(null);
    setVerifyError(null);
    try {
      const payload = await getScenarioDetail(scenarioId);
      setScenarioDetail(payload);
    } catch (currentError) {
      setDetailError(
        currentError instanceof Error
          ? currentError.message
          : "scenario detail request failed"
      );
      setScenarioDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  const runGoldenVerify = async () => {
    if (!selectedScenarioId) {
      return;
    }

    setVerifyLoading(true);
    setVerifyError(null);
    try {
      const payload = await verifyScenario(selectedScenarioId, {
        keep_case: false
      });
      setVerifyResult(payload);
    } catch (currentError) {
      setVerifyError(
        currentError instanceof Error
          ? currentError.message
          : "scenario verify request failed"
      );
      setVerifyResult(null);
    } finally {
      setVerifyLoading(false);
    }
  };

  const submitLoad = async (values: LoadScenarioRequest) => {
    const scenarioId = selectedScenarioId ?? scenarios[0]?.id;
    if (!scenarioId) {
      setLoadError(t("scenario.noneLoadable"));
      return;
    }

    setLoadingResult(true);
    setLoadError(null);
    try {
      const request: LoadScenarioRequest = {};
      if (values.case_id?.trim()) {
        request.case_id = values.case_id.trim();
      }
      if (values.case_name?.trim()) {
        request.case_name = values.case_name.trim();
      }
      if (values.customer_name?.trim()) {
        request.customer_name = values.customer_name.trim();
      }
      const payload = await loadScenario(scenarioId, request);
      setLoadedScenario(payload);
      const settings = await setActiveCase(payload.case.case_id);
      setCaseId(settings.active_case_id ?? payload.case.case_id);
      await refreshRuntimeSettings();
    } catch (currentError) {
      setLoadError(
        currentError instanceof Error
          ? currentError.message
          : "scenario load request failed"
      );
      setLoadedScenario(null);
    } finally {
      setLoadingResult(false);
    }
  };

  useEffect(() => {
    void loadScenarioList();
  }, []);

  useEffect(() => {
    if (selectedScenarioId) {
      void loadScenarioDetail(selectedScenarioId);
    } else {
      setScenarioDetail(null);
      setVerifyResult(null);
      setVerifyError(null);
    }
  }, [selectedScenarioId]);

  useEffect(() => {
    if (caseId) {
      form.setFieldsValue({ case_id: caseId });
    }
  }, [caseId, form]);

  const taskGroups = useMemo(
    () => groupTasks(loadedScenario?.tasks ?? []),
    [loadedScenario]
  );

  const evidenceColumns: ColumnsType<LoadedScenarioEvidence> = [
    {
      title: "Evidence ID",
      dataIndex: "evidence_id",
      key: "evidence_id",
      width: 150,
      render: (value: string) => <Tag color="blue">{value}</Tag>
    },
    {
      title: "Source Type",
      dataIndex: "source_type",
      key: "source_type",
      width: 160
    },
    {
      title: "Original Filename",
      dataIndex: "original_filename",
      key: "original_filename",
      width: 220,
      render: (value: string) => (
        <Typography.Text className="path-text">{value}</Typography.Text>
      )
    },
    {
      title: "SHA256",
      dataIndex: "sha256",
      key: "sha256",
      width: 190,
      render: (value: string) => (
        <Typography.Text copyable={{ text: value }} className="hash-text">
          {value}
        </Typography.Text>
      )
    },
    {
      title: "Stored Rel Path",
      dataIndex: "stored_rel_path",
      key: "stored_rel_path",
      render: (value: string) => (
        <Typography.Text copyable className="path-text">
          {value}
        </Typography.Text>
      )
    }
  ];

  return (
    <section className="page-section" id="scenario-import">
      <div className="section-heading">
        <Typography.Title level={4}>{t("scenario.title")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("scenario.subtitle")}
        </Typography.Text>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={9}>
          <div className="panel scenario-control-panel">
            <div className="panel-heading">
              <Typography.Title level={5}>
                {t("scenario.builtIn")}
              </Typography.Title>
              <Button
                icon={<ReloadOutlined />}
                onClick={loadScenarioList}
                loading={scenarioLoading}
              >
                {t("scenario.refresh")}
              </Button>
            </div>

            {scenarioLoading ? (
              <Skeleton active paragraph={{ rows: 4 }} />
            ) : scenarioError ? (
              <Alert
                type="error"
                showIcon
                message={t("scenario.listFailed")}
                description={scenarioError}
              />
            ) : scenarios.length === 0 ? (
              <Empty description={t("scenario.none")} />
            ) : (
              <List
                className="scenario-list"
                dataSource={scenarios}
                renderItem={(scenario) => (
                  <List.Item
                    className={
                      scenario.id === selectedScenarioId
                        ? "scenario-list-item selected"
                        : "scenario-list-item"
                    }
                    actions={[
                      <Button
                        key="select"
                        size="small"
                        type={
                          scenario.id === selectedScenarioId
                            ? "primary"
                            : "default"
                        }
                        onClick={() => setSelectedScenarioId(scenario.id)}
                      >
                        {t("scenario.select")}
                      </Button>
                    ]}
                  >
                    <List.Item.Meta
                      avatar={<DatabaseOutlined className="scenario-icon" />}
                      title={
                        <Space wrap>
                          <Typography.Text strong>{scenario.id}</Typography.Text>
                          <Tag>{scenario.file_count} files</Tag>
                        </Space>
                      }
                      description={
                        <Space direction="vertical" size={4}>
                          <Typography.Text type="secondary">
                            {scenario.description || t("scenario.noSummary")}
                          </Typography.Text>
                          <Typography.Text copyable className="path-text">
                            {scenario.path}
                          </Typography.Text>
                        </Space>
                      }
                    />
                  </List.Item>
                )}
              />
            )}

            <Form
              form={form}
              layout="vertical"
              initialValues={defaultFormValues}
              onFinish={submitLoad}
              className="scenario-load-form"
            >
              <Form.Item
                label="case_id"
                name="case_id"
              >
                <Input placeholder="CASE-20260624-demo" />
              </Form.Item>
              <Form.Item
                label="case_name"
                name="case_name"
              >
                <Input placeholder="Multi-Hop Trace Demo" />
              </Form.Item>
              <Form.Item
                label="customer_name"
                name="customer_name"
              >
                <Input placeholder="Synthetic Lab" />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                icon={<ImportOutlined />}
                loading={loadingResult}
                disabled={!selectedScenario}
                block
              >
                {t("scenario.load")}
              </Button>
            </Form>

            <ScenarioValidationPanel
              detail={scenarioDetail}
              loading={detailLoading}
              error={detailError}
              verifyResult={verifyResult}
              verifyLoading={verifyLoading}
              verifyError={verifyError}
              onVerify={runGoldenVerify}
            />
          </div>
        </Col>

        <Col xs={24} xl={15}>
          <ScenarioResult
            scenario={loadedScenario}
            loading={loadingResult}
            error={loadError}
            taskGroups={taskGroups}
            evidenceColumns={evidenceColumns}
          />
        </Col>
      </Row>
    </section>
  );
}

interface ScenarioResultProps {
  scenario: LoadedScenario | null;
  loading: boolean;
  error: string | null;
  taskGroups: Record<string, LoadedScenarioTask[]>;
  evidenceColumns: ColumnsType<LoadedScenarioEvidence>;
}

interface ScenarioValidationPanelProps {
  detail: ScenarioDetailResponse | null;
  loading: boolean;
  error: string | null;
  verifyResult: ScenarioVerifyResponse | null;
  verifyLoading: boolean;
  verifyError: string | null;
  onVerify: () => void;
}

function ScenarioValidationPanel({
  detail,
  loading,
  error,
  verifyResult,
  verifyLoading,
  verifyError,
  onVerify
}: ScenarioValidationPanelProps) {
  const { t } = useI18n();

  if (loading) {
    return (
      <div className="scenario-validation-panel">
        <Skeleton active paragraph={{ rows: 4 }} />
      </div>
    );
  }

  if (error) {
    return (
      <Alert
        type="warning"
        showIcon
        message={t("scenario.detailFailed")}
        description={error}
        className="scenario-validation-panel"
      />
    );
  }

  if (!detail) {
    return (
      <div className="scenario-validation-panel">
        <Empty description={t("scenario.detailEmpty")} />
      </div>
    );
  }

  const hasAmbiguousBlocker =
    detail.golden_summary.expected_result === "ambiguous_blocker";
  const hasComplexCrossTypeBlocker =
    detail.golden_summary.expected_result === "complex_cross_type_blocker";
  const visibleFiles = detail.files.slice(0, 6);

  return (
    <div className="scenario-validation-panel">
      <Space direction="vertical" size={12} className="full-width">
        <div className="panel-heading compact-heading">
          <Typography.Title level={5}>Golden Verification</Typography.Title>
          <Space wrap>
            <Tag color={detail.has_topology ? "green" : "default"}>
              topology.json
            </Tag>
            <Tag color={detail.has_golden_assertions ? "green" : "default"}>
              golden_assertions.json
            </Tag>
          </Space>
        </div>

        <Typography.Text type="secondary">
          {t("scenario.validationBoundary")}
        </Typography.Text>

        {hasAmbiguousBlocker && (
          <Alert
            type="success"
            showIcon
            message="ambiguous_downstream_hosts = PASS"
            description={t("scenario.ambiguousDescription")}
          />
        )}

        {hasComplexCrossTypeBlocker && (
          <Alert
            type="info"
            showIcon
            message="complex_cross_type_blocker synthetic lab"
            description={t("scenario.complexDescription")}
          />
        )}

        <Descriptions bordered column={1} size="small" className="path-table">
          <Descriptions.Item label="Scenario">
            <Typography.Text copyable>{detail.id}</Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Topology">
            <Typography.Text copyable className="path-text">
              {detail.topology_rel_path || "not present"}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Golden">
            <Typography.Text copyable className="path-text">
              {detail.golden_rel_path || "not present"}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Expected">
            <Space wrap>
              <Tag>{detail.golden_summary.expected_result || "metadata-only"}</Tag>
              {detail.golden_summary.nat_preview_expected_match_count !==
                undefined && (
                <Tag>
                  match_count{" "}
                  {detail.golden_summary.nat_preview_expected_match_count}
                </Tag>
              )}
              {detail.golden_summary.web_log_analysis
                ?.expected_hypothesis_types?.map((hypothesisType) => (
                  <Tag key={`web-${hypothesisType}`} color="purple">
                    web/auth {hypothesisType}
                  </Tag>
                ))}
              {detail.golden_summary.linux_triage_analysis
                ?.expected_hypothesis_types?.map((hypothesisType) => (
                  <Tag key={`linux-${hypothesisType}`} color="cyan">
                    Linux triage {hypothesisType}
                  </Tag>
                ))}
            </Space>
          </Descriptions.Item>
        </Descriptions>

        <List<ScenarioFileEntry>
          size="small"
          dataSource={visibleFiles}
          header={
            <Space wrap>
              <Typography.Text strong>File Inventory</Typography.Text>
              <Tag>{detail.file_count} files</Tag>
            </Space>
          }
          renderItem={(file) => (
            <List.Item>
              <Space direction="vertical" size={2} className="full-width">
                <Typography.Text strong>{file.name}</Typography.Text>
                <Typography.Text copyable className="path-text">
                  {file.rel_path}
                </Typography.Text>
              </Space>
            </List.Item>
          )}
        />

        <Button
          type="primary"
          onClick={onVerify}
          loading={verifyLoading}
          disabled={!detail.has_golden_assertions}
          block
        >
          {t("scenario.verify")}
        </Button>

        {verifyError && (
          <Alert
            type="error"
            showIcon
            message={t("scenario.verifyFailed")}
            description={verifyError}
          />
        )}

        {verifyResult && (
          <div className="verify-result">
            <Descriptions bordered column={1} size="small" className="path-table">
              <Descriptions.Item label="Status">
                <Tag color={verifyStatusColor[verifyResult.status] ?? "default"}>
                  {verifyResult.status}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Verification Case">
                <Typography.Text copyable>{verifyResult.case_id}</Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label="Cleanup">
                <Space wrap>
                  <Tag color={verifyResult.cleanup_completed ? "green" : "gold"}>
                    cleanup {String(verifyResult.cleanup_completed)}
                  </Tag>
                  <Tag>
                    retained {String(verifyResult.verification_case_retained)}
                  </Tag>
                </Space>
              </Descriptions.Item>
              <Descriptions.Item label="NAT Trace">
                <Space wrap>
                  <Tag>matches {verifyResult.nat_preview_match_count}</Tag>
                  <Tag>
                    blocker_committed{" "}
                    {String(verifyResult.nat_commit_blocker_committed)}
                  </Tag>
                  <Tag>
                    no_confirmed_edge{" "}
                    {String(verifyResult.no_confirmed_downstream_host_edge)}
                  </Tag>
                </Space>
              </Descriptions.Item>
            </Descriptions>
            <pre className="markdown-preview">
              {verifyResult.evidence_lines.join("\n")}
            </pre>
          </div>
        )}
      </Space>
    </div>
  );
}

function ScenarioResult({
  scenario,
  loading,
  error,
  taskGroups,
  evidenceColumns
}: ScenarioResultProps) {
  const { t } = useI18n();

  if (loading) {
    return (
      <div className="panel scenario-result-panel">
        <Skeleton active paragraph={{ rows: 12 }} />
      </div>
    );
  }

  if (error) {
    return (
      <Result
        status="warning"
        title={t("scenario.loadFailed")}
        subTitle={error}
        className="panel scenario-result-panel"
      />
    );
  }

  if (!scenario) {
    return (
      <div className="panel scenario-result-panel">
        <div className="empty-workspace">
          <Typography.Title level={5}>
            {t("scenario.resultEmptyTitle")}
          </Typography.Title>
          <Typography.Text type="secondary">
            {t("scenario.resultEmptyDescription")}
          </Typography.Text>
        </div>
      </div>
    );
  }

  return (
    <Space direction="vertical" size={16} className="scenario-result-stack">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>
            {t("scenario.summaryTitle")}
          </Typography.Title>
          <Tag color="green">{scenario.scenario_id}</Tag>
        </div>
        <Descriptions bordered column={1} size="small" className="path-table">
          <Descriptions.Item label="Case">
            <Space wrap>
              <Tag color="blue">{scenario.case.case_id}</Tag>
              <Typography.Text>{scenario.case.name}</Typography.Text>
              <Typography.Text type="secondary">
                {scenario.case.customer_name}
              </Typography.Text>
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label="Case Dir">
            <Typography.Text copyable className="path-text">
              {scenario.case.case_dir_abs}
            </Typography.Text>
          </Descriptions.Item>
          {Object.entries(scenario.summary).map(([key, value]) => (
            <Descriptions.Item
              key={key}
              label={summaryLabels[key as keyof LoadedScenario["summary"]]}
            >
              <Typography.Text copyable>{value}</Typography.Text>
            </Descriptions.Item>
          ))}
        </Descriptions>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Evidence Chain</Typography.Title>
          <Tag>{scenario.evidence.length} items</Tag>
        </div>
        <Table
          rowKey="evidence_id"
          size="small"
          columns={evidenceColumns}
          dataSource={scenario.evidence}
          pagination={false}
          scroll={{ x: 980 }}
        />
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>
            {t("scenario.taskGroups")}
          </Typography.Title>
          <Tag>blocked recovery</Tag>
        </div>
        <Row gutter={[12, 12]}>
          {Object.entries(taskGroups).map(([status, tasks]) => (
            <Col xs={24} lg={12} key={status}>
              <div className="task-group">
                <Space wrap className="task-group-heading">
                  <Tag color={taskStatusColor[status] ?? "default"}>
                    {status}
                  </Tag>
                  <Typography.Text type="secondary">
                    {tasks.length} tasks
                  </Typography.Text>
                </Space>
                <List
                  size="small"
                  dataSource={tasks}
                  renderItem={(task) => (
                    <List.Item>
                      <Space direction="vertical" size={4} className="full-width">
                        <Space wrap>
                          <Typography.Text strong>{task.task_id}</Typography.Text>
                          <Tag>priority {task.priority}</Tag>
                          <Tag>{task.related_evidence_id}</Tag>
                        </Space>
                        <Typography.Text>{task.title}</Typography.Text>
                        {task.blocker_reason && (
                          <Typography.Text type="warning" className="path-text">
                            blocker_reason: {task.blocker_reason}
                          </Typography.Text>
                        )}
                      </Space>
                    </List.Item>
                  )}
                />
              </div>
            </Col>
          ))}
        </Row>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>
            {t("scenario.graphTitle")}
          </Typography.Title>
          <Space wrap>
            <Tag>{scenario.graph.nodes.length} nodes</Tag>
            <Tag>{scenario.graph.edges.length} edges</Tag>
            <Tag color="blue">React Flow</Tag>
          </Space>
        </div>
        <InvestigationGraph
          nodes={scenario.graph.nodes}
          edges={scenario.graph.edges}
        />
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Progress Note Preview</Typography.Title>
          <Tag>Markdown</Tag>
        </div>
        <pre className="markdown-preview">{scenario.progress_note}</pre>
      </div>
    </Space>
  );
}

export default ScenarioImport;
