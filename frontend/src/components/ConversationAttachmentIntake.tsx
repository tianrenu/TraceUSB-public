import { CloseOutlined } from "@ant-design/icons";
import { Button, Modal, Radio, Space, Typography } from "antd";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";

export type AttachmentUploadStatus = "queued" | "uploading" | "error";
export type AttachmentUploadMode = "staged" | "evidence_bundle";
export type ZipAttachmentIntent = "archive" | "evidence_bundle" | "yara_ruleset";

export interface AttachmentUploadItem {
  id: string;
  caseId: string;
  generation: number;
  file: File;
  mode: AttachmentUploadMode;
  zipIntent?: Exclude<ZipAttachmentIntent, "evidence_bundle">;
  status: AttachmentUploadStatus;
  error: string | null;
}

interface AttachmentUploadQueueProps {
  items: AttachmentUploadItem[];
  onRemove: (item: AttachmentUploadItem) => void;
}

export function AttachmentUploadQueue({
  items,
  onRemove
}: AttachmentUploadQueueProps) {
  const { t } = useI18n();
  return (
    <div className="console-attachment-upload-queue">
      <Typography.Text strong>
        {t("console.attachment.queueTitle", { count: items.length })}
      </Typography.Text>
      {items.map((item) => (
        <div className="console-attachment-upload-item" key={item.id}>
          <div className="console-attachment-upload-copy">
            <Typography.Text ellipsis={{ tooltip: item.file.name }}>
              {item.file.name}
            </Typography.Text>
            <Typography.Text type="secondary">
              {formatBytes(item.file.size)} ·{" "}
              {t(`console.attachment.queue.${item.status}` as I18nKey)}
            </Typography.Text>
            {item.error && (
              <Typography.Text type="danger">{item.error}</Typography.Text>
            )}
          </div>
          {item.status !== "uploading" && (
            <Button
              type="text"
              size="small"
              icon={<CloseOutlined />}
              aria-label={
                item.status === "queued"
                  ? t("console.attachment.cancelQueued", {
                      filename: item.file.name
                    })
                  : t("console.attachment.dismissFailed", {
                      filename: item.file.name
                    })
              }
              onClick={() => onRemove(item)}
            />
          )}
        </div>
      ))}
      {items.some((item) => item.status === "error") && (
        <Typography.Text type="secondary">
          {t("console.attachment.failureRecovery")}
        </Typography.Text>
      )}
    </div>
  );
}

interface ZipAttachmentIntentModalProps {
  open: boolean;
  filename: string;
  intent: ZipAttachmentIntent;
  onIntentChange: (intent: ZipAttachmentIntent) => void;
  onConfirm: () => void;
  onSkip: () => void;
}

export function ZipAttachmentIntentModal({
  open,
  filename,
  intent,
  onIntentChange,
  onConfirm,
  onSkip
}: ZipAttachmentIntentModalProps) {
  const { t } = useI18n();
  return (
    <Modal
      open={open}
      title={t("console.attachment.zipIntentTitle")}
      okText={t("console.attachment.zipIntentConfirm")}
      cancelText={t("console.attachment.zipIntentSkip")}
      onOk={onConfirm}
      onCancel={onSkip}
      destroyOnHidden
    >
      <Space direction="vertical" size="middle" className="console-zip-intent">
        <Typography.Text>
          {t("console.attachment.zipIntentQuestion", { filename })}
        </Typography.Text>
        <Radio.Group
          value={intent}
          onChange={(event) => onIntentChange(event.target.value as ZipAttachmentIntent)}
        >
          <Space direction="vertical">
            <Radio value="archive">
              <strong>{t("console.attachment.zipIntent.archive")}</strong>
              <span className="console-zip-intent-description">
                {t("console.attachment.zipIntent.archiveDescription")}
              </span>
            </Radio>
            <Radio value="evidence_bundle">
              <strong>{t("console.attachment.zipIntent.bundle")}</strong>
              <span className="console-zip-intent-description">
                {t("console.attachment.zipIntent.bundleDescription")}
              </span>
            </Radio>
            <Radio value="yara_ruleset">
              <strong>{t("console.attachment.zipIntent.ruleset")}</strong>
              <span className="console-zip-intent-description">
                {t("console.attachment.zipIntent.rulesetDescription")}
              </span>
            </Radio>
          </Space>
        </Radio.Group>
        <Typography.Text type="secondary">
          {t("console.attachment.zipIntentBoundary")}
        </Typography.Text>
      </Space>
    </Modal>
  );
}

function formatBytes(size: number): string {
  if (size < 1024) {
    return `${size} B`;
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KiB`;
  }
  return `${(size / (1024 * 1024)).toFixed(1)} MiB`;
}
