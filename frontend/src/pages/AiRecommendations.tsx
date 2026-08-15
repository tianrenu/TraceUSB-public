import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Col,
  Empty,
  Input,
  List,
  Row,
  Space,
  Tag,
  Typography,
  message
} from "antd";
import { BulbOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  createTask,
  generateAiRecommendations,
  type AiRecommendationsResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

const { TextArea } = Input;

function AiRecommendations() {
  const { locale, t } = useI18n();
  const { caseId } = useCaseContext();
  const localizedDefaultFocus = t("recommendations.defaultFocus");
  const previousDefaultFocus = useRef(localizedDefaultFocus);
  const [focus, setFocus] = useState(localizedDefaultFocus);
  const [result, setResult] = useState<AiRecommendationsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [useEvidencePack, setUseEvidencePack] = useState(false);
  const [evidencePackQuery, setEvidencePackQuery] = useState("");
  const requestVersion = useRef(0);

  useEffect(() => {
    const previousLocalizedDefault = previousDefaultFocus.current;
    setFocus((currentFocus) =>
      currentFocus === previousLocalizedDefault
        ? localizedDefaultFocus
        : currentFocus
    );
    previousDefaultFocus.current = localizedDefaultFocus;
  }, [locale]);

  useEffect(() => {
    requestVersion.current += 1;
    setResult(null);
    setError(null);
    setLoading(false);
  }, [caseId, focus]);

  const run = async () => {
    const currentRequestVersion = requestVersion.current + 1;
    requestVersion.current = currentRequestVersion;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const payload = await generateAiRecommendations({
        case_id: caseId,
        focus,
        use_evidence_pack: useEvidencePack,
        evidence_pack_query: evidencePackQuery.trim() || undefined
      });
      if (requestVersion.current === currentRequestVersion) {
        setResult(payload);
      }
    } catch (currentError) {
      if (requestVersion.current === currentRequestVersion) {
        setError(
          currentError instanceof Error
            ? currentError.message
            : "AI recommendations request failed"
        );
      }
    } finally {
      if (requestVersion.current === currentRequestVersion) {
        setLoading(false);
      }
    }
  };

  return (
    <section className="page-section" id="ai-recommendations">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>
            {t("recommendations.title")}
          </Typography.Title>
          <Typography.Text type="secondary">
            {t("recommendations.subtitle")}
          </Typography.Text>
        </div>
        <Button
          type="primary"
          icon={<BulbOutlined />}
          loading={loading}
          disabled={loading}
          onClick={() => void run()}
        >
          {t("recommendations.generate")}
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        message="Confirmed facts are backend deterministic"
        description={t("recommendations.boundary", { caseId })}
        className="workbench-alert"
      />

      <div className="panel recommendation-control">
        <Typography.Text strong>Focus</Typography.Text>
        <TextArea
          value={focus}
          onChange={(event) => setFocus(event.target.value)}
          disabled={loading}
          rows={3}
        />
        <Button
          icon={<ReloadOutlined />}
          loading={loading}
          disabled={loading}
          onClick={() => void run()}
        >
          {t("recommendations.refresh")}
        </Button>
        <Checkbox
          checked={useEvidencePack}
          disabled={loading}
          onChange={(event) => setUseEvidencePack(event.target.checked)}
        >
          {t("recommendations.useEvidencePack")}
        </Checkbox>
        <Input
          value={evidencePackQuery}
          disabled={loading || !useEvidencePack}
          onChange={(event) => setEvidencePackQuery(event.target.value)}
          placeholder={t("recommendations.queryPlaceholder")}
        />
      </div>

      {error && (
        <Alert
          type="warning"
          showIcon
          message={t("recommendations.failed")}
          description={error}
          className="workbench-alert"
        />
      )}

      {result ? (
        <RecommendationResult result={result} />
      ) : (
        <div className="panel">
          <Empty description={t("recommendations.empty")} />
        </div>
      )}
    </section>
  );
}

