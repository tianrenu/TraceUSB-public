import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Col,
  Descriptions,
  Divider,
  Drawer,
  Empty,
  Form,
  Input,
  List,
  Row,
  Skeleton,
  Space,
  Table,
  Tag,
  Typography
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { LinkOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  getCase,
  getCaseCommands,
  getCaseEvidence,
  getEdgeTraceability,
  getCaseGraph,
  getCaseTasks,
  listCases,
  runPersistenceAnalysis,
  runTriageCorrelation,
  type CommandResult,
  type PersistenceAnalysisResponse,
  type LoadedScenarioCase,
  type LoadedScenarioEvidence,
  type LoadedScenarioGraph,
  type LoadedScenarioTask,
  type EdgeTraceabilityResponse,
  type TraceabilityFact,
  type TraceabilityHypothesis,
  type TriageCorrelationResponse
} from "../api/client";
import InvestigationGraph from "../components/InvestigationGraph";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

interface CaseGraphState {
  caseInfo: LoadedScenarioCase;
  graph: LoadedScenarioGraph;
  evidence: LoadedScenarioEvidence[];
  tasks: LoadedScenarioTask[];
  commands: CommandResult[];
}

function CaseGraph() {
  const { caseId, setCaseId } = useCaseContext();
  const { t } = useI18n();
  const [form] = Form.useForm<{ case_id: string }>();
  const [loading, setLoading] = useState(false);
  const [caseListLoading, setCaseListLoading] = useState(false);
  const [caseIds, setCaseIds] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState<CaseGraphState | null>(null);

  const loadCaseIds = async () => {
    setCaseListLoading(true);
    try {
      const payload = await listCases();
      setCaseIds(payload.cases.map((item) => item.case_id));
    } finally {
      setCaseListLoading(false);
    }
  };

  const loadCaseState = async (caseId: string) => {
    const normalizedCaseId = caseId.trim();
    if (!normalizedCaseId) {
      setError(t("graph.caseIdRequired"));
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [caseInfo, graph, evidence, tasks, commands] = await Promise.all([
        getCase(normalizedCaseId),
        getCaseGraph(normalizedCaseId),
        getCaseEvidence(normalizedCaseId),
        getCaseTasks(normalizedCaseId),
        getCaseCommands(normalizedCaseId)
      ]);
      setState({
        caseInfo,
        graph,
        evidence: evidence.evidence,
        tasks: tasks.tasks,
        commands: commands.commands
      });
      form.setFieldsValue({ case_id: normalizedCaseId });
      setCaseId(normalizedCaseId);
    } catch (currentError) {
      setState(null);
      setError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.requestFailed")
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCaseIds();
  }, []);

  useEffect(() => {
    form.setFieldsValue({ case_id: caseId });
    void loadCaseState(caseId);
  }, [caseId]);

  return (
    <section className="page-section" id="case-graph">
      <div className="section-heading">
        <Typography.Title level={4}>{t("graph.title")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("graph.subtitle")}
        </Typography.Text>
      </div>

      <div className="panel case-graph-control">
        <Form
          form={form}
          layout="inline"
          initialValues={{ case_id: caseId }}
          onFinish={(values) => loadCaseState(values.case_id)}
        >
          <Form.Item
            label="case_id"
            name="case_id"
            rules={[{ required: true, message: t("graph.caseIdRequired") }]}
          >
            <Input
              list="traceusb-case-ids"
              placeholder={caseId}
              className="case-id-input"
            />
          </Form.Item>
          <datalist id="traceusb-case-ids">
            {caseIds.map((caseId) => (
              <option value={caseId} key={caseId} />
            ))}
          </datalist>
          <Space wrap>
            <Button type="primary" htmlType="submit" loading={loading}>
              {t("graph.load")}
            </Button>
            <Button
              icon={<ReloadOutlined />}
              loading={caseListLoading}
              onClick={loadCaseIds}
            >
              {t("graph.refreshCases")}
            </Button>
          </Space>
        </Form>
      </div>

      {error && (
        <Alert
          type="warning"
          showIcon
          className="case-graph-alert"
          message={t("graph.loadFailed")}
          description={error}
        />
      )}

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 12 }} />
        </div>
      ) : state ? (
        <CaseGraphResult state={state} loadCaseState={loadCaseState} />
      ) : (
        <div className="panel">
          <Empty description={t("graph.empty")} />
        </div>
      )}
    </section>
  );
}

