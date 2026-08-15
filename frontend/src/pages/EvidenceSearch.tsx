import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography
} from "antd";
import { FileSearchOutlined, ReloadOutlined } from "@ant-design/icons";
import ArtifactViewerDrawer from "../components/ArtifactViewerDrawer";
import {
  getEvidenceTraceability,
  listImportSourceTypes,
  searchEvidence,
  type ArtifactViewRequest,
  type EvidenceSearchResponse,
  type EvidenceSearchResult,
  type EvidenceTraceabilityResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

interface EvidenceSearchForm {
  q: string;
  source_type?: string;
  limit: number;
}

function EvidenceSearch() {
  const { caseId } = useCaseContext();
  const { t } = useI18n();
  const [form] = Form.useForm<EvidenceSearchForm>();
  const [sourceTypes, setSourceTypes] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [result, setResult] = useState<EvidenceSearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [traceabilityOpen, setTraceabilityOpen] = useState(false);
  const [traceabilityLoading, setTraceabilityLoading] = useState(false);
  const [traceability, setTraceability] =
    useState<EvidenceTraceabilityResponse | null>(null);
  const [traceabilityError, setTraceabilityError] = useState<string | null>(null);
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(null);

  const refreshSourceTypes = async () => {
    setSourceLoading(true);
    try {
      const payload = await listImportSourceTypes();
      setSourceTypes(payload.source_types);
    } catch {
      setSourceTypes([]);
    } finally {
      setSourceLoading(false);
    }
  };

  useEffect(() => {
    form.setFieldsValue({ limit: 50 });
    void refreshSourceTypes();
  }, [form]);

  const runSearch = async () => {
    const values = await form.validateFields();
    setLoading(true);
    setError(null);
    try {
      const payload = await searchEvidence(caseId, {
        q: values.q.trim(),
        source_type: values.source_type || undefined,
        limit: values.limit
      });
      setResult(payload);
    } catch (currentError) {
      setError(
        currentError instanceof Error
          ? currentError.message
          : t("evidenceSearch.searchFailedFallback")
      );
    } finally {
      setLoading(false);
    }
  };

  const openTraceability = async (evidenceId: string) => {
    setTraceabilityOpen(true);
    setTraceabilityLoading(true);
    setTraceabilityError(null);
    setTraceability(null);
    try {
      const payload = await getEvidenceTraceability(caseId, evidenceId);
      setTraceability(payload);
    } catch (currentError) {
      setTraceabilityError(
        currentError instanceof Error
          ? currentError.message
          : t("evidenceSearch.traceabilityFailedFallback")
      );
    } finally {
      setTraceabilityLoading(false);
    }
  };

  const openArtifact = (request: ArtifactViewRequest) => {
    setArtifactRequest(request);
    setArtifactOpen(true);
  };

  return (
    <section className="page-section" id="evidence-search">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>{t("evidenceSearch.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("evidenceSearch.subtitle")}
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={sourceLoading}
          onClick={refreshSourceTypes}
        >
          {t("evidenceSearch.refreshSourceTypes")}
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("evidenceSearch.boundaryTitle")}
        description={t("evidenceSearch.boundaryDescription")}
      />

      <div className="panel">
        <Form
          form={form}
          layout="inline"
          onFinish={() => void runSearch()}
          initialValues={{ limit: 50 }}
        >
          <Form.Item
            name="q"
            label="query"
            rules={[{ required: true, message: t("evidenceSearch.queryRequired") }]}
          >
            <Input
              placeholder="203.0.113.23 / hostname / SHA256"
              className="case-id-input"
            />
          </Form.Item>
          <Form.Item name="source_type" label="source_type">
            <Select
              allowClear
              placeholder={t("evidenceSearch.allSources")}
              className="case-id-input"
              options={sourceTypes.map((item) => ({ value: item, label: item }))}
            />
          </Form.Item>
          <Form.Item name="limit" label="limit">
            <InputNumber min={1} max={100} />
          </Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            icon={<FileSearchOutlined />}
            loading={loading}
          >
            {t("evidenceSearch.search")}
          </Button>
        </Form>
      </div>

      {error && (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message={t("evidenceSearch.searchFailed")}
          description={error}
        />
      )}

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 8 }} />
        </div>
      ) : result ? (
        <SearchResults
          result={result}
          onTraceability={(id) => void openTraceability(id)}
          onArtifact={openArtifact}
        />
      ) : (
        <div className="panel">
          <Empty description={t("evidenceSearch.empty")} />
        </div>
      )}

      <Drawer
        title={t("evidenceSearch.traceabilityDrawer")}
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
            message={t("evidenceSearch.traceabilityFailed")}
            description={traceabilityError}
          />
        ) : traceability ? (
          <EvidenceTraceabilityContent traceability={traceability} />
        ) : (
          <Empty description={t("evidenceSearch.traceabilityEmpty")} />
        )}
      </Drawer>

      <ArtifactViewerDrawer
        caseId={caseId}
        open={artifactOpen}
        request={artifactRequest}
        onClose={() => setArtifactOpen(false)}
      />
    </section>
  );
}