function RecommendationResult({
  result
}: {
  result: AiRecommendationsResponse;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{result.status}</Tag>
            <Tag>{result.case_id}</Tag>
            <Tag color="green">read-only advisory</Tag>
          </Space>
          <Typography.Text className="recommendation-list-text">
            {t("recommendations.focus", {
              focus: result.focus || t("recommendations.unspecified")
            })}
          </Typography.Text>
          <Typography.Text className="path-text">
            JSON: {result.json_rel_path}
          </Typography.Text>
          <Typography.Text className="path-text">
            Markdown: {result.markdown_rel_path}
          </Typography.Text>
          {result.evidence_pack && (
            <EvidencePackSummary evidencePack={result.evidence_pack} />
          )}
        </Space>
      </div>

      <Row gutter={[16, 16]}>
        <RecommendationList
          title={t("recommendations.confirmed")}
          subtitle="backend deterministic"
          tone="green"
          items={result.confirmed_facts}
        />
        <RecommendationList
          title="High Confidence Judgments"
          subtitle="AI advisory"
          tone="blue"
          items={result.high_confidence_judgments}
        />
        <RecommendationList
          title={t("recommendations.hypotheses")}
          subtitle="AI advisory"
          tone="gold"
          items={result.hypotheses}
        />
        <RecommendationList
          title={t("recommendations.missingInfo")}
          subtitle="AI advisory"
          tone="orange"
          items={result.missing_info}
        />
        <RecommendationList
          title="Recommended Tasks"
          subtitle="human action required"
          tone="purple"
          items={result.recommended_tasks}
          caseId={result.case_id}
          sourceRef={result.markdown_rel_path || result.json_rel_path}
        />
        <RecommendationList
          title="Recommended Commands"
          subtitle="read-only, no command auto-run"
          tone="red"
          items={result.recommended_commands}
          code
        />
        <RecommendationList
          title="Evidence Refs"
          subtitle="filtered case Evidence IDs"
          tone="cyan"
          items={result.evidence_refs}
          tags
        />
        <RecommendationList
          title="Warnings"
          subtitle="backend validation notices"
          tone="default"
          items={result.warnings}
        />
      </Row>
    </Space>
  );
}

function EvidencePackSummary({
  evidencePack
}: {
  evidencePack: NonNullable<AiRecommendationsResponse["evidence_pack"]>;
}) {
  return (
    <Space direction="vertical" size={4} className="full-width">
      <Typography.Text strong>Evidence Pack refs</Typography.Text>
      <Typography.Text type="secondary">
        Evidence Pack context is advisory / not confirmed.
      </Typography.Text>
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

function RecommendationList({
  title,
  subtitle,
  items,
  tone,
  code = false,
  tags = false,
  caseId,
  sourceRef
}: {
  title: string;
  subtitle: string;
  items: string[];
  tone: string;
  code?: boolean;
  tags?: boolean;
  caseId?: string;
  sourceRef?: string;
}) {
  const { t } = useI18n();
  return (
    <Col xs={24} xl={12}>
      <div className="panel recommendation-panel">
        <div className="panel-heading">
          <div>
            <Typography.Title level={5}>{title}</Typography.Title>
            <Typography.Text type="secondary">{subtitle}</Typography.Text>
          </div>
          <Tag color={tone}>{items.length}</Tag>
        </div>
        {tags ? (
          items.length > 0 ? (
            <Space wrap className="recommendation-tag-list">
              {items.map((item) => (
                <Tag
                  color="blue"
                  key={item}
                  className="recommendation-evidence-ref"
                >
                  {item}
                </Tag>
              ))}
            </Space>
          ) : (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={t("recommendations.none")}
            />
          )
        ) : (
          <List
            size="small"
            dataSource={items}
            locale={{ emptyText: t("recommendations.none") }}
            renderItem={(item) => (
              <List.Item
                actions={
                  caseId && title === "Recommended Tasks"
                    ? [
                        <Button
                          size="small"
                          key="create-task"
                          onClick={() =>
                            void createRecommendedTask(
                              caseId,
                              item,
                              sourceRef,
                              t("recommendations.taskCreated"),
                              t("recommendations.taskCreateFailed")
                            )
                          }
                        >
                          {t("recommendations.createTask")}
                        </Button>
                      ]
                    : undefined
                }
              >
                <Typography.Text
                  code={code}
                  className={
                    code
                      ? "command-text-block recommendation-list-text"
                      : "recommendation-list-text"
                  }
                >
                  {item}
                </Typography.Text>
              </List.Item>
            )}
          />
        )}
      </div>
    </Col>
  );
}

async function createRecommendedTask(
  caseId: string,
  title: string,
  sourceRef: string | undefined,
  successMessage: string,
  failureMessage: string
) {
  try {
    await createTask(caseId, {
      title,
      status: "ready",
      priority: 70,
      source: "ai_recommendation",
      source_ref: sourceRef ?? ""
    });
    message.success(successMessage);
  } catch (error) {
    message.error(error instanceof Error ? error.message : failureMessage);
  }
}

export default AiRecommendations;