function CaseGraphResult({
  state,
  loadCaseState
}: {
  state: CaseGraphState;
  loadCaseState: (caseId: string) => Promise<void>;
}) {
  const { t } = useI18n();
  const [correlationPreview, setCorrelationPreview] =
    useState<TriageCorrelationResponse | null>(null);
  const [correlationLoading, setCorrelationLoading] = useState(false);
  const [correlationCommitLoading, setCorrelationCommitLoading] = useState(false);
  const [correlationError, setCorrelationError] = useState<string | null>(null);
  const [persistencePreview, setPersistencePreview] =
    useState<PersistenceAnalysisResponse | null>(null);
  const [persistenceLoading, setPersistenceLoading] = useState(false);
  const [persistenceCommitLoading, setPersistenceCommitLoading] = useState(false);
  const [persistenceError, setPersistenceError] = useState<string | null>(null);
  const [traceability, setTraceability] =
    useState<EdgeTraceabilityResponse | null>(null);
  const [traceabilityOpen, setTraceabilityOpen] = useState(false);
  const [traceabilityLoading, setTraceabilityLoading] = useState(false);
  const [traceabilityError, setTraceabilityError] = useState<string | null>(null);

  const taskGroups = state.tasks.reduce<Record<string, number>>((groups, task) => {
    groups[task.status] = (groups[task.status] ?? 0) + 1;
    return groups;
  }, {});

  const previewCorrelation = async () => {
    setCorrelationLoading(true);
    setCorrelationError(null);
    try {
      const result = await runTriageCorrelation(state.caseInfo.case_id, { commit: false });
      setCorrelationPreview(result);
    } catch (currentError) {
      setCorrelationError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.correlationRequestFailed")
      );
    } finally {
      setCorrelationLoading(false);
    }
  };

  const commitCorrelation = async () => {
    setCorrelationCommitLoading(true);
    setCorrelationError(null);
    try {
      const result = await runTriageCorrelation(state.caseInfo.case_id, { commit: true });
      setCorrelationPreview(result);
      await loadCaseState(state.caseInfo.case_id);
    } catch (currentError) {
      setCorrelationError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.correlationCommitFailed")
      );
    } finally {
      setCorrelationCommitLoading(false);
    }
  };

  const previewPersistence = async () => {
    setPersistenceLoading(true);
    setPersistenceError(null);
    try {
      const result = await runPersistenceAnalysis(state.caseInfo.case_id, { commit: false });
      setPersistencePreview(result);
    } catch (currentError) {
      setPersistenceError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.persistenceRequestFailed")
      );
    } finally {
      setPersistenceLoading(false);
    }
  };

  const commitPersistence = async () => {
    setPersistenceCommitLoading(true);
    setPersistenceError(null);
    try {
      const result = await runPersistenceAnalysis(state.caseInfo.case_id, { commit: true });
      setPersistencePreview(result);
      await loadCaseState(state.caseInfo.case_id);
    } catch (currentError) {
      setPersistenceError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.persistenceCommitFailed")
      );
    } finally {
      setPersistenceCommitLoading(false);
    }
  };

  const openEdgeTraceability = async (edgeId: string) => {
    setTraceabilityOpen(true);
    setTraceabilityLoading(true);
    setTraceabilityError(null);
    try {
      const result = await getEdgeTraceability(state.caseInfo.case_id, edgeId);
      setTraceability(result);
    } catch (currentError) {
      setTraceability(null);
      setTraceabilityError(
        currentError instanceof Error
          ? currentError.message
          : t("graph.traceabilityRequestFailed")
      );
    } finally {
      setTraceabilityLoading(false);
    }
  };

  return (
    <div className="case-graph-result">
      <Space direction="vertical" size={16} className="full-width">
      <Row gutter={[16, 16]}>
        <Col xs={24} xl={16}>
          <div className="panel">
            <div className="panel-heading">
              <Typography.Title level={5}>{t("graph.view")}</Typography.Title>
              <Space wrap>
                <Tag>{t("graph.nodes", { count: state.graph.nodes.length })}</Tag>
                <Tag>{t("graph.edges", { count: state.graph.edges.length })}</Tag>
                <Tag color="blue">{t("graph.persistedRead")}</Tag>
                <Button
                  size="small"
                  icon={<LinkOutlined />}
                  loading={correlationLoading}
                  onClick={() => void previewCorrelation()}
                >
                  {t("graph.runCorrelation")}
                </Button>
                <Button
                  size="small"
                  type="primary"
                  disabled={!correlationPreview || correlationPreview.matches.length === 0}
                  loading={correlationCommitLoading}
                  onClick={() => void commitCorrelation()}
                >
                  {t("graph.commitCorrelation")}
                </Button>
                <Button
                  size="small"
                  icon={<LinkOutlined />}
                  loading={persistenceLoading}
                  onClick={() => void previewPersistence()}
                >
                  {t("graph.runPersistence")}
                </Button>
                <Button
                  size="small"
                  type="primary"
                  disabled={!persistencePreview || persistencePreview.matches.length === 0}
                  loading={persistenceCommitLoading}
                  onClick={() => void commitPersistence()}
                >
                  {t("graph.commitPersistence")}
                </Button>
              </Space>
            </div>
            <InvestigationGraph
              nodes={state.graph.nodes}
              edges={state.graph.edges}
              onEdgeTraceability={(edgeId) => void openEdgeTraceability(edgeId)}
            />
          </div>
        </Col>
        <Col xs={24} xl={8}>
          <div className="panel case-graph-side-panel">
            <Typography.Title level={5}>{t("graph.caseStatus")}</Typography.Title>
            <Descriptions column={1} size="small" className="path-table">
              <Descriptions.Item label="Case ID">
                <Typography.Text copyable>{state.caseInfo.case_id}</Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label="Case Name">
                {state.caseInfo.name}
              </Descriptions.Item>
              <Descriptions.Item label="Customer">
                {state.caseInfo.customer_name || "-"}
              </Descriptions.Item>
              <Descriptions.Item label="Case Dir">
                <Typography.Text copyable className="path-text">
                  {state.caseInfo.case_dir_abs}
                </Typography.Text>
              </Descriptions.Item>
            </Descriptions>

            <div className="case-graph-summary-block">
              <Typography.Text strong>{t("graph.taskStatus")}</Typography.Text>
              <Space wrap>
                {Object.entries(taskGroups).map(([status, count]) => (
                  <Tag key={status}>{status}: {count}</Tag>
                ))}
              </Space>
            </div>

            <div className="case-graph-summary-block">
              <Typography.Text strong>{t("graph.commandChain")}</Typography.Text>
              <Typography.Paragraph type="secondary">
                {t("graph.commandsPersisted", { count: state.commands.length })}
              </Typography.Paragraph>
            </div>
          </div>
        </Col>
      </Row>

      {correlationError && (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message={t("graph.correlationFailed")}
          description={correlationError}
        />
      )}

      {correlationPreview && (
        <div className="panel">
          <div className="panel-heading">
            <Typography.Title level={5}>
              {t("graph.correlationPreview")}
            </Typography.Title>
            <Space wrap>
              <Tag color={correlationPreview.committed ? "green" : "blue"}>
                {correlationPreview.committed ? "committed" : "preview"}
              </Tag>
              <Tag>
                {t("graph.matches", { count: correlationPreview.matches.length })}
              </Tag>
              <Tag>
                {t("graph.blockers", { count: correlationPreview.blockers.length })}
              </Tag>
              {correlationPreview.audit_id && (
                <Tag color="green">{correlationPreview.audit_id}</Tag>
              )}
            </Space>
          </div>
          <List
            size="small"
            dataSource={correlationPreview.matches}
            locale={{ emptyText: t("graph.correlationEmpty") }}
            renderItem={(match) => (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color={match.confidence === "high" ? "green" : "orange"}>
                      {match.confidence}
                    </Tag>
                    <Typography.Text strong>
                      {match.hostname || match.host_ip} -&gt; {match.remote_ip}:{match.remote_port}
                    </Typography.Text>
                    <Tag color="magenta">{match.process_name || match.process_id}</Tag>
                  </Space>
                  <Space wrap>
                    {match.supporting_evidence_ids.map((evidenceId) => (
                      <Tag color="blue" key={evidenceId}>
                        {evidenceId}
                      </Tag>
                    ))}
                  </Space>
                </Space>
              </List.Item>
            )}
          />
          {correlationPreview.blockers.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={t("graph.correlationBlockers")}
              description={correlationPreview.blockers
                .map((item) => item.message)
                .join("; ")}
              className="workbench-alert"
            />
          )}
        </div>
      )}

      {persistenceError && (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message={t("graph.persistenceFailed")}
          description={persistenceError}
        />
      )}

      {persistencePreview && (
        <div className="panel">
          <div className="panel-heading">
            <Typography.Title level={5}>
              {t("graph.persistencePreview")}
            </Typography.Title>
            <Space wrap>
              <Tag color={persistencePreview.committed ? "green" : "blue"}>
                {persistencePreview.committed ? "committed" : "preview"}
              </Tag>
              <Tag>
                {t("graph.confirmedMatchesCount", {
                  count: persistencePreview.matches.length
                })}
              </Tag>
              <Tag>
                {t("graph.hypothesesCount", {
                  count: persistencePreview.hypotheses.length
                })}
              </Tag>
              <Tag>
                {t("graph.blockersCount", {
                  count: persistencePreview.blockers.length
                })}
              </Tag>
              {persistencePreview.audit_id && (
                <Tag color="green">{persistencePreview.audit_id}</Tag>
              )}
            </Space>
          </div>

          <Typography.Title level={5}>{t("graph.confirmedMatches")}</Typography.Title>
          <List
            size="small"
            dataSource={persistencePreview.matches}
            locale={{ emptyText: t("graph.confirmedMatchesEmpty") }}
            renderItem={(match) => (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color="green">{match.confidence}</Tag>
                    <Tag>{match.kind}</Tag>
                    <Typography.Text strong>{match.name}</Typography.Text>
                    <Tag color="magenta">{match.matched_value}</Tag>
                  </Space>
                  <Typography.Text className="command-text-block">
                    {match.command}
                  </Typography.Text>
                  <Space wrap>
                    <Typography.Text strong>Evidence ID</Typography.Text>
                    <Tag color="blue">{match.evidence_id}</Tag>
                    <Tag>{match.graph_edge_id}</Tag>
                  </Space>
                </Space>
              </List.Item>
            )}
          />

          <Typography.Title level={5}>{t("graph.hypotheses")}</Typography.Title>
          <List
            size="small"
            dataSource={persistencePreview.hypotheses}
            locale={{ emptyText: t("graph.hypothesesEmpty") }}
            renderItem={(hypothesis) => (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color="gold">{hypothesis.severity}</Tag>
                    <Tag>{hypothesis.type}</Tag>
                    {hypothesis.evidence_refs.map((evidenceId) => (
                      <Tag color="blue" key={evidenceId}>
                        {evidenceId}
                      </Tag>
                    ))}
                  </Space>
                  <Typography.Text>{hypothesis.message}</Typography.Text>
                </Space>
              </List.Item>
            )}
          />

          <Typography.Title level={5}>{t("graph.blockersTitle")}</Typography.Title>
          <List
            size="small"
            dataSource={persistencePreview.blockers}
            locale={{ emptyText: t("graph.blockersEmpty") }}
            renderItem={(blocker) => (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color={blocker.severity === "info" ? "blue" : "orange"}>
                      {blocker.type}
                    </Tag>
                    {blocker.evidence_refs.map((evidenceId) => (
                      <Tag color="blue" key={evidenceId}>
                        {evidenceId}
                      </Tag>
                    ))}
                  </Space>
                  <Typography.Text>{blocker.message}</Typography.Text>
                </Space>
              </List.Item>
            )}
          />
        </div>
      )}

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>{t("graph.evidenceSnapshot")}</Typography.Title>
          <Tag>{t("graph.items", { count: state.evidence.length })}</Tag>
        </div>
        <div
          className="case-graph-table-scroll"
          role="region"
          aria-label={t("graph.evidenceTableScrollLabel")}
          tabIndex={0}
        >
          <Table
            rowKey="evidence_id"
            size="small"
            columns={evidenceColumns}
            dataSource={state.evidence}
            pagination={{ pageSize: 5 }}
            scroll={{ x: 760 }}
          />
        </div>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>{t("graph.commandHistory")}</Typography.Title>
          <Tag>{t("graph.commands", { count: state.commands.length })}</Tag>
        </div>
        {state.commands.length > 0 ? (
          <List
            size="small"
            dataSource={state.commands}
            renderItem={(command) => (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color={command.exit_code === 0 ? "green" : "red"}>
                      exit {command.exit_code}
                    </Tag>
                    <Typography.Text strong>{command.command_id}</Typography.Text>
                    <Tag color="blue">{command.evidence_id}</Tag>
                  </Space>
                  <Typography.Text className="command-text-block">
                    {command.command_text}
                  </Typography.Text>
                  <Typography.Text copyable className="path-text">
                    {command.stdout_rel_path}
                  </Typography.Text>
                </Space>
              </List.Item>
            )}
          />
        ) : (
          <Empty description={t("graph.commandEmpty")} />
        )}
      </div>

      <Drawer
        title={t("graph.traceabilityDrawer")}
        width={720}
        open={traceabilityOpen}
        onClose={() => setTraceabilityOpen(false)}
      >
        {traceabilityLoading ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : traceabilityError ? (
          <Alert
            type="warning"
            showIcon
            message={t("graph.traceabilityFailed")}
            description={traceabilityError}
          />
        ) : traceability ? (
          <TraceabilityDrawerContent traceability={traceability} />
        ) : (
          <Empty description={t("graph.traceabilityEmpty")} />
        )}
      </Drawer>
      </Space>
    </div>
  );
}

