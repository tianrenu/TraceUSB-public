import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Row,
  Select,
  Skeleton,
  Space,
  Statistic,
  Tag,
  Typography,
  message
} from "antd";
import {
  BranchesOutlined,
  CodeOutlined,
  FileDoneOutlined,
  FlagOutlined,
  ReloadOutlined
} from "@ant-design/icons";
import {
  createTask,
  getCaseTimeline,
  getCaseStatus,
  listCases,
  transitionTask,
  updateTaskMetadata,
  type CaseTimelineEvent,
  type CaseTimelineResponse,
  type CaseStatusResponse,
  type LoadedScenarioTask
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

const statusTagColor: Record<string, string> = {
  ready: "blue",
  in_progress: "processing",
  waiting_customer: "orange",
  waiting_authorization: "gold",
  blocked: "red",
  completed: "green",
  excluded: "default",
  failed: "red",
  other: "default"
};

const blockerStatuses = new Set(["waiting_customer", "waiting_authorization", "blocked"]);
const timelineKindColors: Record<string, string> = {
  evidence: "blue",
  command: "purple",
  audit: "gold"
};

const transitionOptions: Record<string, string[]> = {
  ready: ["in_progress", "blocked", "waiting_customer", "waiting_authorization", "excluded"],
  in_progress: ["completed", "failed", "blocked", "waiting_customer", "waiting_authorization"],
  waiting_customer: ["ready", "in_progress", "excluded"],
  waiting_authorization: ["ready", "in_progress", "excluded"],
  blocked: ["ready", "in_progress", "excluded"],
  failed: ["ready", "in_progress"],
  completed: [],
  excluded: [],
  other: ["ready", "in_progress"]
};

function Dashboard() {
  const { t } = useI18n();
  const { caseId, setCaseId } = useCaseContext();
  const [caseIds, setCaseIds] = useState<string[]>([]);
  const [inputCaseId, setInputCaseId] = useState(caseId);
  const [status, setStatus] = useState<CaseStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [caseListLoading, setCaseListLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestVersion = useRef(0);

  const refreshCaseList = async () => {
    setCaseListLoading(true);
    try {
      const payload = await listCases();
      setCaseIds(payload.cases.map((item) => item.case_id));
    } finally {
      setCaseListLoading(false);
    }
  };

  const loadStatus = async (nextCaseId = caseId) => {
    const normalizedCaseId = nextCaseId.trim();
    if (!normalizedCaseId) {
      setError(t("dashboard.caseRequired"));
      return;
    }

    const currentRequestVersion = requestVersion.current + 1;
    requestVersion.current = currentRequestVersion;
    setLoading(true);
    setError(null);
    try {
      const payload = await getCaseStatus(normalizedCaseId);
      if (requestVersion.current === currentRequestVersion) {
        setStatus(payload);
        setInputCaseId(normalizedCaseId);
        setCaseId(normalizedCaseId);
      }
    } catch (currentError) {
      if (requestVersion.current === currentRequestVersion) {
        setStatus(null);
        setError(
          currentError instanceof Error
            ? currentError.message
            : "case status request failed"
        );
      }
    } finally {
      if (requestVersion.current === currentRequestVersion) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    setInputCaseId(caseId);
    void loadStatus(caseId);
  }, [caseId]);

  useEffect(() => {
    void refreshCaseList();
  }, []);

  return (
    <section className="page-section" id="dashboard">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>{t("dashboard.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("dashboard.subtitle")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Input
            list="dashboard-case-ids"
            value={inputCaseId}
            onChange={(event) => setInputCaseId(event.target.value)}
            onPressEnter={() => void loadStatus(inputCaseId)}
            className="case-id-input"
          />
          <datalist id="dashboard-case-ids">
            {caseIds.map((item) => (
              <option value={item} key={item} />
            ))}
          </datalist>
          <Button
            icon={<ReloadOutlined />}
            loading={loading || caseListLoading}
            onClick={() => {
              void refreshCaseList();
              void loadStatus(inputCaseId);
            }}
          >
            {t("dashboard.refresh")}
          </Button>
        </Space>
      </div>

      <Alert
        type="info"
        showIcon
        message="Initial Full-Access Prototype"
        description={t("dashboard.boundary")}
        className="workbench-alert"
      />

      {error && (
        <Alert
          type="warning"
          showIcon
          message={t("dashboard.loadFailed")}
          description={error}
          className="workbench-alert"
        />
      )}

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 10 }} />
        </div>
      ) : status ? (
        <CaseStatusDashboard
          status={status}
          caseId={status.case.case_id}
          onChanged={() => void loadStatus(status.case.case_id)}
        />
      ) : (
        <div className="panel">
          <Empty description={t("dashboard.empty")} />
        </div>
      )}
    </section>
  );
}

