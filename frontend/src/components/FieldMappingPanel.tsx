import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  Row,
  Select,
  Skeleton,
  Space,
  Table,
  Tag,
  Typography,
  message
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ApiOutlined, SaveOutlined } from "@ant-design/icons";
import {
  applyFieldMapping,
  getCaseEvidence,
  getMappingTemplate,
  getMappingSchema,
  listBuiltinMappingTemplates,
  listMappingTemplates,
  previewFieldMapping,
  saveMappingTemplate,
  suggestFieldMapping,
  type BuiltinMappingTemplateRecord,
  type LoadedScenarioEvidence,
  type MappingFieldSuggestion,
  type MappingApplyResponse,
  type MappingPreviewResponse,
  type MappingRequest,
  type MappingSchemaResponse,
  type MappingSuggestResponse,
  type MappingSourceSchema,
  type MappingSourceType,
  type MappingTransformConfig,
  type MappingTransformType,
  type MappingTemplateRecord,
  type MappingTemplateRequest
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

interface MappingTransformFormValue {
  type?: MappingTransformType;
  source_column?: string;
  source_columns?: string;
  pattern?: string;
  group?: string;
  separator?: string;
  index?: string;
  mapping_json?: string;
  default?: string;
}

interface FieldMappingFormValues {
  evidence_id?: string;
  target_source_type?: MappingSourceType;
  timezone?: string;
  time_format?: string;
  column_map?: Record<string, string>;
  transforms?: Record<string, MappingTransformFormValue>;
}

interface CanonicalFieldRow {
  field: string;
  required: boolean;
  optional: boolean;
}

const targetSourceOptions: { value: MappingSourceType; label: string }[] = [
  { value: "firewall_log", label: "firewall_log" },
  { value: "router_nat", label: "router_nat" },
  { value: "dhcp_inventory", label: "dhcp_inventory" }
];

const transformTypeOptions: { value: MappingTransformType; label: string }[] = [
  { value: "regex_extract", label: "regex_extract" },
  { value: "split_part", label: "split_part" },
  { value: "merge", label: "merge" },
  { value: "value_map", label: "value_map" }
];

const natControlledTypes = new Set<string>([
  "firewall_log",
  "router_nat",
  "dhcp_inventory"
]);

function FieldMappingPanel() {
  const { t } = useI18n();
  const { caseId } = useCaseContext();
  const [form] = Form.useForm<FieldMappingFormValues>();
  const selectedTarget = Form.useWatch("target_source_type", form);
  const selectedEvidenceId = Form.useWatch("evidence_id", form);
  const [mappingSchema, setMappingSchema] = useState<MappingSchemaResponse | null>(null);
  const [evidenceRows, setEvidenceRows] = useState<LoadedScenarioEvidence[]>([]);
  const [schemaLoading, setSchemaLoading] = useState(false);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [previewResult, setPreviewResult] = useState<MappingPreviewResponse | null>(null);
  const [applyResult, setApplyResult] = useState<MappingApplyResponse | null>(null);
  const [mappingError, setMappingError] = useState<string | null>(null);
  const activeCaseRef = useRef(caseId);
  const schemaRequestSeq = useRef(0);
  const evidenceRequestSeq = useRef(0);
  const previewRequestSeq = useRef(0);
  const applyRequestSeq = useRef(0);
  const suggestRequestSeq = useRef(0);
  const templateRequestSeq = useRef(0);
  const builtinTemplateRequestSeq = useRef(0);
  const [templateRows, setTemplateRows] = useState<MappingTemplateRecord[]>([]);
  const [templateLoading, setTemplateLoading] = useState(false);
  const [templateSaving, setTemplateSaving] = useState(false);
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | undefined>();
  const [templateName, setTemplateName] = useState("");
  const [templateSaveResult, setTemplateSaveResult] = useState<MappingTemplateRecord | null>(null);
  const [builtinTemplateRows, setBuiltinTemplateRows] = useState<BuiltinMappingTemplateRecord[]>([]);
  const [builtinTemplateLoading, setBuiltinTemplateLoading] = useState(false);
  const [selectedBuiltinTemplateId, setSelectedBuiltinTemplateId] = useState<string | undefined>();
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [suggestResult, setSuggestResult] = useState<MappingSuggestResponse | null>(null);

  const loadMappingSchema = useCallback(async () => {
    const requestSeq = schemaRequestSeq.current + 1;
    schemaRequestSeq.current = requestSeq;
    setSchemaLoading(true);
    try {
      const payload = await getMappingSchema();
      if (schemaRequestSeq.current !== requestSeq) {
        return;
      }
      setMappingSchema(payload);
      if (!form.getFieldValue("target_source_type")) {
        form.setFieldsValue({ target_source_type: "firewall_log", timezone: "+08:00" });
      }
    } catch (currentError) {
      if (schemaRequestSeq.current !== requestSeq) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping schema request failed"
      );
    } finally {
      if (schemaRequestSeq.current === requestSeq) {
        setSchemaLoading(false);
      }
    }
  }, [form]);

  const loadEvidenceForCase = useCallback(async (currentCaseId: string) => {
    const requestSeq = evidenceRequestSeq.current + 1;
    evidenceRequestSeq.current = requestSeq;
    const requestCaseId = currentCaseId;
    setEvidenceLoading(true);
    try {
      const payload = await getCaseEvidence(requestCaseId);
      if (
        evidenceRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setEvidenceRows(sortEvidenceForMapping(payload.evidence));
    } catch (currentError) {
      if (
        evidenceRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "case evidence request failed"
      );
    } finally {
      if (
        evidenceRequestSeq.current === requestSeq &&
        activeCaseRef.current === requestCaseId
      ) {
        setEvidenceLoading(false);
      }
    }
  }, []);

  const loadTemplatesForCase = useCallback(async (currentCaseId: string) => {
    const requestSeq = templateRequestSeq.current + 1;
    templateRequestSeq.current = requestSeq;
    const requestCaseId = currentCaseId;
    setTemplateLoading(true);
    try {
      const payload = await listMappingTemplates(requestCaseId);
      if (
        templateRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setTemplateRows(payload.templates);
    } catch (currentError) {
      if (
        templateRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping template list failed"
      );
    } finally {
      if (
        templateRequestSeq.current === requestSeq &&
        activeCaseRef.current === requestCaseId
      ) {
        setTemplateLoading(false);
      }
    }
  }, []);

  const loadBuiltinTemplates = useCallback(async () => {
    const requestSeq = builtinTemplateRequestSeq.current + 1;
    builtinTemplateRequestSeq.current = requestSeq;
    setBuiltinTemplateLoading(true);
    try {
      const payload = await listBuiltinMappingTemplates();
      if (builtinTemplateRequestSeq.current !== requestSeq) {
        return;
      }
      setBuiltinTemplateRows(payload.templates);
    } catch (currentError) {
      if (builtinTemplateRequestSeq.current !== requestSeq) {
        return;
      }
      setMappingError(
        currentError instanceof Error
          ? currentError.message
          : "built-in mapping template list failed"
      );
    } finally {
      if (builtinTemplateRequestSeq.current === requestSeq) {
        setBuiltinTemplateLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadMappingSchema();
    void loadBuiltinTemplates();
  }, [loadMappingSchema, loadBuiltinTemplates]);

  useEffect(() => {
    activeCaseRef.current = caseId;
    previewRequestSeq.current += 1;
    applyRequestSeq.current += 1;
    suggestRequestSeq.current += 1;
    templateRequestSeq.current += 1;
    form.resetFields();
    form.setFieldsValue({ target_source_type: "firewall_log", timezone: "+08:00" });
    setPreviewLoading(false);
    setApplyLoading(false);
    setSuggestLoading(false);
    setTemplateLoading(false);
    setTemplateSaving(false);
    setPreviewResult(null);
    setApplyResult(null);
    setSuggestResult(null);
    setMappingError(null);
    setEvidenceRows([]);
    setTemplateRows([]);
    setSelectedTemplateId(undefined);
    setSelectedBuiltinTemplateId(undefined);
    setTemplateSaveResult(null);
    setTemplateName("");
    void loadEvidenceForCase(caseId);
    void loadTemplatesForCase(caseId);
  }, [caseId, form, loadEvidenceForCase, loadTemplatesForCase]);

  const selectedSchema =
    selectedTarget && mappingSchema ? mappingSchema.source_types[selectedTarget] : null;

  const fieldRows = useMemo(
    () => buildCanonicalFieldRows(selectedSchema),
    [selectedSchema]
  );

  const evidenceOptions = useMemo(
    () =>
      evidenceRows.map((item) => ({
        value: item.evidence_id,
        searchText: [
          item.evidence_id,
          item.source_type,
          item.original_filename,
          item.stored_rel_path
        ].join(" "),
        label: (
          <Space direction="vertical" size={0}>
            <Space wrap>
              <Typography.Text strong>{item.evidence_id}</Typography.Text>
              <Tag>{item.source_type}</Tag>
              {natControlledTypes.has(item.source_type) ? <Tag color="gold">controlled</Tag> : null}
            </Space>
            <Typography.Text type="secondary" className="path-text">
              {item.original_filename} · {item.stored_rel_path}
            </Typography.Text>
          </Space>
        )
      })),
    [evidenceRows]
  );

  const templateOptions = useMemo(
    () =>
      templateRows.map((item) => ({
        value: item.template_id,
        searchText: [
          item.template_id,
          item.name,
          item.target_source_type,
          item.template_rel_path
        ].join(" "),
        label: (
          <Space direction="vertical" size={0}>
            <Space wrap>
              <Typography.Text strong>{item.name}</Typography.Text>
              <Tag>{item.target_source_type}</Tag>
            </Space>
            <Typography.Text type="secondary" className="path-text">
              {item.template_id} · {item.template_rel_path}
            </Typography.Text>
          </Space>
        )
      })),
    [templateRows]
  );

  const builtinTemplateOptions = useMemo(
    () =>
      builtinTemplateRows.map((item) => ({
        value: item.template_id,
        searchText: [
          item.template_id,
          item.name,
          item.target_source_type,
          item.sample_basis
        ].join(" "),
        label: (
          <Space direction="vertical" size={0}>
            <Space wrap>
              <Typography.Text strong>{item.name}</Typography.Text>
              <Tag>{item.target_source_type}</Tag>
              <Tag color="orange">verified_vendor=false</Tag>
              <Tag color="gold">{t("mapping.notVendorCertified")}</Tag>
            </Space>
            <Typography.Text type="secondary" className="path-text">
              {item.template_id} · {item.sample_basis}
            </Typography.Text>
          </Space>
        )
      })),
    [builtinTemplateRows, t]
  );

  const applyDisabled =
    !previewResult ||
    previewResult.missing_required_fields.length > 0 ||
    previewResult.missing_source_columns.length > 0 ||
    previewResult.unknown_canonical_fields.length > 0 ||
    applyLoading;

  const clearResultsAfterEdit = () => {
    previewRequestSeq.current += 1;
    applyRequestSeq.current += 1;
    suggestRequestSeq.current += 1;
    setPreviewLoading(false);
    setApplyLoading(false);
    setPreviewResult(null);
    setApplyResult(null);
    setSuggestResult(null);
    setMappingError(null);
  };

  const saveCurrentTemplate = async () => {
    const requestCaseId = caseId;
    setTemplateSaving(true);
    setMappingError(null);
    try {
      const values = form.getFieldsValue(true);
      const requestPayload = buildMappingTemplateRequest(
        values,
        templateName,
        t("mapping.targetRequired"),
        t("mapping.templateNameRequired"),
        t("mapping.templateContentRequired"),
        t("mapping.valueMapObjectRequired")
      );
      const payload = await saveMappingTemplate(requestCaseId, requestPayload);
      if (activeCaseRef.current !== requestCaseId) {
        return;
      }
      setTemplateSaveResult(payload);
      setSelectedTemplateId(payload.template_id);
      setTemplateName(payload.name);
      message.success(
        t("mapping.templateSaved", { templateId: payload.template_id })
      );
      await loadTemplatesForCase(requestCaseId);
    } catch (currentError) {
      if (activeCaseRef.current !== requestCaseId) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping template save failed"
      );
    } finally {
      if (activeCaseRef.current === requestCaseId) {
        setTemplateSaving(false);
      }
    }
  };

  const applySelectedTemplate = async () => {
    if (!selectedTemplateId) {
      setMappingError(t("mapping.templateRequired"));
      return;
    }
    const requestCaseId = caseId;
    setMappingError(null);
    try {
      const payload = await getMappingTemplate(requestCaseId, selectedTemplateId);
      if (activeCaseRef.current !== requestCaseId) {
        return;
      }
      form.setFieldsValue({
        target_source_type: payload.target_source_type,
        timezone: payload.constants?.timezone ?? "",
        time_format: payload.time_format ?? "",
        column_map: payload.column_map,
        transforms: transformConfigsToFormValues(payload.transforms)
      });
      setTemplateName(payload.name);
      setPreviewResult(null);
      setApplyResult(null);
      setTemplateSaveResult(null);
      message.success(
        t("mapping.templateApplied", { templateId: payload.template_id })
      );
    } catch (currentError) {
      if (activeCaseRef.current !== requestCaseId) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping template apply failed"
      );
    }
  };

  const applySelectedBuiltinTemplate = () => {
    if (!selectedBuiltinTemplateId) {
      setMappingError(t("mapping.builtinRequired"));
      return;
    }
    const payload = builtinTemplateRows.find(
      (item) => item.template_id === selectedBuiltinTemplateId
    );
    if (!payload) {
      setMappingError(t("mapping.builtinUnavailable"));
      return;
    }
    form.setFieldsValue({
      target_source_type: payload.target_source_type,
      timezone: payload.constants?.timezone ?? "",
      time_format: payload.time_format ?? "",
      column_map: payload.column_map,
      transforms: {}
    });
    setTemplateName(payload.name);
    setPreviewResult(null);
    setApplyResult(null);
    setTemplateSaveResult(null);
    setMappingError(null);
    message.success(
      t("mapping.templateApplied", { templateId: payload.template_id })
    );
  };

  const runHeaderAssist = async () => {
    const currentEvidenceId = selectedEvidenceId?.trim();
    if (!currentEvidenceId) {
      setMappingError(t("mapping.evidenceBeforeAssist"));
      return;
    }
    const requestSeq = suggestRequestSeq.current + 1;
    suggestRequestSeq.current = requestSeq;
    const requestCaseId = caseId;
    setSuggestLoading(true);
    setMappingError(null);
    try {
      const payload = await suggestFieldMapping(requestCaseId, {
        evidence_id: currentEvidenceId,
        preview_limit: 20
      });
      if (
        suggestRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      form.setFieldsValue({
        target_source_type:
          payload.suggested_target_source_type ??
          form.getFieldValue("target_source_type") ??
          "firewall_log",
        timezone: payload.constants?.timezone ?? "",
        time_format: payload.time_format ?? "",
        column_map: payload.column_map,
        transforms: {}
      });
      setSuggestResult(payload);
      setPreviewResult(null);
      setApplyResult(null);
      setTemplateSaveResult(null);
      setMappingError(null);
      message.success(t("mapping.assistPrefilled"));
    } catch (currentError) {
      if (
        suggestRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping suggest failed"
      );
    } finally {
      if (
        suggestRequestSeq.current === requestSeq &&
        activeCaseRef.current === requestCaseId
      ) {
        setSuggestLoading(false);
      }
    }
  };

  const runPreview = async () => {
    const requestSeq = previewRequestSeq.current + 1;
    previewRequestSeq.current = requestSeq;
    const requestCaseId = caseId;
    setPreviewLoading(true);
    setMappingError(null);
    setApplyResult(null);
    try {
      const values = await form.validateFields();
      const requestPayload = buildMappingRequest(
        values,
        t("mapping.requestRequired"),
        t("mapping.valueMapObjectRequired")
      );
      const payload = await previewFieldMapping(requestCaseId, requestPayload);
      if (
        previewRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setPreviewResult(payload);
      message.success(t("mapping.previewComplete"));
    } catch (currentError) {
      if (
        previewRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping preview failed"
      );
    } finally {
      if (
        previewRequestSeq.current === requestSeq &&
        activeCaseRef.current === requestCaseId
      ) {
        setPreviewLoading(false);
      }
    }
  };

  const runApply = async () => {
    if (applyDisabled) {
      return;
    }
    const requestSeq = applyRequestSeq.current + 1;
    applyRequestSeq.current = requestSeq;
    const requestCaseId = caseId;
    setApplyLoading(true);
    setMappingError(null);
    try {
      const values = await form.validateFields();
      const requestPayload = buildMappingRequest(
        values,
        t("mapping.requestRequired"),
        t("mapping.valueMapObjectRequired")
      );
      const payload = await applyFieldMapping(requestCaseId, requestPayload);
      if (
        applyRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setApplyResult(payload);
      message.success(
        t("mapping.profileWritten", { profileId: payload.profile_id })
      );
    } catch (currentError) {
      if (
        applyRequestSeq.current !== requestSeq ||
        activeCaseRef.current !== requestCaseId
      ) {
        return;
      }
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping apply failed"
      );
    } finally {
      if (
        applyRequestSeq.current === requestSeq &&
        activeCaseRef.current === requestCaseId
      ) {
        setApplyLoading(false);
      }
    }
  };

  if (schemaLoading && !mappingSchema) {
    return (
      <div className="panel log-import-result-panel">
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  return (
    <Space direction="vertical" size={16} className="full-width">
      <Alert
        type="info"
        showIcon
        message={t("mapping.title")}
        description={t("mapping.description")}
      />

      {mappingError && (
        <Alert
          type="warning"
          showIcon
          message={t("mapping.failed")}
          description={mappingError}
        />
      )}

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={9}>
          <div className="panel log-import-control-panel">
            <Form
              form={form}
              layout="vertical"
              onValuesChange={clearResultsAfterEdit}
              initialValues={{
                target_source_type: "firewall_log",
                timezone: "+08:00"
              }}
            >
              <Space direction="vertical" size={16} className="full-width">
                <Descriptions bordered column={1} size="small" className="path-table">
                  <Descriptions.Item label="Active Case">
                    <Typography.Text copyable>{caseId}</Typography.Text>
                  </Descriptions.Item>
                  <Descriptions.Item label="Schema Version">
                    {mappingSchema?.canonical_schema_version ?? "unloaded"}
                  </Descriptions.Item>
                </Descriptions>

                <Alert
                  type="warning"
                  showIcon
                  message={t("mapping.builtinTitle")}
                  description={t("mapping.builtinDescription")}
                />

                <Space direction="vertical" size={8} className="full-width">
                  <Select
                    allowClear
                    showSearch
                    value={selectedBuiltinTemplateId}
                    loading={builtinTemplateLoading}
                    options={builtinTemplateOptions}
                    onChange={(value) => setSelectedBuiltinTemplateId(value)}
                    filterOption={(input, option) =>
                      String((option as { searchText?: string } | undefined)?.searchText ?? "")
                        .toLowerCase()
                        .includes(input.toLowerCase())
                    }
                    placeholder={t("mapping.builtinPlaceholder")}
                    notFoundContent={t("mapping.builtinEmpty")}
                  />
                  <Space wrap>
                    <Button
                      icon={<ApiOutlined />}
                      disabled={!selectedBuiltinTemplateId}
                      onClick={applySelectedBuiltinTemplate}
                    >
                      Apply Built-in Template
                    </Button>
                    <Button
                      onClick={() => void loadBuiltinTemplates()}
                      loading={builtinTemplateLoading}
                    >
                      {t("mapping.refreshBuiltin")}
                    </Button>
                  </Space>
                </Space>

                <Alert
                  type="info"
                  showIcon
                  message={t("mapping.applyTemplateTitle")}
                  description={t("mapping.applyTemplateDescription")}
                />

                <Space direction="vertical" size={8} className="full-width">
                  <Select
                    allowClear
                    showSearch
                    value={selectedTemplateId}
                    loading={templateLoading}
                    options={templateOptions}
                    onChange={(value) => setSelectedTemplateId(value)}
                    filterOption={(input, option) =>
                      String((option as { searchText?: string } | undefined)?.searchText ?? "")
                        .toLowerCase()
                        .includes(input.toLowerCase())
                    }
                    placeholder={t("mapping.templatePlaceholder")}
                    notFoundContent={t("mapping.templateEmpty")}
                  />
                  <Space wrap>
                    <Button
                      icon={<ApiOutlined />}
                      disabled={!selectedTemplateId}
                      onClick={() => void applySelectedTemplate()}
                    >
                      Apply Template
                    </Button>
                    <Button
                      onClick={() => void loadTemplatesForCase(caseId)}
                      loading={templateLoading}
                    >
                      {t("mapping.refreshTemplates")}
                    </Button>
                  </Space>
                </Space>

                <Form.Item
                  label={t("mapping.sourceEvidence")}
                  name="evidence_id"
                  rules={[
                    {
                      required: true,
                      message: t("mapping.sourceEvidenceRequired")
                    }
                  ]}
                >
                  <Select
                    showSearch
                    loading={evidenceLoading}
                    options={evidenceOptions}
                    filterOption={(input, option) =>
                      String((option as { searchText?: string } | undefined)?.searchText ?? "")
                        .toLowerCase()
                        .includes(input.toLowerCase())
                    }
                    placeholder={t("mapping.sourceEvidencePlaceholder")}
                    notFoundContent={t("mapping.sourceEvidenceEmpty")}
                  />
                </Form.Item>

                <Alert
                  type="info"
                  showIcon
                  message={t("mapping.assistTitle")}
                  description={t("mapping.assistDescription")}
                />

                <Button
                  icon={<ApiOutlined />}
                  loading={suggestLoading}
                  disabled={!selectedEvidenceId}
                  onClick={() => void runHeaderAssist()}
                >
                  Header Assist
                </Button>

                <Form.Item
                  label="Target Source Type"
                  name="target_source_type"
                  rules={[
                    {
                      required: true,
                      message: t("mapping.targetRequired")
                    }
                  ]}
                >
                  <Select options={targetSourceOptions} />
                </Form.Item>

                <Form.Item label="timezone" name="timezone">
                  <Input placeholder="+08:00" />
                </Form.Item>

                <Form.Item label="time_format" name="time_format">
                  <Input placeholder="%Y/%m/%d %H:%M:%S" />
                </Form.Item>

                <CanonicalFieldTable rows={fieldRows} />

                <Space wrap>
                  <Button
                    type="primary"
                    icon={<ApiOutlined />}
                    loading={previewLoading}
                    onClick={runPreview}
                  >
                    Preview
                  </Button>
                  <Button
                    icon={<SaveOutlined />}
                    loading={applyLoading}
                    disabled={applyDisabled}
                    onClick={runApply}
                  >
                    Apply Mapping
                  </Button>
                </Space>

                <Space direction="vertical" size={8} className="full-width">
                  <Input
                    value={templateName}
                    onChange={(event) => setTemplateName(event.target.value)}
                    placeholder={t("mapping.templateNamePlaceholder")}
                  />
                  <Button
                    icon={<SaveOutlined />}
                    loading={templateSaving}
                    onClick={() => void saveCurrentTemplate()}
                  >
                    {t("mapping.saveTemplate")}
                  </Button>
                </Space>
              </Space>
            </Form>
          </div>
        </Col>
        <Col xs={24} xl={15}>
          <Space direction="vertical" size={16} className="full-width">
            <MappingValidationSummary result={previewResult} />
            {suggestResult ? <HeaderAssistResultView result={suggestResult} /> : null}
            <TransformPreviewDiff result={previewResult} />
            <MappingPreviewTable result={previewResult} />
            {applyResult ? <MappingApplyResultView result={applyResult} /> : null}
            {templateSaveResult ? <MappingTemplateSaveResultView result={templateSaveResult} /> : null}
          </Space>
        </Col>
      </Row>
    </Space>
  );
}

function HeaderAssistResultView({ result }: { result: MappingSuggestResponse }) {
  const { t } = useI18n();
  const topCandidate = result.candidate_source_types[0];
  const columns: ColumnsType<MappingFieldSuggestion> = [
    {
      title: "Canonical Field",
      dataIndex: "canonical_field",
      key: "canonical_field",
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>
    },
    {
      title: "Source Column",
      dataIndex: "source_column",
      key: "source_column"
    },
    {
      title: "Confidence",
      dataIndex: "confidence",
      key: "confidence",
      render: (value: string) => (
        <Tag color={value === "high" ? "green" : value === "medium" ? "gold" : "blue"}>
          {value}
        </Tag>
      )
    },
    {
      title: "Matched By",
      dataIndex: "matched_by",
      key: "matched_by"
    }
  ];

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Header Assist Result</Typography.Title>
        <Space wrap>
          <Tag color={result.suggested_target_source_type ? "blue" : "default"}>
            {result.suggested_target_source_type ?? "no suggestion"}
          </Tag>
          <Tag color={result.suggested_confidence === "high" ? "green" : "gold"}>
            {result.suggested_confidence}
          </Tag>
        </Space>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("mapping.assistTitle")}
        description={t("mapping.assistDescription")}
      />
      <Descriptions bordered column={1} size="small" className="path-table">
        <Descriptions.Item label="Source Evidence ID">
          <Typography.Text copyable>{result.source_evidence_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Schema Version">
          {result.canonical_schema_version}
        </Descriptions.Item>
        <Descriptions.Item label="Matched Required">
          {topCandidate
            ? `${topCandidate.matched_required_count}/${topCandidate.required_count}`
            : "0/0"}
        </Descriptions.Item>
        <Descriptions.Item label="Side Effects">
          <Space wrap>
            <Tag>writes_case_db={String(result.side_effects.writes_case_db)}</Tag>
            <Tag>writes_files={String(result.side_effects.writes_files)}</Tag>
            <Tag>writes_audit={String(result.side_effects.writes_audit)}</Tag>
            <Tag>calls_llm={String(result.side_effects.calls_llm)}</Tag>
          </Space>
        </Descriptions.Item>
      </Descriptions>
      {result.warnings.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message="Header Assist Warnings"
          description={result.warnings.join(" ")}
        />
      ) : null}
      <Table
        size="small"
        rowKey={(row) => `${row.canonical_field}:${row.source_column}`}
        columns={columns}
        dataSource={result.field_suggestions}
        pagination={false}
        scroll={{ x: 720 }}
      />
      {result.unmatched_source_columns.length > 0 ? (
        <Alert
          type="info"
          showIcon
          className="workbench-alert"
          message="Unmatched Source Columns"
          description={
            <Space wrap>
              {result.unmatched_source_columns.map((column) => (
                <Tag key={column}>{column}</Tag>
              ))}
            </Space>
          }
        />
      ) : null}
    </div>
  );
}

function CanonicalFieldTable({ rows }: { rows: CanonicalFieldRow[] }) {
  const { t } = useI18n();
  const columns: ColumnsType<CanonicalFieldRow> = [
    {
      title: "Canonical Field",
      dataIndex: "field",
      key: "field",
      width: 220,
      render: (value: string, record) => (
        <Space wrap>
          <Typography.Text code>{value}</Typography.Text>
          {record.required ? <Tag color="red">required</Tag> : <Tag>optional</Tag>}
        </Space>
      )
    },
    {
      title: "Source CSV Column",
      dataIndex: "field",
      key: "source_column",
      width: 240,
      render: (value: string) => (
        <Form.Item name={["column_map", value]} noStyle>
          <Input placeholder={`source column for ${value}`} />
        </Form.Item>
      )
    },
    {
      title: "Transform Type",
      dataIndex: "field",
      key: "transform_type",
      width: 190,
      render: (value: string) => (
        <Form.Item name={["transforms", value, "type"]} noStyle>
          <Select
            allowClear
            options={transformTypeOptions}
            placeholder="regex_extract / split_part / merge / value_map"
          />
        </Form.Item>
      )
    },
    {
      title: "Transform Params",
      dataIndex: "field",
      key: "transform_params",
      width: 360,
      render: (value: string) => (
        <Space direction="vertical" size={6} className="full-width">
          <Form.Item name={["transforms", value, "source_column"]} noStyle>
            <Input placeholder="Transform Source Column" />
          </Form.Item>
          <Form.Item name={["transforms", value, "source_columns"]} noStyle>
            <Input placeholder="Transform Source Columns for merge, comma-separated" />
          </Form.Item>
          <Space.Compact block>
            <Form.Item name={["transforms", value, "separator"]} noStyle>
              <Input placeholder="separator" />
            </Form.Item>
            <Form.Item name={["transforms", value, "index"]} noStyle>
              <Input placeholder="index" />
            </Form.Item>
          </Space.Compact>
          <Space.Compact block>
            <Form.Item name={["transforms", value, "pattern"]} noStyle>
              <Input placeholder="regex pattern" />
            </Form.Item>
            <Form.Item name={["transforms", value, "group"]} noStyle>
              <Input placeholder="group" />
            </Form.Item>
          </Space.Compact>
          <Form.Item name={["transforms", value, "mapping_json"]} noStyle>
            <Input.TextArea
              autoSize={{ minRows: 1, maxRows: 4 }}
              placeholder={t("mapping.valueMapPlaceholder")}
            />
          </Form.Item>
          <Form.Item name={["transforms", value, "default"]} noStyle>
            <Input placeholder="value_map default" />
          </Form.Item>
        </Space>
      )
    }
  ];

  if (rows.length === 0) {
    return <Empty description={t("mapping.schemaEmpty")} />;
  }

  return (
    <Table
      size="small"
      rowKey="field"
      columns={columns}
      dataSource={rows}
      pagination={false}
      scroll={{ x: 1120 }}
    />
  );
}

function MappingApplyResultView({ result }: { result: MappingApplyResponse }) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Mapping Apply Result</Typography.Title>
        <Space wrap>
          <Tag color="green">{result.profile_id}</Tag>
          <Tag>{result.row_count} rows</Tag>
          <Tag>{result.audit.action_type}</Tag>
        </Space>
      </div>
      <Alert
        type="success"
        showIcon
        className="workbench-alert"
        message="Derived normalized CSV"
        description={t("mapping.derivedDescription")}
      />
      <Descriptions bordered column={1} size="small" className="path-table">
        <Descriptions.Item label={t("mapping.sourceEvidenceId")}>
          <Typography.Text copyable>{result.lineage.source_evidence_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized Rel Path">
          <Typography.Text copyable className="path-text">
            {result.normalized_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile Rel Path">
          <Typography.Text copyable className="path-text">
            {result.profile_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized Abs Path">
          <Typography.Text copyable className="path-text">
            {result.normalized_abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile Abs Path">
          <Typography.Text copyable className="path-text">
            {result.profile_abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized SHA256">
          <Typography.Text copyable className="hash-text">
            {result.normalized_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile SHA256">
          <Typography.Text copyable className="hash-text">
            {result.profile_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Audit ID">
          <Typography.Text copyable>{result.audit.audit_id ?? "-"}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Typography.Text type="secondary">
        {t("mapping.natTraceHint")}
      </Typography.Text>
    </div>
  );
}

function MappingTemplateSaveResultView({ result }: { result: MappingTemplateRecord }) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Mapping Template Saved</Typography.Title>
        <Space wrap>
          <Tag color="green">{result.template_id}</Tag>
          <Tag>{result.target_source_type}</Tag>
          {result.audit?.action_type ? <Tag>{result.audit.action_type}</Tag> : null}
        </Space>
      </div>
      <Alert
        type="success"
        showIcon
        className="workbench-alert"
        message="Case-local Mapping Template"
        description={t("mapping.savedTemplateDescription")}
      />
      <Descriptions bordered column={1} size="small" className="path-table">
        <Descriptions.Item label="Template ID">
          <Typography.Text copyable>{result.template_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Template Rel Path">
          <Typography.Text copyable className="path-text">
            {result.template_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Template Abs Path">
          <Typography.Text copyable className="path-text">
            {result.template_abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Template SHA256">
          <Typography.Text copyable className="hash-text">
            {result.template_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Audit ID">
          <Typography.Text copyable>{result.audit?.audit_id ?? "-"}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
    </div>
  );
}

function MappingValidationSummary({ result }: { result: MappingPreviewResponse | null }) {
  const { t } = useI18n();
  if (!result) {
    return (
      <div className="panel">
        <Empty description={t("mapping.previewFirst")} />
      </div>
    );
  }

  const hasBlockingIssues =
    result.missing_required_fields.length > 0 ||
    result.missing_source_columns.length > 0 ||
    result.unknown_canonical_fields.length > 0;

  return (
    <Space direction="vertical" size={12} className="full-width">
      <Alert
        type={hasBlockingIssues ? "warning" : "success"}
        showIcon
        message="Mapping Preview Summary"
        description={`${result.row_count_previewed}/${result.row_count_total} rows previewed`}
      />
      <ValidationTags label="missing_required_fields" values={result.missing_required_fields} color="red" />
      <ValidationTags label="missing_source_columns" values={result.missing_source_columns} color="orange" />
      <ValidationTags label="unknown_canonical_fields" values={result.unknown_canonical_fields} color="red" />
      <ValidationTags label="unmapped_source_columns" values={result.unmapped_source_columns} color="blue" />
      {result.time_parse_warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="time_parse_warnings"
          description={
            <pre className="markdown-preview log-preview">
              {JSON.stringify(result.time_parse_warnings, null, 2)}
            </pre>
          }
        />
      )}
    </Space>
  );
}

function TransformPreviewDiff({ result }: { result: MappingPreviewResponse | null }) {
  const { t } = useI18n();
  if (!result) {
    return null;
  }

  const previewColumns: ColumnsType<MappingPreviewResponse["transform_preview"][number]> = [
    {
      title: "Line",
      dataIndex: "line_number",
      key: "line_number",
      width: 80
    },
    {
      title: "Canonical Field",
      dataIndex: "canonical_field",
      key: "canonical_field",
      width: 180,
      render: (value: string) => <Typography.Text code>{value}</Typography.Text>
    },
    {
      title: "Transform Type",
      dataIndex: "transform_type",
      key: "transform_type",
      width: 160,
      render: (value: string) => <Tag color="blue">{value}</Tag>
    },
    {
      title: "Input",
      dataIndex: "input",
      key: "input",
      render: (value: Record<string, string>) => (
        <pre className="markdown-preview log-preview">
          {JSON.stringify(value, null, 2)}
        </pre>
      )
    },
    {
      title: "Output",
      dataIndex: "output",
      key: "output",
      render: (value: string) => <Typography.Text>{value}</Typography.Text>
    }
  ];

  return (
    <Space direction="vertical" size={12} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Transform Preview Diff</Typography.Title>
          <Tag>{result.transform_preview.length}</Tag>
        </div>
        {result.transform_preview.length > 0 ? (
          <Table
            size="small"
            rowKey={(row, index) =>
              `${row.line_number}:${row.canonical_field}:${row.transform_type}:${index}`
            }
            columns={previewColumns}
            dataSource={result.transform_preview}
            pagination={false}
            scroll={{ x: 920 }}
          />
        ) : (
          <Empty description={t("mapping.transformDiffEmpty")} />
        )}
      </div>

      {result.transform_warnings.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          message="transform_warnings"
          description={
            <pre className="markdown-preview log-preview">
              {JSON.stringify(result.transform_warnings, null, 2)}
            </pre>
          }
        />
      ) : null}
    </Space>
  );
}

function ValidationTags({
  label,
  values,
  color
}: {
  label: string;
  values: string[];
  color: string;
}) {
  if (values.length === 0) {
    return null;
  }

  return (
    <Alert
      type={color === "red" || color === "orange" ? "warning" : "info"}
      showIcon
      message={label}
      description={
        <Space wrap>
          {values.map((value) => (
            <Tag key={value} color={color}>
              {value}
            </Tag>
          ))}
        </Space>
      }
    />
  );
}

function MappingPreviewTable({ result }: { result: MappingPreviewResponse | null }) {
  const { t } = useI18n();
  if (!result) {
    return null;
  }

  const rows = result.preview_rows;
  if (rows.length === 0) {
    return (
      <div className="panel">
        <Empty description={t("mapping.previewRowsEmpty")} />
      </div>
    );
  }

  const keys = Array.from(
    rows.reduce<Set<string>>((current, row) => {
      Object.keys(row).forEach((key) => current.add(key));
      return current;
    }, new Set<string>())
  );
  const columns: ColumnsType<Record<string, unknown>> = keys.map((key) => ({
    title: key,
    dataIndex: key,
    key,
    render: (value: unknown) => (
      <Typography.Text className="path-text">
        {value === null || value === undefined ? "" : String(value)}
      </Typography.Text>
    )
  }));

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Normalized Preview Rows</Typography.Title>
        <Tag>{result.target_source_type}</Tag>
      </div>
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        rowKey={(_, index) => String(index)}
        pagination={false}
        scroll={{ x: Math.max(keys.length * 180, 720) }}
      />
    </div>
  );
}

function buildCanonicalFieldRows(schema: MappingSourceSchema | null): CanonicalFieldRow[] {
  if (!schema) {
    return [];
  }

  return schema.normalized_csv_fields.map((field) => ({
    field,
    required: schema.required_for_import.includes(field),
    optional: schema.optional.includes(field)
  }));
}

function buildMappingRequest(
  values: FieldMappingFormValues,
  requiredMessage: string,
  valueMapObjectMessage: string
): MappingRequest {
  const evidenceId = values.evidence_id?.trim();
  const targetSourceType = values.target_source_type;
  if (!evidenceId || !targetSourceType) {
    throw new Error(requiredMessage);
  }

  const columnMap = Object.fromEntries(
    Object.entries(values.column_map ?? {})
      .map(([field, sourceColumn]) => [field, sourceColumn.trim()])
      .filter(([, sourceColumn]) => sourceColumn.length > 0)
  );
  const constants: Record<string, string> = {};
  const timezone = values.timezone?.trim();
  if (timezone) {
    constants.timezone = timezone;
  }

  const timeFormat = values.time_format?.trim();
  const transforms = buildTransformRequest(
    values.transforms,
    valueMapObjectMessage
  );
  return {
    evidence_id: evidenceId,
    target_source_type: targetSourceType,
    column_map: columnMap,
    constants,
    transforms,
    time_format: timeFormat || undefined,
    preview_limit: 20
  };
}

function buildMappingTemplateRequest(
  values: FieldMappingFormValues,
  templateName: string,
  targetRequiredMessage: string,
  nameRequiredMessage: string,
  contentRequiredMessage: string,
  valueMapObjectMessage: string
): MappingTemplateRequest {
  const targetSourceType = values.target_source_type;
  if (!targetSourceType) {
    throw new Error(targetRequiredMessage);
  }
  const name = templateName.trim();
  if (!name) {
    throw new Error(nameRequiredMessage);
  }
  const columnMap = Object.fromEntries(
    Object.entries(values.column_map ?? {})
      .map(([field, sourceColumn]) => [field, sourceColumn.trim()])
      .filter(([, sourceColumn]) => sourceColumn.length > 0)
  );
  const constants: Record<string, string> = {};
  const timezone = values.timezone?.trim();
  if (timezone) {
    constants.timezone = timezone;
  }
  const transforms = buildTransformRequest(
    values.transforms,
    valueMapObjectMessage
  );
  if (
    Object.keys(columnMap).length === 0 &&
    Object.keys(constants).length === 0 &&
    Object.keys(transforms).length === 0
  ) {
    throw new Error(contentRequiredMessage);
  }
  const timeFormat = values.time_format?.trim();
  return {
    name,
    target_source_type: targetSourceType,
    column_map: columnMap,
    constants,
    transforms,
    time_format: timeFormat || undefined
  };
}

function buildTransformRequest(
  values: Record<string, MappingTransformFormValue> | undefined,
  valueMapObjectMessage: string
): Record<string, MappingTransformConfig> {
  const transforms: Record<string, MappingTransformConfig> = {};
  Object.entries(values ?? {}).forEach(([field, rawConfig]) => {
    const transformType = rawConfig?.type;
    if (!transformType) {
      return;
    }
    const sourceColumn = rawConfig.source_column?.trim();
    const sourceColumns = parseSourceColumns(rawConfig.source_columns);
    const config: MappingTransformConfig = { type: transformType };

    if (transformType === "regex_extract") {
      if (sourceColumn) {
        config.source_column = sourceColumn;
      }
      const pattern = rawConfig.pattern?.trim();
      if (pattern) {
        config.pattern = pattern;
      }
      const group = parseOptionalInteger(rawConfig.group);
      if (group !== undefined) {
        config.group = group;
      }
    } else if (transformType === "split_part") {
      if (sourceColumn) {
        config.source_column = sourceColumn;
      }
      const separator = rawConfig.separator ?? "";
      if (separator) {
        config.separator = separator;
      }
      const index = parseOptionalInteger(rawConfig.index);
      if (index !== undefined) {
        config.index = index;
      }
    } else if (transformType === "merge") {
      if (sourceColumns.length > 0) {
        config.source_columns = sourceColumns;
      }
      config.separator = rawConfig.separator ?? "";
    } else if (transformType === "value_map") {
      if (sourceColumn) {
        config.source_column = sourceColumn;
      }
      config.mapping = parseValueMapJson(
        rawConfig.mapping_json,
        valueMapObjectMessage
      );
      const defaultValue = rawConfig.default?.trim();
      if (defaultValue) {
        config.default = defaultValue;
      }
    }

    transforms[field] = config;
  });
  return transforms;
}

function transformConfigsToFormValues(
  transforms?: Record<string, MappingTransformConfig>
): Record<string, MappingTransformFormValue> {
  return Object.fromEntries(
    Object.entries(transforms ?? {}).map(([field, config]) => [
      field,
      {
        type: config.type,
        source_column: config.source_column ?? "",
        source_columns: (config.source_columns ?? []).join(", "),
        pattern: config.pattern ?? "",
        group: config.group !== undefined ? String(config.group) : "",
        separator: config.separator ?? "",
        index: config.index !== undefined ? String(config.index) : "",
        mapping_json: config.mapping ? JSON.stringify(config.mapping) : "",
        default: config.default ?? ""
      }
    ])
  );
}

function parseSourceColumns(value?: string): string[] {
  return String(value ?? "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function parseOptionalInteger(value?: string): number | undefined {
  const text = String(value ?? "").trim();
  if (!text) {
    return undefined;
  }
  const parsed = Number.parseInt(text, 10);
  if (Number.isNaN(parsed)) {
    throw new Error(`Transform integer field is invalid: ${text}`);
  }
  return parsed;
}

function parseValueMapJson(
  value: string | undefined,
  objectRequiredMessage: string
): Record<string, string> {
  const text = String(value ?? "").trim();
  if (!text) {
    return {};
  }
  const parsed = JSON.parse(text) as unknown;
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    throw new Error(objectRequiredMessage);
  }
  return Object.fromEntries(
    Object.entries(parsed).map(([key, item]) => [key, String(item)])
  );
}

function sortEvidenceForMapping(rows: LoadedScenarioEvidence[]): LoadedScenarioEvidence[] {
  return [...rows].sort((left, right) => {
    const leftRank = mappingEvidenceRank(left);
    const rightRank = mappingEvidenceRank(right);
    if (leftRank !== rightRank) {
      return leftRank - rightRank;
    }
    return left.evidence_id.localeCompare(right.evidence_id);
  });
}

function mappingEvidenceRank(row: LoadedScenarioEvidence): number {
  if (isPreferredMappingCsvEvidence(row)) {
    return 0;
  }
  if (!natControlledTypes.has(row.source_type)) {
    return 1;
  }
  return 2;
}

function isPreferredMappingCsvEvidence(row: LoadedScenarioEvidence): boolean {
  const filename = `${row.original_filename} ${row.stored_rel_path}`.toLowerCase();
  return !natControlledTypes.has(row.source_type) && filename.includes(".csv");
}

export default FieldMappingPanel;