function TraceabilityDrawerContent({
  traceability
}: {
  traceability: EdgeTraceabilityResponse;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="Anchor">
          <Typography.Text copyable className="path-text">
            {traceability.anchor.id}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Edge Type">
          {traceability.edge.edge_type}
        </Descriptions.Item>
        <Descriptions.Item label="Source">
          {nodeLabel(traceability.source_node, traceability.edge.source_node_id)}
        </Descriptions.Item>
        <Descriptions.Item label="Target">
          {nodeLabel(traceability.target_node, traceability.edge.target_node_id)}
        </Descriptions.Item>
      </Descriptions>

      <TraceabilityEvidenceList evidence={traceability.supporting_evidence} />
      <TraceabilityFactList
        title={t("evidenceSearch.confirmedFacts")}
        items={traceability.confirmed_facts}
        color="green"
      />
      <TraceabilityFactList
        title={t("graph.hypotheses")}
        items={traceability.hypotheses}
        color="gold"
      />

      <Divider />
      <Typography.Title level={5}>{t("graph.relatedCommands")}</Typography.Title>
      <List
        size="small"
        dataSource={traceability.related_commands}
        locale={{ emptyText: t("graph.relatedCommandsEmpty") }}
        renderItem={(command) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag>{command.command_id}</Tag>
                <Tag color="blue">{command.evidence_id}</Tag>
                <Tag color={command.exit_code === 0 ? "green" : "red"}>
                  exit {command.exit_code}
                </Tag>
              </Space>
              <Typography.Text className="command-text-block">
                {command.command_text}
              </Typography.Text>
              <Typography.Text copyable className="path-text">
                {command.stdout_rel_path}
              </Typography.Text>
            </Space>
          </List.Item>
        )}
      />

      <Typography.Title level={5}>{t("graph.relatedTasks")}</Typography.Title>
      <List
        size="small"
        dataSource={traceability.related_tasks}
        locale={{ emptyText: t("graph.relatedTasksEmpty") }}
        renderItem={(task) => (
          <List.Item>
            <Space wrap>
              <Tag>{task.task_id}</Tag>
              <Tag>{task.status}</Tag>
              <Typography.Text>{task.title}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />

      <Typography.Title level={5}>{t("graph.auditEvents")}</Typography.Title>
      <List
        size="small"
        dataSource={traceability.audit_events}
        locale={{ emptyText: t("graph.auditEventsEmpty") }}
        renderItem={(event) => (
          <List.Item>
            <Space wrap>
              <Tag>{event.action_type}</Tag>
              <Typography.Text copyable>{event.audit_id}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />

      <Typography.Title level={5}>{t("graph.deterministicExplanation")}</Typography.Title>
      <Typography.Paragraph>
        {traceability.deterministic_explanation}
      </Typography.Paragraph>
    </Space>
  );
}

function TraceabilityEvidenceList({
  evidence
}: {
  evidence: LoadedScenarioEvidence[];
}) {
  const { t } = useI18n();
  return (
    <div>
      <Typography.Title level={5}>Evidence ID</Typography.Title>
      <List
        size="small"
        dataSource={evidence}
        locale={{ emptyText: t("graph.supportingEvidenceEmpty") }}
        renderItem={(item) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag color="blue">{item.evidence_id}</Tag>
                <Tag>{item.source_type}</Tag>
              </Space>
              <Typography.Text className="path-text">{item.original_filename}</Typography.Text>
              <Typography.Text copyable className="path-text">
                {item.stored_rel_path}
              </Typography.Text>
              <Typography.Text copyable className="path-text">
                {item.stored_abs_path}
              </Typography.Text>
              <Typography.Text copyable className="path-text">
                SHA256 {item.sha256}
              </Typography.Text>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function TraceabilityFactList({
  title,
  items,
  color
}: {
  title: string;
  items: Array<TraceabilityFact | TraceabilityHypothesis>;
  color: string;
}) {
  const { t } = useI18n();
  return (
    <div>
      <Typography.Title level={5}>{title}</Typography.Title>
      <List
        size="small"
        dataSource={items}
        locale={{ emptyText: t("graph.factListEmpty", { title }) }}
        renderItem={(item) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag color={color}>{item.type}</Tag>
                {item.evidence_ids.map((evidenceId) => (
                  <Tag color="blue" key={evidenceId}>
                    {evidenceId}
                  </Tag>
                ))}
              </Space>
              <Typography.Text>{item.title}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function nodeLabel(
  node: EdgeTraceabilityResponse["source_node"],
  fallback: string
): string {
  return typeof node.label === "string" && node.label ? node.label : fallback;
}

const evidenceColumns: ColumnsType<LoadedScenarioEvidence> = [
  {
    title: "Evidence ID",
    dataIndex: "evidence_id",
    key: "evidence_id",
    width: 160,
    render: (value: string) => <Tag color="blue">{value}</Tag>
  },
  {
    title: "Source Type",
    dataIndex: "source_type",
    key: "source_type",
    width: 150
  },
  {
    title: "Filename",
    dataIndex: "original_filename",
    key: "original_filename",
    width: 220,
    render: (value: string) => (
      <Typography.Text className="path-text">{value}</Typography.Text>
    )
  },
  {
    title: "Stored Rel Path",
    dataIndex: "stored_rel_path",
    key: "stored_rel_path",
    render: (value: string) => (
      <Typography.Text copyable className="path-text">{value}</Typography.Text>
    )
  }
];

export default CaseGraph;