function CaseStatusDashboard({
  status,
  caseId,
  onChanged
}: {
  status: CaseStatusResponse;
  caseId: string;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const counts = status.summary_counts;
  const [timeline, setTimeline] = useState<CaseTimelineResponse | null>(null);
  const [timelineSourceTypes, setTimelineSourceTypes] = useState<string[]>([
    "evidence",
    "command",
    "audit"
  ]);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const timelineRequest = useRef(0);
  const timelineMountedRef = useRef(true);
  const overviewItems = [
    {
      title: "Evidence",
      value: counts.evidence,
      suffix: t("dashboard.count.evidence"),
      icon: <FileDoneOutlined />,
      note: t("dashboard.note.evidence")
    },
    {
      title: "Tasks",
      value: counts.tasks,
      suffix: t("dashboard.count.tasks"),
      icon: <BranchesOutlined />,
      note: t("dashboard.note.tasks")
    },
    {
      title: "Commands",
      value: counts.commands,
      suffix: t("dashboard.count.commands"),
      icon: <CodeOutlined />,
      note: t("dashboard.note.commands")
    },
    {
      title: "IOC",
      value: counts.ioc,
      suffix: t("dashboard.count.ioc"),
      icon: <FlagOutlined />,
      note: t("dashboard.note.ioc")
    }
  ];

  const loadTimeline = async () => {
    const currentRequest = timelineRequest.current + 1;
    timelineRequest.current = currentRequest;
    setTimelineLoading(true);
    setTimelineError(null);
    try {
      const payload = await getCaseTimeline(caseId, timelineSourceTypes);
      if (timelineMountedRef.current && timelineRequest.current === currentRequest) {
        setTimeline(payload);
      }
    } catch (currentError) {
      if (timelineMountedRef.current && timelineRequest.current === currentRequest) {
        setTimeline(null);
        setTimelineError(
          currentError instanceof Error
            ? currentError.message
            : "timeline request failed"
        );
      }
    } finally {
      if (timelineMountedRef.current && timelineRequest.current === currentRequest) {
        setTimelineLoading(false);
      }
    }
  };

  useEffect(() => {
    timelineMountedRef.current = true;
    return () => {
      timelineMountedRef.current = false;
      timelineRequest.current += 1;
    };
  }, []);

  useEffect(() => {
    void loadTimeline();
  }, [caseId, timelineSourceTypes]);

  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{status.case.case_id}</Tag>
            <Tag>{status.case.status}</Tag>
            <Tag>{counts.graph_nodes} Graph Nodes</Tag>
            <Tag>{counts.graph_edges} Graph Edges</Tag>
            <Tag color={counts.blockers > 0 ? "orange" : "green"}>
              {counts.blockers} blockers
            </Tag>
          </Space>
          <Typography.Title level={5}>{status.case.name}</Typography.Title>
          <Typography.Text type="secondary">
            {status.case.customer_name || t("dashboard.customerMissing")} ·{" "}
            {status.case.case_dir_abs}
          </Typography.Text>
        </Space>
      </div>

      <Row gutter={[16, 16]} className="overview-grid">
        {overviewItems.map((item) => (
          <Col xs={24} sm={12} xl={6} key={item.title}>
            <div className="metric-card">
              <div className="metric-icon">{item.icon}</div>
              <Statistic
                title={item.title}
                value={item.value}
                suffix={item.suffix}
              />
              <Typography.Text type="secondary">{item.note}</Typography.Text>
            </div>
          </Col>
        ))}
      </Row>

      <TimelinePanel
        timeline={timeline}
        timelineLoading={timelineLoading}
        timelineError={timelineError}
        sourceTypes={timelineSourceTypes}
        onSourceTypesChanged={setTimelineSourceTypes}
        onRefresh={() => void loadTimeline()}
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={10}>
          <div className="panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Top Recommended Tasks</Typography.Title>
              <Badge status="processing" text={`${status.top_recommended_tasks.length} ready`} />
            </div>
            <TaskList
              tasks={status.top_recommended_tasks}
              emptyText={t("dashboard.readyEmpty")}
              caseId={caseId}
              onChanged={onChanged}
            />
          </div>
        </Col>
        <Col xs={24} xl={14}>
          <div className="panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Blockers</Typography.Title>
              <Badge
                status={status.blockers.length > 0 ? "warning" : "success"}
                text={`${status.blockers.length} blockers`}
              />
            </div>
            <List
              size="small"
              dataSource={status.blockers}
              locale={{ emptyText: t("dashboard.blockerEmpty") }}
              renderItem={(blocker) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="orange">{blocker.severity}</Tag>
                      {blocker.task_id && <Typography.Text strong>{blocker.task_id}</Typography.Text>}
                    </Space>
                    <Typography.Text>{blocker.message}</Typography.Text>
                    {blocker.evidence_ids.length > 0 && (
                      <Space wrap>
                        {blocker.evidence_ids.map((evidenceId) => (
                          <Tag color="blue" key={evidenceId}>
                            {evidenceId}
                          </Tag>
                        ))}
                      </Space>
                    )}
                  </Space>
                </List.Item>
              )}
            />
          </div>
        </Col>
      </Row>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Task Board</Typography.Title>
          <CreateTaskButton caseId={caseId} onChanged={onChanged} />
        </div>
        <Row gutter={[12, 12]}>
          {status.task_groups.map((group) => (
            <Col xs={24} md={12} xl={6} key={group.status}>
              <div className="task-group">
                <div className="task-group-heading">
                  <Space wrap>
                    <Tag color={statusTagColor[group.status] ?? "default"}>
                      {group.label}
                    </Tag>
                    <Typography.Text type="secondary">{group.count}</Typography.Text>
                  </Space>
                </div>
                <TaskList
                  tasks={group.tasks}
                  emptyText={t("dashboard.taskEmpty")}
                  compact
                  caseId={caseId}
                  onChanged={onChanged}
                />
              </div>
            </Col>
          ))}
        </Row>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>
          <div className="panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Recent Evidence</Typography.Title>
              <Tag>{status.recent_evidence.length}</Tag>
            </div>
            <List
              size="small"
              dataSource={status.recent_evidence}
              locale={{ emptyText: t("dashboard.evidenceEmpty") }}
              renderItem={(item) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="blue">{item.evidence_id}</Tag>
                      <Tag>{item.source_type}</Tag>
                    </Space>
                    <Typography.Text className="path-text">
                      {item.stored_rel_path}
                    </Typography.Text>
                  </Space>
                </List.Item>
              )}
            />
          </div>
        </Col>
        <Col xs={24} xl={12}>
          <div className="panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Recent Commands</Typography.Title>
              <Tag>{status.recent_commands.length}</Tag>
            </div>
            <List
              size="small"
              dataSource={status.recent_commands}
              locale={{ emptyText: t("dashboard.commandEmpty") }}
              renderItem={(item) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color={item.exit_code === 0 ? "green" : "red"}>
                        exit {item.exit_code ?? "-"}
                      </Tag>
                      <Typography.Text strong>{item.command_id}</Typography.Text>
                      {item.evidence_id && <Tag color="blue">{item.evidence_id}</Tag>}
                    </Space>
                    <Typography.Text className="command-text-block">
                      {item.command_text}
                    </Typography.Text>
                  </Space>
                </List.Item>
              )}
            />
          </div>
        </Col>
      </Row>
    </Space>
  );
}

