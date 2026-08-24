import { Alert, Button, Space, Typography } from "antd";
import { safeReadDiagnostic } from "./recoveryPresentation";

interface SafeReadErrorNoticeProps {
  title: string;
  description: string;
  rawError?: string | null;
  technicalDetailsLabel: string;
  retryLabel?: string;
  onRetry?: () => void;
  retrying?: boolean;
  className?: string;
}

export default function SafeReadErrorNotice({
  title,
  description,
  rawError,
  technicalDetailsLabel,
  retryLabel,
  onRetry,
  retrying = false,
  className
}: SafeReadErrorNoticeProps) {
  return (
    <Alert
      type="warning"
      showIcon
      className={className}
      message={title}
      description={
        <Space direction="vertical" size={6} className="safe-read-error-copy">
          <Typography.Text>{description}</Typography.Text>
          <details className="safe-read-error-details">
            <summary>{technicalDetailsLabel}</summary>
            <Typography.Text code>{safeReadDiagnostic(rawError)}</Typography.Text>
          </details>
        </Space>
      }
      action={
        onRetry && retryLabel ? (
          <Button size="small" loading={retrying} onClick={onRetry}>
            {retryLabel}
          </Button>
        ) : undefined
      }
    />
  );
}
