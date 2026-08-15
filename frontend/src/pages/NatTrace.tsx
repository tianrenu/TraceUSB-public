import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Row,
  Space,
  Table,
  Tag,
  Typography
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { BranchesOutlined, SaveOutlined } from "@ant-design/icons";
import {
  runNatTrace,
  type NatTraceBlocker,
  type NatTraceMatch,
  type NatTraceRequest,
  type NatTraceResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { DEFAULT_CASE_ID, useCaseContext } from "../state/CaseContext";

interface NatTraceFormValues extends NatTraceRequest {
  case_id: string;
}

const defaultValues: NatTraceFormValues = {
  case_id: DEFAULT_CASE_ID,
  foreign_ioc: "203.0.113.23",
  public_egress_ip: "203.0.113.10",
  router_interface: "10.10.0.1",
  time_window_minutes: 5
};

const confidenceColor: Record<string, string> = {
  high: "green",
  medium: "blue",
  low: "orange",
  ambiguous: "gold"
};

function NatTrace() {
  const { t } = useI18n();
  const { caseId, setCaseId } = useCaseContext();
  const [form] = Form.useForm<NatTraceFormValues>();
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [result, setResult] = useState<NatTraceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const executeTrace = async (values: NatTraceFormValues, commit: boolean) => {
    const caseId = values.case_id.trim();
    if (!caseId) {
      setError(t("nat.caseRequired"));
      return;
    }

    const request = buildRequest(values, commit);
    commit ? setCommitting(true) : setLoading(true);
    setError(null);
    try {
      const payload = await runNatTrace(caseId, request);
      setResult(payload);
      setCaseId(caseId);
    } catch (currentError) {
      setError(
        currentError instanceof Error
          ? currentError.message
          : "nat trace request failed"
      );
    } finally {
      setLoading(false);
      setCommitting(false);
    }
  };

  const commitCurrent = async () => {
    const values = await form.validateFields();
    await executeTrace(values, true);
  };

  useEffect(() => {
    form.setFieldsValue({ case_id: caseId });
  }, [caseId, form]);

  return (
    <section className="page-section" id="nat-trace">
      <div className="section-heading">
        <Typography.Title level={4}>{t("nat.title")}</Typography.Title>
        <Typography.Text type="secondary">
          {t("nat.subtitle")}
        </Typography.Text>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={8}>
          <div className="panel nat-trace-control-panel">
            <div className="panel-heading">
              <Typography.Title level={5}>Trace Hints</Typography.Title>
              <Tag>preview first</Tag>
            </div>
            <Form
              form={form}
              layout="vertical"
              initialValues={defaultValues}
              onFinish={(values) => executeTrace(values, false)}
            >
              <Form.Item
                label="case_id"
                name="case_id"
                rules={[{ required: true, message: t("nat.caseRequired") }]}
              >
                <Input placeholder="CASE-20260624-demo" />
              </Form.Item>
              <Form.Item label="Foreign IOC" name="foreign_ioc">
                <Input placeholder="203.0.113.23" />
              </Form.Item>
              <Form.Item label="Public Egress IP" name="public_egress_ip">
                <Input placeholder="203.0.113.10" />
              </Form.Item>
              <Form.Item label="Router Interface" name="router_interface">
                <Input placeholder="10.10.0.1" />
              </Form.Item>
              <Form.Item
                label="Time Window Minutes"
                name="time_window_minutes"
                rules={[{ required: true, message: t("nat.windowRequired") }]}
              >
                <InputNumber min={0} max={1440} precision={0} className="full-width" />
              </Form.Item>
              <Space wrap>
                <Button
                  type="primary"
                  htmlType="submit"
                  icon={<BranchesOutlined />}
                  loading={loading}
                >
                  {t("nat.run")}
                </Button>
                <Button
                  icon={<SaveOutlined />}
                  onClick={commitCurrent}
                  loading={committing}
                  disabled={!result || result.matches.length === 0}
                >
                  {t("nat.commit")}
                </Button>
              </Space>
            </Form>
          </div>
        </Col>

        <Col xs={24} xl={16}>
          <NatTraceResult result={result} error={error} />
        </Col>
      </Row>
    </section>
  );
}

function NatTraceResult({
  result,
  error
}: {
  result: NatTraceResponse | null;
  error: string | null;
}) {
  const { t } = useI18n();
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        className="nat-trace-alert"
        message={t("nat.failed")}
        description={error}
      />
    );
  }

  if (!result) {
    return (
      <div className="panel">
        <div className="empty-workspace">
          <Typography.Title level={5}>{t("nat.emptyTitle")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("nat.emptyDescription")}
          </Typography.Text>
        </div>
      </div>
    );
  }

  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>{t("nat.resultTitle")}</Typography.Title>
          <Space wrap>
            <Tag>{result.matches.length} matches</Tag>
            <Tag>{result.blockers.length} blockers</Tag>
            <Tag color={result.committed ? "green" : "blue"}>
              {result.committed ? "committed" : "preview"}
            </Tag>
          </Space>
        </div>
        <Table
          rowKey={(record) => `${record.downstream_host_ip}-${record.hostname}`}
          size="small"
          columns={matchColumns}
          dataSource={result.matches}
          pagination={false}
          scroll={{ x: 980 }}
          expandable={{
            expandedRowRender: (record) => (
              <pre className="command-text-block nat-trace-raw">
                {JSON.stringify(record.raw_rows, null, 2)}
              </pre>
            )
          }}
          locale={{ emptyText: t("nat.matchEmpty") }}
        />
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <BlockerPanel blockers={result.blockers} />
        </Col>
        <Col xs={24} lg={12}>
          <CommitPanel result={result} />
        </Col>
      </Row>
    </Space>
  );
}