function TimelinePanel({
  timeline,
  timelineLoading,
  timelineError,
  sourceTypes,
  onSourceTypesChanged,
  onRefresh
}: {
  timeline: CaseTimelineResponse | null;
  timelineLoading: boolean;
  timelineError: string | null;
  sourceTypes: string[];
  onSourceTypesChanged: (value: string[]) => void;
  onRefresh: () => void;
}) {
  const { t } = useI18n();
  const events = timeline?.events ?? [];

  return (
    <div className="panel">
      <div className="panel-heading">
        <Space direction="vertical" size={2}>
          <Typography.Title level={5}>Investigation Timeline</Typography.Title>
          <Typography.Text type="secondary">
            {t("dashboard.timelineDescription")}
          </Typography.Text>
        </Space>
        <Space wrap>
          <Select
            mode="multiple"
            allowClear
            value={sourceTypes}
            onChange={(value) => onSourceTypesChanged(value.length > 0 ? value : ["evidence", "command", "audit"])}
            options={[
              { value: "evidence", label: "Evidence" },
              { value: "command", label: "Command" },
              { value: "audit", label: "Audit" }
            ]}
            className="case-id-input"
          />
          <Button
            size="small"
            icon={<ReloadOutlined />}
            loading={timelineLoading}
            onClick={onRefresh}
          >
            {t("dashboard.timelineRefresh")}
          </Button>
        </Space>
      </div>

      {timelineError && (
        <Alert
          type="warning"
          showIcon
          message={t("dashboard.timelineFailed")}
          description={timelineError}
          className="workbench-alert"
        />
      )}

      {timelineLoading ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : (
        <List
          size="small"
          dataSource={events.slice(0, 12)}
          locale={{ emptyText: t("dashboard.timelineEmpty") }}
          renderItem={(item) => <TimelineListItem item={item} />}
        />
      )}
    </div>
  );
}

