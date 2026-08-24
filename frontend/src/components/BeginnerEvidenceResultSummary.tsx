import {
  CheckCircleOutlined,
  FileTextOutlined,
  QuestionCircleOutlined
} from "@ant-design/icons";
import { Button, Space, Tag, Typography } from "antd";
import { useI18n } from "../i18n/I18nContext";
import type {
  BeginnerEvidenceResultItem,
  BeginnerEvidenceResultPresentation
} from "./beginnerEvidenceResult";

interface BeginnerEvidenceResultSummaryProps {
  presentation: BeginnerEvidenceResultPresentation;
  onOpenEvidence: (evidenceId: string) => void;
}

export default function BeginnerEvidenceResultSummary({
  presentation,
  onOpenEvidence
}: BeginnerEvidenceResultSummaryProps) {
  const { t } = useI18n();
  const hasConfirmed = presentation.confirmed.length > 0;
  const hasAdvisory = presentation.advisory.length > 0;
  if (!hasConfirmed && !hasAdvisory) {
    return null;
  }

  return (
    <section
      className="console-beginner-evidence-result"
      data-mixed={hasConfirmed && hasAdvisory ? "true" : "false"}
      aria-label={t("console.evidenceResult.title")}
    >
      <div className="console-beginner-evidence-result-heading">
        <div>
          <Typography.Text strong>{t("console.evidenceResult.title")}</Typography.Text>
          <Typography.Text type="secondary">
            {t("console.evidenceResult.boundary")}
          </Typography.Text>
        </div>
        <Space wrap size={4}>
          {hasConfirmed && (
            <Tag color="green">
              {t("console.evidenceResult.confirmedCount", {
                count: presentation.confirmed.length + presentation.confirmedOverflow
              })}
            </Tag>
          )}
          {hasAdvisory && (
            <Tag color="purple">
              {t("console.evidenceResult.advisoryCount", {
                count: presentation.advisory.length + presentation.advisoryOverflow
              })}
            </Tag>
          )}
        </Space>
      </div>

      {hasConfirmed && (
        <EvidenceResultGroup
          kind="confirmed"
          items={presentation.confirmed}
          overflow={presentation.confirmedOverflow}
          onOpenEvidence={onOpenEvidence}
        />
      )}
      {hasAdvisory && (
        <EvidenceResultGroup
          kind="advisory"
          items={presentation.advisory}
          overflow={presentation.advisoryOverflow}
          onOpenEvidence={onOpenEvidence}
        />
      )}
    </section>
  );
}

function EvidenceResultGroup({
  kind,
  items,
  overflow,
  onOpenEvidence
}: {
  kind: "confirmed" | "advisory";
  items: BeginnerEvidenceResultItem[];
  overflow: number;
  onOpenEvidence: (evidenceId: string) => void;
}) {
  const { t } = useI18n();
  const confirmed = kind === "confirmed";
  return (
    <div className={`console-evidence-result-group is-${kind}`}>
      <div className="console-evidence-result-group-title">
        {confirmed ? <CheckCircleOutlined /> : <QuestionCircleOutlined />}
        <Typography.Text strong>
          {t(
            confirmed
              ? "console.evidenceResult.confirmedTitle"
              : "console.evidenceResult.advisoryTitle"
          )}
        </Typography.Text>
      </div>
      <div className="console-evidence-result-items">
        {items.map((item) => (
          <div className="console-evidence-result-item" key={item.findingId}>
            <Typography.Paragraph
              ellipsis={{
                rows: 4,
                expandable: true,
                symbol: t("console.evidenceResult.expand")
              }}
            >
              {item.text}
            </Typography.Paragraph>
            {item.evidence.length > 0 && (
              <div className="console-evidence-result-evidence">
                <Typography.Text type="secondary">
                  {t(
                    confirmed
                      ? "console.evidenceResult.evidenceLabel"
                      : "console.evidenceResult.relatedEvidenceLabel"
                  )}
                </Typography.Text>
                <Space wrap size={4}>
                  {item.evidence.map((evidence, index) => {
                    const label =
                      evidence.filename ??
                      t("console.evidenceResult.materialFallback", { index: index + 1 });
                    return (
                      <Button
                        key={evidence.evidenceId}
                        type="link"
                        size="small"
                        icon={<FileTextOutlined />}
                        aria-label={t("console.evidenceResult.openEvidence", {
                          name: label
                        })}
                        onClick={() => onOpenEvidence(evidence.evidenceId)}
                      >
                        {label}
                      </Button>
                    );
                  })}
                </Space>
              </div>
            )}
          </div>
        ))}
      </div>
      {overflow > 0 && (
        <Typography.Text type="secondary" className="console-evidence-result-overflow">
          {t("console.evidenceResult.overflow", { count: overflow })}
        </Typography.Text>
      )}
    </div>
  );
}