function SearchResults({
  result,
  onTraceability,
  onArtifact
}: {
  result: EvidenceSearchResponse;
  onTraceability: (evidenceId: string) => void;
  onArtifact: (request: ArtifactViewRequest) => void;
}) {
  const { t } = useI18n();
  const summary = result.scan_summary;
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>{t("evidenceSearch.scanSummary")}</Typography.Title>
          <Space wrap>
            <Tag color="blue">
              {t("evidenceSearch.matchedEvidence", {
                count: result.total_matched_evidence
              })}
            </Tag>
            <Tag>
              {t("evidenceSearch.scannedEvidence", {
                count: summary.evidence_scanned
              })}
            </Tag>
            <Tag color={summary.evidence_skipped > 0 ? "orange" : "green"}>
              {t("evidenceSearch.skippedEvidence", {
                count: summary.evidence_skipped
              })}
            </Tag>
            {result.truncated && (
              <Tag color="red">{t("evidenceSearch.truncated")}</Tag>
            )}
          </Space>
        </div>
        {summary.evidence_skipped > 0 && (
          <Alert
            type="warning"
            showIcon
            message={t("evidenceSearch.skippedTitle")}
            description={summary.skipped_details
              .map((item) => `${item.evidence_id}: ${item.reason}`)
              .join("；")}
          />
        )}
      </div>

      <div className="panel">
        <List
          size="small"
          dataSource={result.results}
          locale={{ emptyText: t("evidenceSearch.noMatches") }}
          renderItem={(item) => (
            <List.Item
              actions={[
                <Button
                  key="trace"
                  size="small"
                  onClick={() => onTraceability(item.evidence_id)}
                >
                  {t("evidenceSearch.traceability")}
                </Button>,
                <Button
                  key="artifact"
                  size="small"
                  onClick={() =>
                    onArtifact({
                      ref_type: "evidence",
                      ref: item.evidence_id,
                      artifact: "raw"
                    })
                  }
                >
                  {t("evidenceSearch.openRaw")}
                </Button>
              ]}
            >
              <Space direction="vertical" size={6} className="full-width">
                <Space wrap>
                  <Tag color="blue">{item.evidence_id}</Tag>
                  <Tag>{item.source_type}</Tag>
                  {item.matched_fields.map((field) => (
                    <Tag
                      color={field === "raw_content" ? "purple" : "geekblue"}
                      key={field}
                    >
                      {t("evidenceSearch.matchedField", { field })}
                    </Tag>
                  ))}
                  {item.skipped_reason && <Tag color="orange">{item.skipped_reason}</Tag>}
                </Space>
                <Typography.Text className="path-text">
                  {item.original_filename}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  {item.stored_rel_path}
                </Typography.Text>
                <Typography.Text copyable className="hash-text">
                  SHA256 {item.sha256}
                </Typography.Text>
                <RawSnippets item={item} />
              </Space>
            </List.Item>
          )}
        />
      </div>
    </Space>
  );
}

function RawSnippets({ item }: { item: EvidenceSearchResult }) {
  const { t } = useI18n();
  if (item.snippets.length === 0) {
    return (
      <Typography.Text type="secondary">
        {t("evidenceSearch.rawSnippetsNone")}
      </Typography.Text>
    );
  }
  return (
    <div>
      <Typography.Text strong>{t("evidenceSearch.rawSnippets")}</Typography.Text>
      <List
        size="small"
        dataSource={item.snippets}
        renderItem={(snippet) => (
          <List.Item>
            <Space direction="vertical" size={2} className="full-width">
              <Tag>
                {t("evidenceSearch.snippetLine", {
                  source: snippet.source,
                  line: snippet.line
                })}
              </Tag>
              <pre className="markdown-preview log-preview">{snippet.text}</pre>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function EvidenceTraceabilityContent({
  traceability
}: {
  traceability: EvidenceTraceabilityResponse;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="Evidence ID">
          <Typography.Text copyable>{traceability.evidence.evidence_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label={t("evidenceSearch.sourceType")}>
          {traceability.evidence.source_type}
        </Descriptions.Item>
        <Descriptions.Item label={t("evidenceSearch.storedRelPath")}>
          <Typography.Text copyable className="path-text">
            {traceability.evidence.stored_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="SHA256">
          <Typography.Text copyable className="hash-text">
            {traceability.evidence.sha256}
          </Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Typography.Title level={5}>
        {t("evidenceSearch.confirmedFacts")}
      </Typography.Title>
      <List
        size="small"
        dataSource={traceability.confirmed_facts}
        locale={{ emptyText: t("evidenceSearch.confirmedFactsEmpty") }}
        renderItem={(item) => <List.Item>{item.title}</List.Item>}
      />
      <Typography.Title level={5}>{t("evidenceSearch.hypotheses")}</Typography.Title>
      <List
        size="small"
        dataSource={traceability.hypotheses}
        locale={{ emptyText: t("evidenceSearch.hypothesesEmpty") }}
        renderItem={(item) => <List.Item>{item.title}</List.Item>}
      />
      <Typography.Title level={5}>
        {t("evidenceSearch.deterministicExplanation")}
      </Typography.Title>
      <Typography.Paragraph>{traceability.deterministic_explanation}</Typography.Paragraph>
    </Space>
  );
}

export default EvidenceSearch;