function BlockerPanel({ blockers }: { blockers: NatTraceBlocker[] }) {
  const { t } = useI18n();
  return (
    <div className="panel nat-trace-side-panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Blockers</Typography.Title>
        <Tag>{blockers.length}</Tag>
      </div>
      {blockers.length ? (
        <List
          size="small"
          dataSource={blockers}
          renderItem={(blocker) => (
            <List.Item>
              <Space direction="vertical" size={4} className="full-width">
                <Space wrap>
                  <Tag color={blocker.severity === "blocking" ? "orange" : "blue"}>
                    {blocker.severity}
                  </Tag>
                  <Typography.Text strong>{blocker.type}</Typography.Text>
                </Space>
                <Typography.Text>{blocker.message}</Typography.Text>
                {blocker.evidence_refs.length > 0 && (
                  <Space wrap>
                    {blocker.evidence_refs.map((evidenceId) => (
                      <Tag key={evidenceId} color="blue">
                        {evidenceId}
                      </Tag>
                    ))}
                  </Space>
                )}
              </Space>
            </List.Item>
          )}
        />
      ) : (
        <Empty description={t("nat.blockerEmpty")} />
      )}
    </div>
  );
}

function CommitPanel({ result }: { result: NatTraceResponse }) {
  const { t } = useI18n();
  return (
    <div className="panel nat-trace-side-panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("nat.commitStatus")}</Typography.Title>
        <Tag color={result.committed ? "green" : "default"}>
          {result.committed ? "written" : "not written"}
        </Tag>
      </div>
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="Time Window">
          {result.time_window_minutes} minutes
        </Descriptions.Item>
        <Descriptions.Item label="Blocker Written">
          {result.blocker_committed ? "yes" : "no"}
        </Descriptions.Item>
        <Descriptions.Item label="Completed Tasks">
          {(result.completed_task_ids ?? []).join(", ") || "-"}
        </Descriptions.Item>
        <Descriptions.Item label="Created Tasks">
          {(result.created_task_ids ?? []).join(", ") || "-"}
        </Descriptions.Item>
      </Descriptions>
    </div>
  );
}

const matchColumns: ColumnsType<NatTraceMatch> = [
  {
    title: "Downstream Host",
    dataIndex: "downstream_host_ip",
    key: "downstream_host_ip",
    width: 160,
    render: (value: string) => <Typography.Text copyable>{value}</Typography.Text>
  },
  {
    title: "Hostname",
    dataIndex: "hostname",
    key: "hostname",
    width: 150,
    render: (value: string) => value || "-"
  },
  {
    title: "Confidence",
    dataIndex: "confidence",
    key: "confidence",
    width: 130,
    render: (value: string) => (
      <Tag color={confidenceColor[value] ?? "default"}>{value}</Tag>
    )
  },
  {
    title: "Evidence",
    dataIndex: "evidence_refs",
    key: "evidence_refs",
    width: 260,
    render: (value: string[]) => (
      <Space wrap>
        {value.map((evidenceId) => (
          <Tag key={evidenceId} color="blue">
            {evidenceId}
          </Tag>
        ))}
      </Space>
    )
  },
  {
    title: "Observations",
    dataIndex: "matched_observations",
    key: "matched_observations",
    width: 130
  },
  {
    title: "Owner",
    dataIndex: "asset_owner",
    key: "asset_owner",
    render: (value: string) => value || "-"
  }
];

function buildRequest(values: NatTraceFormValues, commit: boolean): NatTraceRequest {
  return {
    foreign_ioc: blankToUndefined(values.foreign_ioc),
    public_egress_ip: blankToUndefined(values.public_egress_ip),
    router_interface: blankToUndefined(values.router_interface),
    time_window_minutes: values.time_window_minutes,
    commit
  };
}

function blankToUndefined(value?: string): string | undefined {
  const trimmed = value?.trim();
  return trimmed ? trimmed : undefined;
}

export default NatTrace;