function TimelineListItem({ item }: { item: CaseTimelineEvent }) {
  return (
    <List.Item>
      <Space direction="vertical" size={4} className="full-width">
        <Space wrap>
          <Tag color={timelineKindColors[item.kind] ?? "default"}>{item.kind}</Tag>
          <Typography.Text type="secondary">
            {item.ts ? item.ts.replace("T", " ") : "no timestamp"}
          </Typography.Text>
          <Typography.Text strong>{item.ref_id}</Typography.Text>
          {item.audit_action && <Tag>{item.audit_action}</Tag>}
        </Space>
        <Typography.Text>{item.title}</Typography.Text>
        {item.summary && (
          <Typography.Text type="secondary" className="command-text-block">
            {item.summary}
          </Typography.Text>
        )}
        <Space wrap>
          <Typography.Text type="secondary">Evidence ID</Typography.Text>
          {item.evidence_ids.length > 0 ? (
            item.evidence_ids.map((evidenceId) => (
              <Tag color="blue" key={evidenceId}>
                {evidenceId}
              </Tag>
            ))
          ) : (
            <Tag>none</Tag>
          )}
        </Space>
        {item.rel_path && (
          <Typography.Text className="path-text">{item.rel_path}</Typography.Text>
        )}
      </Space>
    </List.Item>
  );
}

