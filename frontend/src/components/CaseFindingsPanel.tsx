import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Empty, List, Space, Tag, Typography } from "antd";
import type { CaseFinding, CaseFindingsResponse } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";

interface CaseFindingsPanelProps {
  findings: CaseFindingsResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenEvidence: (evidenceId: string) => void;
}

export default function CaseFindingsPanel({
  findings,
  loading,
  error,
  onRefresh,
  onOpenEvidence
}: CaseFindingsPanelProps) {
  const { t } = useI18n();
  if (!findings) {
    return (
      <div className="panel console-findings is-loading">
        <div className="console-findings-heading">
          <div>
            <Typography.Text className="console-findings-eyebrow">
              {t("console.findings.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>{t("console.findings.title")}</Typography.Title>
          </div>
          <Button
            aria-label={t("console.findings.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </div>
        <Alert
          type={error ? "warning" : "info"}
          showIcon
          message={error ?? t("console.findings.loading")}
          description={error ? t("console.findings.loadFailed") : t("console.findings.boundary")}
        />
      </div>
    );
  }

  const { summary } = findings;
  return (
    <div className="panel console-findings">
      <div className="console-findings-heading">
        <div className="console-findings-title-block">
          <Typography.Text className="console-findings-eyebrow">
            {t("console.findings.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.findings.title")}</Typography.Title>
          <Typography.Text type="secondary">{t("console.findings.description")}</Typography.Text>
        </div>
        <Space wrap>
          <Tag color="green">{t("console.findings.confirmed", { count: summary.confirmed_count })}</Tag>
          <Tag color="purple">{t("console.findings.advisory", { count: summary.advisory_count })}</Tag>
          <Button
            aria-label={t("console.findings.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </Space>
      </div>

      {findings.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          className="console-findings-warning"
          message={t("console.findings.authorityWarning")}
          description={t("console.findings.authorityWarningDescription")}
        />
      )}
      {error && (
        <Alert
          type="warning"
          showIcon
          className="console-findings-refresh-warning"
          message={error}
          description={t("console.findings.refreshFailedDescription")}
        />
      )}

      {findings.findings.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            <div>
              <Typography.Text>{t("console.findings.empty")}</Typography.Text>
              <Typography.Paragraph type="secondary">
                {t("console.findings.emptyBoundary")}
              </Typography.Paragraph>
            </div>
          }
        />
      ) : (
        <List
          className="console-findings-list"
          dataSource={findings.findings}
          renderItem={(item) => (
            <List.Item key={item.finding_id}>
              <CaseFindingCard finding={item} onOpenEvidence={onOpenEvidence} />
            </List.Item>
          )}
        />
      )}
    </div>
  );
}

function CaseFindingCard({
  finding,
  onOpenEvidence
}: {
  finding: CaseFinding;
  onOpenEvidence: (evidenceId: string) => void;
}) {
  const { t } = useI18n();
  const semantic = finding.finding;
  const advisoryHypothesis = finding.advisory && !semantic;
  const category =
    semantic?.finding_category ??
    (advisoryHypothesis ? "advisory_hypotheses" : "legacy_confirmed_facts");
  const disposition =
    semantic?.disposition ?? (advisoryHypothesis ? "hypothesis" : "confirmed_fact");
  return (
    <div className={`console-finding-card ${finding.confirmed_fact ? "is-confirmed" : "is-advisory"}`}>
      <div className="console-finding-card-heading">
        <Space wrap size={6}>
          <Tag color={finding.confirmed_fact ? "green" : "purple"}>
            {finding.confirmed_fact
              ? t("console.findings.confirmedTag")
              : t("console.findings.advisoryTag")}
          </Tag>
          <Tag>{findingCategoryLabel(category, t)}</Tag>
          <Tag>{findingDispositionLabel(disposition, t)}</Tag>
        </Space>
        <Typography.Text code ellipsis={{ tooltip: finding.claim_id }}>
          {finding.claim_id}
        </Typography.Text>
      </div>
      <Typography.Paragraph className="console-finding-text">{finding.text}</Typography.Paragraph>
      <div className="console-finding-card-footer">
        <Space wrap size={4}>
          <Typography.Text type="secondary">{t("console.findings.evidenceRefs")}</Typography.Text>
          {finding.evidence_refs.length ? (
            finding.evidence_refs.map((evidenceId) => (
              <Button key={evidenceId} type="link" size="small" onClick={() => onOpenEvidence(evidenceId)}>
                {evidenceId}
              </Button>
            ))
          ) : (
            <Typography.Text type="secondary">{t("console.findings.noEvidence")}</Typography.Text>
          )}
        </Space>
        <Typography.Text type="secondary" className="console-finding-authority">
          {t("console.findings.authorityRef", {
            run: finding.authority.run_id,
            tool: finding.authority.tool_call_id
          })}
        </Typography.Text>
      </div>
    </div>
  );
}

function findingCategoryLabel(
  category: string,
  t: ReturnType<typeof useI18n>["t"]
): string {
  const keys: Record<string, I18nKey> = {
    incident_attribution: "console.findings.category.attribution",
    independent_security_finding: "console.findings.category.independent",
    negative_observation: "console.findings.category.negative",
    control_validation: "console.findings.category.control",
    advisory_hypotheses: "console.findings.category.hypothesis",
    legacy_confirmed_facts: "console.findings.category.legacy"
  };
  return t(keys[category] ?? "console.findings.category.unknown");
}

function findingDispositionLabel(
  disposition: string,
  t: ReturnType<typeof useI18n>["t"]
): string {
  const keys: Record<string, I18nKey> = {
    attributed: "console.findings.disposition.attributed",
    unresolved_due_evidence_gap: "console.findings.disposition.unresolved",
    excluded: "console.findings.disposition.excluded",
    confirmed: "console.findings.disposition.confirmed",
    suspected: "console.findings.disposition.suspected",
    no_hit_observed: "console.findings.disposition.noHit",
    effective_in_test_window: "console.findings.disposition.effective",
    ineffective_in_test_window: "console.findings.disposition.ineffective",
    inconclusive: "console.findings.disposition.inconclusive",
    hypothesis: "console.findings.disposition.hypothesis",
    confirmed_fact: "console.findings.disposition.legacy"
  };
  return t(keys[disposition] ?? "console.findings.disposition.unknown");
}
