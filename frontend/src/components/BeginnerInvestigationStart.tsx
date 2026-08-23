import {
  CheckCircleOutlined,
  CompassOutlined,
  EditOutlined,
  LoadingOutlined,
  SendOutlined,
  UploadOutlined,
  WarningOutlined
} from "@ant-design/icons";
import { Button, Tag, Typography } from "antd";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import type { BeginnerMaterialState } from "./beginnerInvestigationState";

interface BeginnerInvestigationStartProps {
  investigationObjective: string;
  materialState: BeginnerMaterialState;
  onUseObjective: (objective: string) => void;
  onAddMaterials: () => void;
  onUsePrompt: (prompt: string) => void;
}

function materialDescriptionKey(
  materialState: BeginnerMaterialState
): I18nKey {
  if (materialState.kind === "loading") {
    return "console.beginner.materialLoading";
  }
  if (materialState.kind === "ready") {
    if (materialState.concern === "outcome_unknown") {
      return "console.beginner.materialReadyOutcomeUnknown";
    }
    if (materialState.concern === "invalid") {
      return "console.beginner.materialReadyInvalid";
    }
    return "console.beginner.materialReady";
  }
  const keys: Record<
    Extract<BeginnerMaterialState, { kind: "not_ready" }>["reason"],
    I18nKey
  > = {
    empty: "console.beginner.materialEmpty",
    authority_unavailable: "console.beginner.materialAuthorityUnavailable",
    outcome_unknown: "console.beginner.materialOutcomeUnknown",
    invalid: "console.beginner.materialInvalid"
  };
  return keys[materialState.reason];
}

export default function BeginnerInvestigationStart({
  investigationObjective,
  materialState,
  onUseObjective,
  onAddMaterials,
  onUsePrompt
}: BeginnerInvestigationStartProps) {
  const { t } = useI18n();
  const objective = investigationObjective.trim();
  const prompts = [
    t("console.chat.example1"),
    t("console.chat.example2"),
    t("console.chat.example3")
  ];
  const materialReady =
    materialState.kind === "ready" && materialState.concern === "none";
  const materialOptional =
    materialState.kind === "not_ready" && materialState.reason === "empty";
  const currentStep = !objective ? 1 : materialReady || materialOptional ? 3 : 2;
  const materialStateName = materialState.kind === "ready"
    ? materialState.concern === "none" ? "ready" : "attention"
    : materialState.kind === "loading"
      ? "loading"
      : materialState.reason === "empty"
        ? "optional"
        : "attention";

  return (
    <section
      className="console-beginner-start"
      aria-label={t("console.empty.title")}
    >
      <header className="console-beginner-heading">
        <div className="console-beginner-heading-icon" aria-hidden="true">
          <CompassOutlined />
        </div>
        <div>
          <Typography.Title level={5}>{t("console.empty.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.empty.description")}
          </Typography.Text>
        </div>
      </header>

      <ol className="console-beginner-steps">
        <li
          data-state={objective ? "ready" : "waiting"}
          aria-current={currentStep === 1 ? "step" : undefined}
        >
          <span className="console-beginner-step-number">1</span>
          <div>
            <Typography.Text strong>{t("console.composer.label")}</Typography.Text>
            <Typography.Paragraph
              ellipsis={{ rows: 3, tooltip: objective || undefined }}
            >
              {objective || t("console.beginner.objectiveMissing")}
            </Typography.Paragraph>
          </div>
          {objective ? (
            <>
              <CheckCircleOutlined aria-hidden="true" />
              <span className="trace-visually-hidden">
                {t("console.beginner.stepReady")}
              </span>
            </>
          ) : null}
        </li>

        <li
          data-state={materialStateName}
          aria-current={currentStep === 2 ? "step" : undefined}
        >
          <span className="console-beginner-step-number">2</span>
          <div>
            <Typography.Text strong>{t("console.attachment.title")}</Typography.Text>
            <Typography.Paragraph>
              {t(materialDescriptionKey(materialState))}
            </Typography.Paragraph>
          </div>
          {materialReady ? (
            <>
              <CheckCircleOutlined aria-hidden="true" />
              <span className="trace-visually-hidden">
                {t("console.beginner.stepReady")}
              </span>
            </>
          ) : materialState.kind === "loading" ? (
            <LoadingOutlined aria-hidden="true" spin />
          ) : materialOptional ? (
            <Tag className="console-beginner-optional-tag">
              {t("console.beginner.stepOptional")}
            </Tag>
          ) : (
            <WarningOutlined aria-hidden="true" />
          )}
        </li>

        <li data-state="next" aria-current={currentStep === 3 ? "step" : undefined}>
          <span className="console-beginner-step-number">3</span>
          <div>
            <Typography.Text strong>{t("console.composer.send")}</Typography.Text>
            <Typography.Paragraph>{t("console.chat.subtitle")}</Typography.Paragraph>
          </div>
          <SendOutlined aria-hidden="true" />
        </li>
      </ol>

      <div className="console-beginner-actions">
        {objective ? (
          <Button
            type="primary"
            icon={<EditOutlined />}
            onClick={() => onUseObjective(objective)}
          >
            {t("console.beginner.useObjective")}
          </Button>
        ) : null}
        <Button icon={<UploadOutlined />} onClick={onAddMaterials}>
          {t("console.chat.attachmentButton")}
        </Button>
      </div>

      <div className="console-beginner-prompts">
        <Typography.Text strong>{t("console.chat.examplesTitle")}</Typography.Text>
        <div>
          {prompts.map((prompt) => (
            <Button key={prompt} onClick={() => onUsePrompt(prompt)}>
              {prompt}
            </Button>
          ))}
        </div>
      </div>

      <div className="console-beginner-boundary">
        <Tag>{t("console.boundary.advisory")}</Tag>
        <Tag color="cyan">{t("console.boundary.evidence")}</Tag>
      </div>
    </section>
  );
}
