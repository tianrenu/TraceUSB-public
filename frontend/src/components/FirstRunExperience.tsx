import { useEffect, useMemo, useState } from "react";
import {
  ArrowRightOutlined,
  CheckCircleOutlined,
  CloudOutlined,
  DatabaseOutlined,
  FolderOpenOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SettingOutlined
} from "@ant-design/icons";
import {
  Alert,
  Button,
  Checkbox,
  Col,
  Form,
  Input,
  Row,
  Select,
  Skeleton,
  Space,
  Steps,
  Tag,
  Typography
} from "antd";
import {
  completeCaseBootstrap,
  createCase,
  getSystemReadiness,
  setActiveCase,
  type CompleteCaseBootstrapRequest,
  type CreateCaseRequest,
  type SystemReadinessResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";
import { useWorkspaceNavigation } from "../state/WorkspaceContext";
import { deriveActionPolicyPresentation } from "./actionPolicyPresentation";
import SafeReadErrorNotice from "./SafeReadErrorNotice";

interface FirstRunExperienceProps {
  loading?: boolean;
}

function FirstRunExperience({ loading = false }: FirstRunExperienceProps) {
  const { t } = useI18n();
  const { openWorkspace } = useWorkspaceNavigation();
  const {
    caseId,
    hasActiveCase,
    caseContextError,
    availableCases,
    refreshRuntimeSettings,
    setCaseId,
    caseBootstrapError,
    refreshCaseBootstrap,
    setPendingInvestigationObjective
  } = useCaseContext();
  const [createForm] = Form.useForm<CreateCaseRequest>();
  const [bootstrapForm] = Form.useForm<CompleteCaseBootstrapRequest>();
  const [readiness, setReadiness] = useState<SystemReadinessResponse | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState("");
  const [caseActionLoading, setCaseActionLoading] = useState(false);
  const [caseActionError, setCaseActionError] = useState<string | null>(null);
  const [caseActionSuccess, setCaseActionSuccess] = useState<string | null>(null);
  const [bootstrapSubmitting, setBootstrapSubmitting] = useState(false);
  const [bootstrapSubmitError, setBootstrapSubmitError] = useState<string | null>(
    null
  );

  const refreshReadiness = async () => {
    setReadinessLoading(true);
    setReadinessError(null);
    try {
      setReadiness(await getSystemReadiness());
    } catch (currentError) {
      setReadiness(null);
      setReadinessError(
        currentError instanceof Error
          ? currentError.message
          : t("firstRun.readiness.errorFallback")
      );
    } finally {
      setReadinessLoading(false);
    }
  };

  useEffect(() => {
    void refreshReadiness();
  }, []);

  useEffect(() => {
    const availableIds = new Set(availableCases.map((item) => item.case_id));
    if (caseId && availableIds.has(caseId)) {
      setSelectedCaseId(caseId);
      return;
    }
    setSelectedCaseId((current) =>
      current && availableIds.has(current)
        ? current
        : availableCases[0]?.case_id ?? ""
    );
  }, [availableCases, caseId]);

  const selectedCase = useMemo(
    () => availableCases.find((item) => item.case_id === selectedCaseId) ?? null,
    [availableCases, selectedCaseId]
  );

  const activateCase = async (nextCaseId: string) => {
    const settings = await setActiveCase(nextCaseId);
    const activeCaseId = settings.active_case_id;
    if (!activeCaseId || activeCaseId !== nextCaseId) {
      throw new Error(t("firstRun.case.activateMismatch"));
    }
    setCaseId(activeCaseId);
    await refreshRuntimeSettings();
    window.requestAnimationFrame(() => {
      document
        .getElementById("first-run-authorization")
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };

  const handleContinueCase = async () => {
    if (bootstrapSubmitting) {
      return;
    }
    if (!selectedCaseId) {
      setCaseActionError(t("firstRun.case.selectRequired"));
      return;
    }
    setCaseActionLoading(true);
    setCaseActionError(null);
    setCaseActionSuccess(null);
    try {
      await activateCase(selectedCaseId);
      setCaseActionSuccess(
        t("firstRun.case.continueSuccess", { caseId: selectedCaseId })
      );
    } catch (currentError) {
      setCaseActionError(
        currentError instanceof Error
          ? currentError.message
          : t("firstRun.case.continueFailed")
      );
    } finally {
      setCaseActionLoading(false);
    }
  };

  const handleCreateCase = async () => {
    if (bootstrapSubmitting) {
      return;
    }
    setCaseActionLoading(true);
    setCaseActionError(null);
    setCaseActionSuccess(null);
    try {
      const values = await createForm.validateFields();
      const created = await createCase({
        case_id: values.case_id.trim(),
        name: values.name.trim(),
        customer_name: values.customer_name.trim()
      });
      await activateCase(created.case_id);
      setSelectedCaseId(created.case_id);
      setCaseActionSuccess(
        t("firstRun.case.createSuccess", { caseId: created.case_id })
      );
    } catch (currentError) {
      setCaseActionError(
        currentError instanceof Error
          ? currentError.message
          : t("firstRun.case.createFailed")
      );
    } finally {
      setCaseActionLoading(false);
    }
  };

  const handleBootstrap = async () => {
    if (bootstrapSubmitting) {
      return;
    }
    if (!caseId) {
      setBootstrapSubmitError(t("firstRun.case.selectRequired"));
      return;
    }
    const targetCaseId = caseId;
    setBootstrapSubmitting(true);
    setBootstrapSubmitError(null);
    try {
      const values = await bootstrapForm.validateFields();
      const response = await completeCaseBootstrap(targetCaseId, {
        operator_label: values.operator_label.trim(),
        authorization_basis: values.authorization_basis.trim(),
        authorized_target_scope: values.authorized_target_scope.trim(),
        investigation_objective: values.investigation_objective.trim(),
        authorization_confirmed: true
      });
      if (
        response.case_id !== targetCaseId ||
        !response.completed ||
        response.status !== "completed"
      ) {
        throw new Error(t("firstRun.authorization.authorityMismatch"));
      }
      await refreshCaseBootstrap();
      if (
        !setPendingInvestigationObjective(
          targetCaseId,
          values.investigation_objective
        )
      ) {
        throw new Error(t("firstRun.authorization.caseChanged"));
      }
      openWorkspace("ai-investigation-console");
    } catch (currentError) {
      setBootstrapSubmitError(
        currentError instanceof Error
          ? currentError.message
          : t("firstRun.authorization.submitFailed")
      );
    } finally {
      setBootstrapSubmitting(false);
    }
  };

  if (loading) {
    return (
      <section
        className="page-section first-run-loading"
        id="ai-investigation-console"
        aria-busy="true"
      >
        <div className="panel">
          <Skeleton active title paragraph={{ rows: 8 }} />
        </div>
      </section>
    );
  }

  const caseAuthorityUnavailable = Boolean(caseContextError);
  const currentStep = caseAuthorityUnavailable
    ? 0
    : hasActiveCase
      ? 2
      : readiness
        ? 1
        : 0;
  const policyPresentation = deriveActionPolicyPresentation(
    readiness?.action_policy.profile ?? "unknown"
  );
  const policyLabel = t(policyPresentation.labelKey);
  const heroTitle = caseAuthorityUnavailable
    ? t("firstRun.titleRecovery")
    : hasActiveCase
      ? t("firstRun.titleActive")
      : t("firstRun.title");
  const heroDescription = caseAuthorityUnavailable
    ? t("firstRun.descriptionRecovery")
    : hasActiveCase
      ? t("firstRun.descriptionActive", { caseId })
      : availableCases.length > 0
        ? t("firstRun.descriptionAvailable")
        : t("firstRun.description");

  return (
    <section className="page-section first-run-shell" id="ai-investigation-console">
      <div className="first-run-hero">
        <div className="first-run-copy">
          <Tag color="cyan" className="first-run-badge">
            {t("firstRun.badge")}
          </Tag>
          <Typography.Title level={1}>{heroTitle}</Typography.Title>
          <Typography.Paragraph className="first-run-lead">
            {heroDescription}
          </Typography.Paragraph>
          <Steps
            className="first-run-steps"
            current={currentStep}
            responsive
            items={[
              { title: t("firstRun.step.environment") },
              { title: t("firstRun.step.case") },
              { title: t("firstRun.step.authorization") },
              { title: t("firstRun.step.evidenceConsole") }
            ]}
          />
          {caseContextError && (
            <SafeReadErrorNotice
              title={t("firstRun.settingsError")}
              description={t("firstRun.settingsErrorDescription")}
              rawError={caseContextError}
              technicalDetailsLabel={t("console.recovery.technicalDetails")}
              retryLabel={t("firstRun.retry")}
              onRetry={() => void refreshRuntimeSettings()}
            />
          )}
        </div>
        <div className="first-run-signal" aria-label={t("firstRun.boundaryTitle")}>
          <div className="first-run-signal-orbit" aria-hidden="true">
            <SafetyCertificateOutlined />
          </div>
          <Typography.Text className="first-run-signal-label">
            {t("firstRun.boundaryTitle")}
          </Typography.Text>
          <Typography.Text className="first-run-signal-copy">
            {t("firstRun.boundaryDescription")}
          </Typography.Text>
        </div>
      </div>

      <div className="panel first-run-readiness" aria-busy={readinessLoading}>
        <div className="first-run-section-heading">
          <div>
            <Typography.Text className="section-kicker">
              {t("firstRun.readiness.eyebrow")}
            </Typography.Text>
            <Typography.Title level={3}>
              {t("firstRun.readiness.title")}
            </Typography.Title>
            <Typography.Paragraph type="secondary">
              {t("firstRun.readiness.description")}
            </Typography.Paragraph>
          </div>
          <Button
            icon={<ReloadOutlined />}
            loading={readinessLoading}
            onClick={() => void refreshReadiness()}
          >
            {t("firstRun.readiness.refresh")}
          </Button>
        </div>
        {readinessError && (
          <SafeReadErrorNotice
            title={t("firstRun.readiness.failed")}
            description={t("firstRun.readiness.failedDescription")}
            rawError={readinessError}
            technicalDetailsLabel={t("console.recovery.technicalDetails")}
            retryLabel={t("firstRun.readiness.refresh")}
            onRetry={() => void refreshReadiness()}
            retrying={readinessLoading}
          />
        )}
        {readinessLoading && !readiness ? (
          <Skeleton active paragraph={{ rows: 2 }} />
        ) : (
          <div className="first-run-readiness-grid">
            <ReadinessSignal
              label={t("firstRun.readiness.runtime")}
              value={
                readiness?.runtime.is_embedded
                  ? t("firstRun.readiness.embedded")
                  : readiness?.runtime.runtime_kind ??
                    t("firstRun.readiness.unavailable")
              }
              status={readiness?.runtime.status}
            />
            <ReadinessSignal
              label={t("firstRun.readiness.manifest")}
              value={
                readiness?.manifest.verified
                  ? t("firstRun.readiness.verified")
                  : readiness?.manifest.status ??
                    t("firstRun.readiness.unavailable")
              }
              status={
                readiness?.manifest.verified ? "pass" : readiness?.manifest.status
              }
            />
            <ReadinessSignal
              label={t("firstRun.readiness.admin")}
              value={
                readiness?.admin.is_admin
                  ? t("firstRun.readiness.adminReady")
                  : t("firstRun.readiness.adminLimited")
              }
              status={readiness?.admin.is_admin ? "pass" : "warning"}
            />
            <ReadinessSignal
              label={t("firstRun.readiness.minimax")}
              value={
                readiness?.minimax.configured
                  ? t("firstRun.readiness.configured")
                  : t("firstRun.readiness.offline")
              }
              status={readiness?.minimax.configured ? "pass" : "warning"}
            />
            <ReadinessSignal
              label={t("firstRun.readiness.policy")}
              value={policyLabel}
              status={
                readiness && policyPresentation.tone === "controlled"
                  ? "pass"
                  : "warning"
              }
            />
          </div>
        )}
      </div>

      <div className="first-run-case-stage">
        <div className="first-run-section-heading">
          <div>
            <Typography.Text className="section-kicker">
              {t("firstRun.case.eyebrow")}
            </Typography.Text>
            <Typography.Title level={3}>{t("firstRun.case.title")}</Typography.Title>
            <Typography.Paragraph type="secondary">
              {t("firstRun.case.description")}
            </Typography.Paragraph>
          </div>
          {caseId && (
            <Tag color="blue" className="first-run-active-case">
              {t("firstRun.case.active")}: {caseId}
            </Tag>
          )}
        </div>
        {(caseActionError || caseActionSuccess) && (
          <Alert
            type={caseActionError ? "error" : "success"}
            showIcon
            message={
              caseActionError
                ? t("firstRun.case.actionFailed")
                : t("firstRun.case.actionComplete")
            }
            description={caseActionError ?? caseActionSuccess}
            closable
            onClose={() => {
              setCaseActionError(null);
              setCaseActionSuccess(null);
            }}
          />
        )}
        {caseAuthorityUnavailable && (
          <Alert
            type="warning"
            showIcon
            message={t("firstRun.case.actionsDisabled")}
          />
        )}
        <Row gutter={[18, 18]}>
          <Col xs={24} xl={12}>
            <article className="first-run-path first-run-path-primary">
              <span className="first-run-step">01</span>
              <FolderOpenOutlined />
              <Typography.Title level={4}>
                {t("firstRun.case.continueTitle")}
              </Typography.Title>
              <Typography.Paragraph>
                {t("firstRun.case.continueDescription")}
              </Typography.Paragraph>
              <Select
                className="first-run-case-select"
                value={selectedCaseId || undefined}
                placeholder={t("firstRun.case.selectPlaceholder")}
                disabled={
                  caseAuthorityUnavailable || bootstrapSubmitting || caseActionLoading
                }
                onChange={setSelectedCaseId}
                options={availableCases.map((item) => ({
                  value: item.case_id,
                  label: `${item.name} · ${item.case_id}`
                }))}
                notFoundContent={t("firstRun.case.empty")}
              />
              {selectedCase && (
                <Typography.Text type="secondary" className="first-run-case-meta">
                  {selectedCase.customer_name || t("firstRun.case.noCustomer")}
                </Typography.Text>
              )}
              <Button
                type="primary"
                icon={<CheckCircleOutlined />}
                disabled={
                  caseAuthorityUnavailable || !selectedCaseId || bootstrapSubmitting
                }
                loading={caseActionLoading}
                onClick={() => void handleContinueCase()}
              >
                {t("firstRun.case.continueAction")}
              </Button>
            </article>
          </Col>
          <Col xs={24} xl={12}>
            <article className="first-run-path first-run-create-card">
              <span className="first-run-step">02</span>
              <PlusOutlined />
              <Typography.Title level={4}>
                {t("firstRun.case.createTitle")}
              </Typography.Title>
              <Typography.Paragraph>
                {t("firstRun.case.createDescription")}
              </Typography.Paragraph>
              <Form
                form={createForm}
                layout="vertical"
                disabled={
                  caseAuthorityUnavailable || bootstrapSubmitting || caseActionLoading
                }
                initialValues={{
                  case_id: suggestedCaseId(),
                  name: t("firstRun.case.defaultName"),
                  customer_name: ""
                }}
              >
                <Row gutter={12}>
                  <Col xs={24} lg={10}>
                    <Form.Item
                      name="case_id"
                      label={t("firstRun.case.idLabel")}
                      rules={[
                        {
                          required: true,
                          message: t("firstRun.case.idRequired")
                        }
                      ]}
                    >
                      <Input maxLength={96} autoComplete="off" />
                    </Form.Item>
                  </Col>
                  <Col xs={24} lg={7}>
                    <Form.Item
                      name="name"
                      label={t("firstRun.case.nameLabel")}
                      rules={[
                        {
                          required: true,
                          message: t("firstRun.case.nameRequired")
                        }
                      ]}
                    >
                      <Input maxLength={160} autoComplete="off" />
                    </Form.Item>
                  </Col>
                  <Col xs={24} lg={7}>
                    <Form.Item
                      name="customer_name"
                      label={t("firstRun.case.customerLabel")}
                    >
                      <Input
                        maxLength={160}
                        autoComplete="organization"
                        placeholder={t("firstRun.case.customerPlaceholder")}
                      />
                    </Form.Item>
                  </Col>
                </Row>
                <Button
                  icon={<PlusOutlined />}
                  disabled={caseAuthorityUnavailable || bootstrapSubmitting}
                  loading={caseActionLoading}
                  onClick={() => void handleCreateCase()}
                >
                  {t("firstRun.case.createAction")}
                </Button>
              </Form>
            </article>
          </Col>
          <Col xs={24} md={12}>
            <article className="first-run-path first-run-path-compact">
              <span className="first-run-step">03</span>
              <DatabaseOutlined />
              <Typography.Title level={4}>
                {t("firstRun.syntheticTitle")}
              </Typography.Title>
              <Typography.Paragraph>
                {t("firstRun.syntheticDescription")}
              </Typography.Paragraph>
              <Button
                type="link"
                disabled={caseAuthorityUnavailable}
                onClick={() => openWorkspace("scenario-import")}
              >
                {t("firstRun.syntheticLink")} <ArrowRightOutlined />
              </Button>
            </article>
          </Col>
          <Col xs={24} md={12}>
            <article className="first-run-path first-run-path-compact">
              <span className="first-run-step">04</span>
              <SettingOutlined />
              <Typography.Title level={4}>
                {t("firstRun.restoreTitle")}
              </Typography.Title>
              <Typography.Paragraph>
                {t("firstRun.restoreDescription")}
              </Typography.Paragraph>
              <Button
                type="link"
                disabled={caseAuthorityUnavailable}
                onClick={() => openWorkspace("settings")}
              >
                {t("firstRun.restoreLink")} <ArrowRightOutlined />
              </Button>
            </article>
          </Col>
        </Row>
      </div>

      {hasActiveCase && (
        <div
          className="panel first-run-authorization"
          id="first-run-authorization"
        >
          <div className="first-run-section-heading">
            <div>
              <Typography.Text className="section-kicker">
                {t("firstRun.authorization.eyebrow")}
              </Typography.Text>
              <Typography.Title level={3}>
                {t("firstRun.authorization.title")}
              </Typography.Title>
              <Typography.Paragraph type="secondary">
                {t("firstRun.authorization.description")}
              </Typography.Paragraph>
            </div>
            <Space direction="vertical" align="end" size={4}>
              <Tag
                color={
                  policyPresentation.tone === "warning"
                    ? "orange"
                    : policyPresentation.tone === "controlled"
                      ? "gold"
                      : "default"
                }
              >
                {t("firstRun.readiness.policy")}: {policyLabel}
              </Tag>
              <Typography.Text type="secondary">
                {t(policyPresentation.descriptionKey)}
              </Typography.Text>
            </Space>
          </div>
          {caseBootstrapError && (
            <SafeReadErrorNotice
              title={t("firstRun.authorization.readFailed")}
              description={t("firstRun.authorization.readFailedDescription")}
              rawError={caseBootstrapError}
              technicalDetailsLabel={t("console.recovery.technicalDetails")}
              retryLabel={t("firstRun.retry")}
              onRetry={() => void refreshCaseBootstrap()}
            />
          )}
          {bootstrapSubmitError && (
            <Alert
              type="error"
              showIcon
              message={t("firstRun.authorization.submitFailed")}
              description={bootstrapSubmitError}
              closable
              onClose={() => setBootstrapSubmitError(null)}
            />
          )}
          <Form
            form={bootstrapForm}
            layout="vertical"
            className="first-run-authorization-form"
            initialValues={{
              operator_label: t("firstRun.authorization.operatorDefault"),
              authorization_basis: "",
              authorized_target_scope: "",
              investigation_objective: "",
              authorization_confirmed: false
            }}
          >
            <Row gutter={16}>
              <Col xs={24} lg={8}>
                <Form.Item
                  name="operator_label"
                  label={t("firstRun.authorization.operatorLabel")}
                  rules={[
                    {
                      required: true,
                      message: t("firstRun.authorization.operatorRequired")
                    }
                  ]}
                >
                  <Input
                    maxLength={120}
                    autoComplete="name"
                    placeholder={t("firstRun.authorization.operatorPlaceholder")}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} lg={16}>
                <Form.Item
                  name="authorization_basis"
                  label={t("firstRun.authorization.basisLabel")}
                  rules={[
                    {
                      required: true,
                      message: t("firstRun.authorization.basisRequired")
                    }
                  ]}
                >
                  <Input
                    maxLength={1000}
                    placeholder={t("firstRun.authorization.basisPlaceholder")}
                  />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={16}>
              <Col xs={24} lg={12}>
                <Form.Item
                  name="authorized_target_scope"
                  label={t("firstRun.authorization.scopeLabel")}
                  rules={[
                    {
                      required: true,
                      message: t("firstRun.authorization.scopeRequired")
                    }
                  ]}
                >
                  <Input.TextArea
                    rows={4}
                    maxLength={4000}
                    showCount
                    placeholder={t("firstRun.authorization.scopePlaceholder")}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} lg={12}>
                <Form.Item
                  name="investigation_objective"
                  label={t("firstRun.authorization.objectiveLabel")}
                  rules={[
                    {
                      required: true,
                      message: t("firstRun.authorization.objectiveRequired")
                    }
                  ]}
                >
                  <Input.TextArea
                    rows={4}
                    maxLength={4000}
                    showCount
                    placeholder={t("firstRun.authorization.objectivePlaceholder")}
                  />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item
              name="authorization_confirmed"
              valuePropName="checked"
              rules={[
                {
                  validator: (_, value) =>
                    value
                      ? Promise.resolve()
                      : Promise.reject(
                          new Error(t("firstRun.authorization.confirmRequired"))
                        )
                }
              ]}
            >
              <Checkbox>{t("firstRun.authorization.confirmLabel")}</Checkbox>
            </Form.Item>
            <Alert
              type="info"
              showIcon
              icon={<CloudOutlined />}
              message={t("firstRun.authorization.noUploadTitle")}
              description={t("firstRun.authorization.noUploadDescription")}
            />
            <div className="first-run-authorization-actions">
              <Button
                icon={<DatabaseOutlined />}
                disabled={bootstrapSubmitting}
                onClick={() => openWorkspace("log-import")}
              >
                {t("firstRun.authorization.addEvidence")}
              </Button>
              <Button
                type="primary"
                size="large"
                icon={<ArrowRightOutlined />}
                loading={bootstrapSubmitting}
                onClick={() => void handleBootstrap()}
              >
                {t("firstRun.authorization.enterConsole")}
              </Button>
            </div>
          </Form>
        </div>
      )}
    </section>
  );
}

function ReadinessSignal({
  label,
  value,
  status
}: {
  label: string;
  value: string;
  status?: string;
}) {
  const color =
    status === "ready" || status === "pass"
      ? "green"
      : status === "error" || status === "invalid"
        ? "red"
        : "gold";
  return (
    <div className="first-run-readiness-signal">
      <Typography.Text type="secondary">{label}</Typography.Text>
      <Tag color={color}>{value}</Tag>
    </div>
  );
}

function suggestedCaseId(): string {
  const now = new Date();
  const date = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0")
  ].join("");
  const time = [
    String(now.getHours()).padStart(2, "0"),
    String(now.getMinutes()).padStart(2, "0"),
    String(now.getSeconds()).padStart(2, "0")
  ].join("");
  return `CASE-${date}-${time}`;
}

export default FirstRunExperience;
