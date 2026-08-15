import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  InputNumber,
  List,
  Modal,
  Select,
  Space,
  Tag,
  Typography,
  message as antdMessage
} from "antd";
import {
  CloudUploadOutlined,
  ReloadOutlined,
  StopOutlined
} from "@ant-design/icons";
import {
  createCloudEvidenceAuthorization,
  getCaseEvidence,
  listCloudEvidenceAuthorizations,
  listCloudEvidenceTransfers,
  revokeCloudEvidenceAuthorization,
  type CloudEvidenceAuthorization,
  type CloudEvidenceAuthorizationPolicy,
  type CloudEvidenceDataCategory,
  type CloudEvidenceTransfer,
  type LoadedScenarioEvidence
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";

const CATEGORY_LABEL_KEYS: Record<CloudEvidenceDataCategory, I18nKey> = {
  security_log: "egress.category.securityLog",
  network_capture_text: "egress.category.networkCapture",
  host_triage_text: "egress.category.hostTriage",
  event_record_text: "egress.category.eventRecord",
  configuration_text: "egress.category.configuration",
  customer_note: "egress.category.customerNote",
  other_text: "egress.category.other"
};

interface CloudEvidenceEgressPanelProps {
  caseId: string;
}

function CloudEvidenceEgressPanel({ caseId }: CloudEvidenceEgressPanelProps) {
  const { locale, t } = useI18n();
  const [authorizations, setAuthorizations] = useState<CloudEvidenceAuthorization[]>(
    []
  );
  const [transfers, setTransfers] = useState<CloudEvidenceTransfer[]>([]);
  const [evidence, setEvidence] = useState<LoadedScenarioEvidence[]>([]);
  const [policy, setPolicy] = useState<CloudEvidenceAuthorizationPolicy | null>(
    null
  );
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [authorizationSource, setAuthorizationSource] = useState("");
  const [authorizationSourceRef, setAuthorizationSourceRef] = useState("");
  const [operatorLabel, setOperatorLabel] = useState("");
  const [categories, setCategories] = useState<CloudEvidenceDataCategory[]>([]);
  const [evidenceIds, setEvidenceIds] = useState<string[]>([]);
  const [ttlHours, setTtlHours] = useState(1);
  const generation = useRef(0);

  const refresh = async (expectedGeneration = generation.current) => {
    const [authorizationResponse, transferResponse, evidenceResponse] =
      await Promise.all([
        listCloudEvidenceAuthorizations(caseId),
        listCloudEvidenceTransfers(caseId),
        getCaseEvidence(caseId)
      ]);
    if (generation.current !== expectedGeneration) {
      return;
    }
    setAuthorizations(authorizationResponse.authorizations);
    setTransfers(transferResponse.transfers);
    setEvidence(evidenceResponse.evidence);
    setPolicy(authorizationResponse.policy);
  };

  useEffect(() => {
    const currentGeneration = generation.current + 1;
    generation.current = currentGeneration;
    let cancelled = false;
    setAuthorizations([]);
    setTransfers([]);
    setEvidence([]);
    setPolicy(null);
    setError(null);
    setLoading(true);
    void refresh(currentGeneration)
      .catch((currentError) => {
        if (!cancelled && generation.current === currentGeneration) {
          setError(
            currentError instanceof Error
              ? currentError.message
              : "Cloud Evidence authority refresh failed"
          );
        }
      })
      .finally(() => {
        if (!cancelled && generation.current === currentGeneration) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
      generation.current += 1;
    };
  }, [caseId]);

  const activeCount = authorizations.filter((item) => item.status === "active").length;
  const categoryOptions = useMemo(
    () =>
      (policy?.data_categories ?? Object.keys(CATEGORY_LABEL_KEYS)).map((value) => {
        const key = CATEGORY_LABEL_KEYS[value as CloudEvidenceDataCategory];
        return {
          value,
          label: key ? t(key) : String(value)
        };
      }),
    [policy, t]
  );
  const evidenceOptions = useMemo(
    () =>
      evidence.map((item) => ({
        value: item.evidence_id,
        label: `${item.evidence_id} · ${item.source_type} · ${item.original_filename}`
      })),
    [evidence]
  );

  const createAuthorization = async () => {
    const source = authorizationSource.trim();
    const sourceRef = authorizationSourceRef.trim();
    const label = operatorLabel.trim();
    if (!source || !sourceRef || !label || !categories.length || !evidenceIds.length) {
      setError(t("egress.required"));
      return;
    }
    const currentGeneration = generation.current;
    setCreating(true);
    setError(null);
    try {
      const created = await createCloudEvidenceAuthorization({
        case_id: caseId,
        authorization_source: source,
        authorization_source_ref: sourceRef,
        operator_label: label,
        allowed_data_categories: categories,
        allowed_evidence_ids: evidenceIds,
        expires_at: new Date(Date.now() + ttlHours * 60 * 60 * 1000).toISOString(),
        max_excerpt_bytes: policy?.max_excerpt_bytes ?? 3072,
        max_total_bytes: policy?.max_total_bytes ?? 65536
      });
      if (generation.current !== currentGeneration) {
        return;
      }
      setAuthorizations((current) => [
        created,
        ...current.filter(
          (item) => item.authorization_id !== created.authorization_id
        )
      ]);
      setAuthorizationSource("");
      setAuthorizationSourceRef("");
      setCategories([]);
      setEvidenceIds([]);
      antdMessage.success(
        t("egress.created", { authorizationId: created.authorization_id })
      );
    } catch (currentError) {
      if (generation.current === currentGeneration) {
        setError(
          currentError instanceof Error
            ? currentError.message
            : "Cloud Evidence authorization create failed"
        );
      }
    } finally {
      if (generation.current === currentGeneration) {
        setCreating(false);
      }
    }
  };

  const confirmRevoke = (authorization: CloudEvidenceAuthorization) => {
    Modal.confirm({
      title: t("egress.revokeTitle"),
      content: t("egress.revokeDescription"),
      okText: t("egress.revoke"),
      okButtonProps: { danger: true },
      cancelText: t("egress.cancel"),
      onOk: async () => {
        const currentGeneration = generation.current;
        setRevokingId(authorization.authorization_id);
        setError(null);
        try {
          const revoked = await revokeCloudEvidenceAuthorization(
            caseId,
            authorization.authorization_id,
            operatorLabel.trim() || authorization.operator_label,
            "Operator revoked authorization from AI Investigation Console."
          );
          if (generation.current !== currentGeneration) {
            return;
          }
          setAuthorizations((current) => [
            revoked,
            ...current.filter(
              (item) => item.authorization_id !== revoked.authorization_id
            )
          ]);
          antdMessage.success(
            t("egress.revoked", { authorizationId: revoked.authorization_id })
          );
        } catch (currentError) {
          if (generation.current === currentGeneration) {
            setError(
              currentError instanceof Error
                ? currentError.message
                : "Cloud Evidence authorization revoke failed"
            );
          }
          throw currentError;
        } finally {
          if (generation.current === currentGeneration) {
            setRevokingId(null);
          }
        }
      }
    });
  };

  return (
    <div className="panel" id="cloud-evidence-egress">
      <Space direction="vertical" className="full-width" size={12}>
        <div className="section-heading settings-heading">
          <div>
            <Typography.Title level={5}>
              Customer-authorized MiniMax Evidence Egress
            </Typography.Title>
            <Typography.Text type="secondary">
              {t("egress.summary", {
                activeCount,
                transferCount: transfers.length
              })}
            </Typography.Text>
          </div>
          <Button
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={() => {
              const currentGeneration = generation.current;
              setLoading(true);
              setError(null);
              void refresh(currentGeneration)
                .catch((currentError) => {
                  if (generation.current === currentGeneration) {
                    setError(
                      currentError instanceof Error
                        ? currentError.message
                        : "Cloud Evidence authority refresh failed"
                    );
                  }
                })
                .finally(() => {
                  if (generation.current === currentGeneration) {
                    setLoading(false);
                  }
                });
            }}
          >
            {t("egress.refresh")}
          </Button>
        </div>

        <Alert
          type="warning"
          showIcon
          message={t("egress.boundaryTitle")}
          description={t("egress.boundaryDescription")}
        />

        {error && (
          <Alert
            type="error"
            showIcon
            message="Cloud Evidence Egress error"
            description={error}
          />
        )}

        <Card size="small" title={t("egress.createTitle")}>
          <Space direction="vertical" className="full-width" size={8}>
            <Input
              value={authorizationSource}
              maxLength={2000}
              placeholder={t("egress.sourcePlaceholder")}
              onChange={(event) => setAuthorizationSource(event.target.value)}
            />
            <Input
              value={authorizationSourceRef}
              maxLength={2000}
              placeholder={t("egress.sourceRefPlaceholder")}
              onChange={(event) => setAuthorizationSourceRef(event.target.value)}
            />
            <Input
              value={operatorLabel}
              maxLength={2000}
              placeholder={t("egress.operatorPlaceholder")}
              onChange={(event) => setOperatorLabel(event.target.value)}
            />
            <Select
              mode="multiple"
              value={categories}
              options={categoryOptions}
              placeholder="Allowed data categories"
              onChange={(values) =>
                setCategories(values as CloudEvidenceDataCategory[])
              }
            />
            <Select
              mode="multiple"
              showSearch
              optionFilterProp="label"
              value={evidenceIds}
              options={evidenceOptions}
              placeholder="Existing current-Case Evidence IDs"
              onChange={setEvidenceIds}
            />
            <Space wrap>
              <Typography.Text>TTL hours</Typography.Text>
              <InputNumber
                min={1}
                max={24}
                precision={0}
                value={ttlHours}
                onChange={(value) => setTtlHours(value ?? 1)}
              />
              <Typography.Text type="secondary">
                quota: {policy?.max_excerpt_bytes ?? 3072} bytes/excerpt ·{" "}
                {policy?.max_total_bytes ?? 65536} bytes/authorization
              </Typography.Text>
            </Space>
            <Button
              type="primary"
              icon={<CloudUploadOutlined />}
              loading={creating}
              disabled={!evidence.length}
              onClick={() => void createAuthorization()}
            >
              {t("egress.create")}
            </Button>
          </Space>
        </Card>

        <Typography.Title level={5}>Authorization inspector</Typography.Title>
        {authorizations.length ? (
          <List
            grid={{ gutter: 12, xs: 1, xl: 2 }}
            dataSource={authorizations}
            renderItem={(item) => (
              <List.Item>
                <Card
                  size="small"
                  title={
                    <Space wrap>
                      <Typography.Text code>{item.authorization_id}</Typography.Text>
                      <Tag color={authorizationColor(item.status)}>{item.status}</Tag>
                    </Space>
                  }
                  extra={
                    item.status === "active" ? (
                      <Button
                        danger
                        size="small"
                        icon={<StopOutlined />}
                        loading={revokingId === item.authorization_id}
                        onClick={() => confirmRevoke(item)}
                      >
                        {t("egress.revoke")}
                      </Button>
                    ) : null
                  }
                >
                  <Space direction="vertical" size={4}>
                    <Typography.Text>
                      {item.authorization_source} · {item.authorization_source_ref}
                    </Typography.Text>
                    <Typography.Text type="secondary">
                      operator={item.operator_label} · self-declared / unauthenticated
                    </Typography.Text>
                    <Typography.Text type="secondary">
                      committed={item.bytes_committed} · remaining={item.remaining_bytes}{" "}
                      bytes · expires={formatDate(item.expires_at, locale)}
                    </Typography.Text>
                    <Space wrap>
                      {item.allowed_data_categories.map((category) => (
                        <Tag key={category}>{category}</Tag>
                      ))}
                    </Space>
                    <Typography.Paragraph
                      ellipsis={{
                        rows: 2,
                        expandable: true,
                        symbol: t("egress.expandEvidence")
                      }}
                      copyable
                    >
                      {item.allowed_evidence_ids.join(", ")}
                    </Typography.Paragraph>
                  </Space>
                </Card>
              </List.Item>
            )}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("egress.authorizationEmpty")}
          />
        )}

        <Typography.Title level={5}>Transfer inspector（metadata only）</Typography.Title>
        {transfers.length ? (
          <List
            dataSource={[...transfers].reverse()}
            renderItem={(item) => (
              <List.Item>
                <Space direction="vertical" size={2} className="full-width">
                  <Space wrap>
                    <Typography.Text code>{item.transfer_id}</Typography.Text>
                    <Tag color={transferColor(item.status)}>{item.status}</Tag>
                    <Tag>{item.data_category}</Tag>
                  </Space>
                  <Typography.Text>
                    {item.evidence_id} bytes [{item.byte_start},{" "}
                    {item.byte_start + item.byte_length})
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    run={item.run_id} · tool_call={item.tool_call_id} ·
                    excerpt_sha256={item.excerpt_sha256}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {t("egress.rawHidden")}
                  </Typography.Text>
                </Space>
              </List.Item>
            )}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("egress.transferEmpty")}
          />
        )}
      </Space>
    </div>
  );
}

function authorizationColor(status: string) {
  if (status === "active") {
    return "green";
  }
  if (status === "revoked") {
    return "red";
  }
  return "default";
}

function transferColor(status: string) {
  if (status === "sent") {
    return "green";
  }
  if (status === "outcome_unknown") {
    return "orange";
  }
  if (status === "sending") {
    return "blue";
  }
  return "default";
}

function formatDate(value: string, locale: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleString(locale);
}

export default CloudEvidenceEgressPanel;
