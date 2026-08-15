import { CheckCircleOutlined, CloseCircleOutlined } from "@ant-design/icons";
import { Button, Descriptions, Space, Tag, Typography } from "antd";
import { useState } from "react";
import type { ArtifactViewRequest, CommandResult } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import ArtifactViewerDrawer from "./ArtifactViewerDrawer";

interface CommandOutputProps {
  result: CommandResult;
}

function PathText({ value }: { value: string }) {
  return (
    <Typography.Text copyable className="path-text">
      {value || "-"}
    </Typography.Text>
  );
}

function CommandOutput({ result }: CommandOutputProps) {
  const { t } = useI18n();
  const succeeded = result.exit_code === 0;
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(null);

  const openArtifact = (request: ArtifactViewRequest) => {
    setArtifactRequest(request);
    setArtifactOpen(true);
  };

  return (
    <div className="command-output">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("command.outputTitle")}</Typography.Title>
        <Space wrap>
          <Tag color={succeeded ? "green" : "red"}>
            {succeeded ? <CheckCircleOutlined /> : <CloseCircleOutlined />}{" "}
            exit_code {result.exit_code}
          </Tag>
          <Tag color="blue">{result.evidence_id}</Tag>
        </Space>
      </div>

      <Space wrap className="command-output-actions">
        <Button
          size="small"
          onClick={() =>
            openArtifact({
              ref_type: "command",
              ref: result.command_id,
              artifact: "stdout"
            })
          }
        >
          {t("command.openStdout")}
        </Button>
        <Button
          size="small"
          onClick={() =>
            openArtifact({
              ref_type: "command",
              ref: result.command_id,
              artifact: "stderr"
            })
          }
        >
          {t("command.openStderr")}
        </Button>
        <Button
          size="small"
          onClick={() =>
            openArtifact({
              ref_type: "command",
              ref: result.command_id,
              artifact: "evidence"
            })
          }
        >
          {t("command.openCommandEvidence")}
        </Button>
      </Space>

      <Descriptions bordered column={1} size="middle" className="path-table">
        <Descriptions.Item label="command_id">
          <Typography.Text copyable>{result.command_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="shell_type">
          <Tag>{result.shell_type}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="command_text">
          <pre className="command-text-block">{result.command_text}</pre>
        </Descriptions.Item>
        <Descriptions.Item label="started_at">
          {result.started_at}
        </Descriptions.Item>
        <Descriptions.Item label="finished_at">
          {result.finished_at}
        </Descriptions.Item>
        <Descriptions.Item label="output_sha256">
          <Typography.Text copyable className="hash-text">
            {result.output_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="stdout rel path">
          <PathText value={result.stdout_rel_path} />
        </Descriptions.Item>
        <Descriptions.Item label="stdout abs path">
          <PathText value={result.stdout_abs_path} />
        </Descriptions.Item>
        <Descriptions.Item label="stderr rel path">
          <PathText value={result.stderr_rel_path} />
        </Descriptions.Item>
        <Descriptions.Item label="stderr abs path">
          <PathText value={result.stderr_abs_path} />
        </Descriptions.Item>
        <Descriptions.Item label="evidence rel path">
          <PathText value={result.evidence_rel_path} />
        </Descriptions.Item>
        <Descriptions.Item label="evidence abs path">
          <PathText value={result.evidence_abs_path} />
        </Descriptions.Item>
        <Descriptions.Item label="cwd">
          <PathText value={result.cwd_abs} />
        </Descriptions.Item>
      </Descriptions>

      <Typography.Paragraph type="secondary" className="command-output-note">
        {t("command.outputBoundary")}
      </Typography.Paragraph>

      <ArtifactViewerDrawer
        caseId={result.case_id}
        open={artifactOpen}
        request={artifactRequest}
        onClose={() => setArtifactOpen(false)}
      />
    </div>
  );
}

export default CommandOutput;
