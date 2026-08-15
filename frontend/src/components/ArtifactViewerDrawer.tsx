import { Alert, Button, Descriptions, Drawer, Empty, Skeleton, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";
import {
  getCaseArtifact,
  type ArtifactViewRequest,
  type ArtifactViewResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";

interface ArtifactViewerDrawerProps {
  caseId: string;
  open: boolean;
  request: ArtifactViewRequest | null;
  onClose: () => void;
}

function ArtifactViewerDrawer({
  caseId,
  open,
  request,
  onClose
}: ArtifactViewerDrawerProps) {
  const { t } = useI18n();
  const [loading, setLoading] = useState(false);
  const [artifact, setArtifact] = useState<ArtifactViewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setArtifact(null);
    setError(null);
  }, [request, open]);

  const loadArtifact = async (offset = 0) => {
    if (!request) {
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const payload = await getCaseArtifact(caseId, { ...request, offset });
      setArtifact(payload);
    } catch (currentError) {
      setError(
        currentError instanceof Error
          ? currentError.message
          : "artifact viewer failed"
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <Drawer title={t("artifact.title")} width={820} open={open} onClose={onClose}>
      <Space direction="vertical" size={16} className="full-width">
        {request ? (
          <Descriptions column={1} size="small" className="path-table">
            <Descriptions.Item label="ref_type">
              <Tag>{request.ref_type}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="artifact">
              <Tag>{request.artifact}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="ref">
              <Typography.Text copyable className="path-text">
                {request.ref}
              </Typography.Text>
            </Descriptions.Item>
          </Descriptions>
        ) : (
          <Alert
            type="info"
            showIcon
            message={t("artifact.noneSelected")}
            description={t("artifact.noneSelectedDescription")}
          />
        )}

        <Button
          type="primary"
          onClick={() => void loadArtifact(0)}
          loading={loading}
          disabled={!request}
        >
          {t("artifact.open")}
        </Button>

        {error && (
          <Alert
            type="warning"
            showIcon
            message={t("artifact.failed")}
            description={error}
          />
        )}

        {loading ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : artifact ? (
          <ArtifactContent
            artifact={artifact}
            onNext={() => void loadArtifact(artifact.next_offset ?? 0)}
          />
        ) : (
          <Empty description={t("artifact.empty")} />
        )}
      </Space>
    </Drawer>
  );
}

function ArtifactContent({
  artifact,
  onNext
}: {
  artifact: ArtifactViewResponse;
  onNext: () => void;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="filename">{artifact.filename}</Descriptions.Item>
        <Descriptions.Item label="rel path">
          <Typography.Text copyable className="path-text">
            {artifact.rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="abs path">
          <Typography.Text copyable className="path-text">
            {artifact.abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="sha256">
          <Typography.Text copyable className="hash-text">
            {artifact.sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="range">
          offset {artifact.offset}, returned {artifact.returned_bytes}, size {artifact.size},
          limit {artifact.limit}
        </Descriptions.Item>
        <Descriptions.Item label="side_effects">
          <Typography.Text code>{JSON.stringify(artifact.side_effects)}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>

      <Space wrap>
        <Tag color={artifact.is_binary ? "orange" : "green"}>
          {artifact.is_binary ? "binary" : artifact.encoding || "text"}
        </Tag>
        {artifact.truncated && <Tag color="gold">truncated</Tag>}
        <Button size="small" onClick={() => void navigator.clipboard?.writeText(artifact.rel_path)}>
          {t("artifact.copyRelPath")}
        </Button>
      </Space>

      {artifact.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={t("artifact.warnings")}
          description={artifact.warnings.join("; ")}
        />
      )}

      {artifact.is_binary ? (
        <Alert
          type="info"
          showIcon
          message={t("artifact.binary")}
          description={t("artifact.binaryDescription")}
        />
      ) : (
        <pre className="command-text-block artifact-content-block">
          {artifact.content_text}
        </pre>
      )}

      {artifact.truncated && artifact.next_offset !== null && (
        <Button onClick={onNext}>{t("artifact.loadNext")}</Button>
      )}
    </Space>
  );
}

export default ArtifactViewerDrawer;