function TaskList({
  tasks,
  emptyText,
  compact = false,
  caseId,
  onChanged
}: {
  tasks: LoadedScenarioTask[];
  emptyText: string;
  compact?: boolean;
  caseId?: string;
  onChanged?: () => void;
}) {
  return (
    <List
      size="small"
      dataSource={tasks}
      rowKey={(task) => task.task_id}
      locale={{ emptyText }}
      renderItem={(task) => (
        <List.Item>
          <Space direction="vertical" size={compact ? 2 : 5} className="full-width">
            <Space wrap>
              <Tag color={statusTagColor[task.status] ?? "default"}>{task.status}</Tag>
              <Typography.Text strong>{task.task_id}</Typography.Text>
              <Tag>{task.priority}</Tag>
            </Space>
            <Typography.Text>{task.title}</Typography.Text>
            {task.blocker_reason && (
              <Typography.Text type="warning">{task.blocker_reason}</Typography.Text>
            )}
            {task.related_evidence_id && (
              <Tag color="blue">{task.related_evidence_id}</Tag>
            )}
            {caseId && onChanged && (
              <TaskActions caseId={caseId} task={task} onChanged={onChanged} />
            )}
          </Space>
        </List.Item>
      )}
    />
  );
}

function CreateTaskButton({
  caseId,
  onChanged
}: {
  caseId: string;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();

  const submit = async () => {
    const values = await form.validateFields();
    setSubmitting(true);
    try {
      await createTask(caseId, {
        title: values.title,
        priority: values.priority ?? 50,
        status: values.status ?? "ready",
        blocker_reason: values.blocker_reason ?? "",
        related_evidence_id: values.related_evidence_id || null,
        source: "manual"
      });
      message.success(t("dashboard.taskCreated"));
      setOpen(false);
      form.resetFields();
      onChanged();
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : t("dashboard.taskCreateFailed")
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <Button size="small" type="primary" onClick={() => setOpen(true)}>
        {t("dashboard.taskCreate")}
      </Button>
      <Modal
        title={t("dashboard.taskCreate")}
        open={open}
        confirmLoading={submitting}
        onCancel={() => setOpen(false)}
        onOk={() => void submit()}
        okText={t("dashboard.create")}
        cancelText={t("dashboard.cancel")}
      >
        <Form form={form} layout="vertical" initialValues={{ status: "ready", priority: 50 }}>
          <Form.Item
            name="title"
            label={t("dashboard.taskTitle")}
            rules={[{ required: true, message: t("dashboard.taskTitleRequired") }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="status" label="Status">
            <Select
              options={[
                { value: "ready", label: "ready" },
                { value: "waiting_customer", label: "waiting_customer" },
                { value: "waiting_authorization", label: "waiting_authorization" },
                { value: "blocked", label: "blocked" }
              ]}
            />
          </Form.Item>
          <Form.Item name="priority" label="Priority">
            <InputNumber min={0} max={100} className="full-width" />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, current) => prev.status !== current.status}>
            {({ getFieldValue }) =>
              blockerStatuses.has(getFieldValue("status")) ? (
                <Form.Item
                  name="blocker_reason"
                  label="Blocker Reason"
                  rules={[
                    {
                      required: true,
                      message: t("dashboard.blockerReasonRequired")
                    }
                  ]}
                >
                  <Input.TextArea rows={3} />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item name="related_evidence_id" label="Evidence ID">
            <Input placeholder={t("dashboard.evidenceOptional")} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function TaskActions({
  caseId,
  task,
  onChanged
}: {
  caseId: string;
  task: LoadedScenarioTask;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const [transitionOpen, setTransitionOpen] = useState(false);
  const [metadataOpen, setMetadataOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [transitionForm] = Form.useForm();
  const [metadataForm] = Form.useForm();
  const allowed = transitionOptions[task.status] ?? transitionOptions.other;

  const submitTransition = async () => {
    const values = await transitionForm.validateFields();
    setSubmitting(true);
    try {
      await transitionTask(caseId, task.task_id, {
        to_status: values.to_status,
        blocker_reason: values.blocker_reason ?? "",
        note: values.note ?? "",
        new_evidence_id: values.new_evidence_id || null
      });
      message.success(t("dashboard.taskStatusUpdated"));
      setTransitionOpen(false);
      transitionForm.resetFields();
      onChanged();
    } catch (error) {
      message.error(
        error instanceof Error
          ? error.message
          : t("dashboard.taskTransitionFailed")
      );
    } finally {
      setSubmitting(false);
    }
  };

  const submitMetadata = async () => {
    const values = await metadataForm.validateFields();
    setSubmitting(true);
    try {
      await updateTaskMetadata(caseId, task.task_id, {
        title: values.title,
        priority: values.priority,
        blocker_reason: values.blocker_reason,
        related_evidence_id: values.related_evidence_id || null,
        source_ref: values.source_ref
      });
      message.success(t("dashboard.taskMetadataUpdated"));
      setMetadataOpen(false);
      onChanged();
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : t("dashboard.taskMetadataFailed")
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Space wrap>
      <Button size="small" disabled={allowed.length === 0} onClick={() => setTransitionOpen(true)}>
        {t("dashboard.advance")}
      </Button>
      <Button size="small" onClick={() => setMetadataOpen(true)}>
        {t("dashboard.edit")}
      </Button>
      <Modal
        title={t("dashboard.advanceTitle", { taskId: task.task_id })}
        open={transitionOpen}
        confirmLoading={submitting}
        onCancel={() => setTransitionOpen(false)}
        onOk={() => void submitTransition()}
        okText={t("dashboard.submit")}
        cancelText={t("dashboard.cancel")}
      >
        <Form form={transitionForm} layout="vertical">
          <Form.Item
            name="to_status"
            label="To Status"
            rules={[
              { required: true, message: t("dashboard.targetStatusRequired") }
            ]}
          >
            <Select options={allowed.map((status) => ({ value: status, label: status }))} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, current) => prev.to_status !== current.to_status}>
            {({ getFieldValue }) =>
              blockerStatuses.has(getFieldValue("to_status")) ? (
                <Form.Item
                  name="blocker_reason"
                  label="Blocker Reason"
                  rules={[
                    {
                      required: true,
                      message: t("dashboard.blockerReasonRequired")
                    }
                  ]}
                >
                  <Input.TextArea rows={3} />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item name="new_evidence_id" label="New Evidence ID">
            <Input placeholder={t("dashboard.newEvidenceOptional")} />
          </Form.Item>
          <Form.Item name="note" label="Note">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title={t("dashboard.editTitle", { taskId: task.task_id })}
        open={metadataOpen}
        confirmLoading={submitting}
        onCancel={() => setMetadataOpen(false)}
        onOk={() => void submitMetadata()}
        okText={t("dashboard.save")}
        cancelText={t("dashboard.cancel")}
      >
        <Form
          form={metadataForm}
          layout="vertical"
          initialValues={{
            title: task.title,
            priority: task.priority,
            blocker_reason: task.blocker_reason,
            related_evidence_id: task.related_evidence_id,
            source_ref: task.source_ref
          }}
        >
          <Form.Item
            name="title"
            label={t("dashboard.taskTitle")}
            rules={[{ required: true, message: t("dashboard.taskTitleRequired") }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="priority" label="Priority">
            <InputNumber min={0} max={100} className="full-width" />
          </Form.Item>
          {blockerStatuses.has(task.status) && (
            <Form.Item
              name="blocker_reason"
              label="Blocker Reason"
              rules={[
                { required: true, message: t("dashboard.blockerReasonInput") }
              ]}
            >
              <Input.TextArea rows={3} />
            </Form.Item>
          )}
          <Form.Item name="related_evidence_id" label="Evidence ID">
            <Input />
          </Form.Item>
          <Form.Item name="source_ref" label="Source Ref">
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}

export default Dashboard;
