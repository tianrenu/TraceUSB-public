import { CheckOutlined, CloseOutlined, PlusOutlined } from "@ant-design/icons";
import { Button, Space, Tag, Typography } from "antd";
import type {
  AgentTurnMaterialRef,
  StagedAttachment
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";


export interface TurnMaterialSelection extends AgentTurnMaterialRef {
  label: string;
  status: StagedAttachment["status"] | "evidence";
}

type ConversationMaterialSurfaceProps =
  | {
      surface: "current-turn";
      items: TurnMaterialSelection[];
      disabled: boolean;
      onRemove: (item: TurnMaterialSelection) => void;
    }
  | {
      surface: "case-selector";
      attachments: StagedAttachment[];
      selectedIds: string[];
      onSelect: (attachment: StagedAttachment) => void;
    }
  | {
      surface: "turn-receipt";
      refs: AgentTurnMaterialRef[];
    };


export default function ConversationMaterialSurface(
  props: ConversationMaterialSurfaceProps
) {
  if (props.surface === "current-turn") {
    return <CurrentTurnMaterialTray {...props} />;
  }
  if (props.surface === "case-selector") {
    return <CaseMaterialSelector {...props} />;
  }
  return <TurnMaterialReceipt refs={props.refs} />;
}


export function CurrentTurnMaterialTray({
  items,
  disabled,
  onRemove
}: {
  items: TurnMaterialSelection[];
  disabled: boolean;
  onRemove: (item: TurnMaterialSelection) => void;
}) {
  const { t } = useI18n();
  if (!items.length) {
    return null;
  }
  return (
    <section
      className="console-current-turn-materials"
      aria-label={t("console.attachment.currentTurnTitle")}
    >
      <div className="console-current-turn-materials-heading">
        <div>
          <Typography.Text strong>
            {t("console.attachment.currentTurnTitle")}
          </Typography.Text>
          <Typography.Text type="secondary">
            {t("console.attachment.currentTurnDescription")}
          </Typography.Text>
        </div>
        <Tag color="geekblue">
          {t("console.attachment.currentTurnCount", { count: items.length })}
        </Tag>
      </div>
      <div className="console-current-turn-material-list">
        {items.map((item) => (
          <div
            className="console-current-turn-material-item"
            key={`${item.kind}:${item.id}`}
          >
            <Tag color={item.kind === "evidence" ? "green" : "blue"}>
              {item.label}
            </Tag>
            <Typography.Text type="secondary" code ellipsis={{ tooltip: item.id }}>
              {item.id}
            </Typography.Text>
            <Button
              type="text"
              size="small"
              icon={<CloseOutlined />}
              disabled={disabled}
              aria-label={t("console.attachment.removeFromTurn", {
                filename: item.label
              })}
              onClick={() => onRemove(item)}
            />
          </div>
        ))}
      </div>
    </section>
  );
}


export function CaseMaterialSelector({
  attachments,
  selectedIds,
  onSelect
}: {
  attachments: StagedAttachment[];
  selectedIds: string[];
  onSelect: (attachment: StagedAttachment) => void;
}) {
  const { t } = useI18n();
  const selected = new Set(selectedIds);
  return (
    <div className="console-case-material-selector">
      {attachments.map((attachment) => {
        const alreadySelected = selected.has(attachment.attachment_id);
        const selectable = isSelectableAttachment(attachment);
        return (
          <div
            className="console-case-material-selector-item"
            key={attachment.attachment_id}
          >
            <AttachmentStatusTag attachment={attachment} />
            <Button
              size="small"
              type={alreadySelected ? "default" : "link"}
              icon={alreadySelected ? <CheckOutlined /> : <PlusOutlined />}
              disabled={alreadySelected || !selectable}
              onClick={() => onSelect(attachment)}
            >
              {alreadySelected
                ? t("console.attachment.selectedForTurn")
                : t("console.attachment.addToTurn")}
            </Button>
          </div>
        );
      })}
    </div>
  );
}


export function TurnMaterialReceipt({ refs }: { refs: AgentTurnMaterialRef[] }) {
  const { t } = useI18n();
  if (!refs.length) {
    return null;
  }
  return (
    <div className="console-turn-material-receipt">
      <Typography.Text type="secondary">
        {t("console.attachment.turnReceipt", { count: refs.length })}
      </Typography.Text>
      <Space wrap size={[4, 4]}>
        {refs.map((ref) => (
          <Tag color={ref.kind === "evidence" ? "green" : "blue"} key={`${ref.kind}:${ref.id}`}>
            {ref.id}
          </Tag>
        ))}
      </Space>
    </div>
  );
}


function AttachmentStatusTag({ attachment }: { attachment: StagedAttachment }) {
  const { t } = useI18n();
  const evidenceSuffix = attachment.evidence_id
    ? ` · ${attachment.evidence_id}`
    : "";
  return (
    <Tag
      color={attachmentStatusColor(attachment.status)}
      title={attachmentGuidance(attachment, t)}
    >
      {attachment.original_filename} · {formatBytes(attachment.size)} ·{" "}
      {t(`console.attachment.status.${attachment.status}` as I18nKey)}
      {evidenceSuffix}
    </Tag>
  );
}


function isSelectableAttachment(attachment: StagedAttachment): boolean {
  return (
    attachment.status === "staged" ||
    attachment.status === "importing" ||
    attachment.status === "imported"
  );
}


function attachmentGuidance(
  attachment: StagedAttachment,
  t: ReturnType<typeof useI18n>["t"]
): string {
  if (attachment.status === "staged") {
    return t("console.attachment.awaitingImport");
  }
  if (attachment.status === "importing") {
    return t("console.attachment.importing");
  }
  if (attachment.status === "imported") {
    return attachment.evidence_id
      ? t("console.attachment.imported", { evidenceId: attachment.evidence_id })
      : t("console.attachment.importedMissing");
  }
  if (attachment.status === "outcome_unknown") {
    return t("console.attachment.unknown");
  }
  return attachment.error_code || t("console.attachment.invalid");
}


function attachmentStatusColor(status: StagedAttachment["status"]): string {
  if (status === "imported") {
    return "green";
  }
  if (status === "staged") {
    return "blue";
  }
  if (status === "importing") {
    return "gold";
  }
  return "red";
}


function formatBytes(value: number): string {
  if (value < 1024) {
    return `${value} B`;
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KiB`;
  }
  return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
}
