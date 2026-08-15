import { useEffect, useMemo, useState } from "react";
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
  Tabs,
  Tag,
  Typography,
  Upload,
  message
} from "antd";
import type { ColumnsType } from "antd/es/table";
import type { UploadFile as AntUploadFile } from "antd/es/upload/interface";
import {
  FileSearchOutlined,
  ImportOutlined,
  NodeIndexOutlined,
  ReloadOutlined,
  UploadOutlined
} from "@ant-design/icons";
import {
  importEvidence,
  listImportSourceTypes,
  pasteEvidence,
  promoteIoc,
  uploadBundleEvidence,
  uploadEvidence,
  type BundleImportResponse,
  type ImportedEvidenceResponse,
  type ImportEvidenceRequest,
  type PasteEvidenceRequest,
  type UploadBundleRequest,
  type UploadEvidenceRequest
} from "../api/client";
import FieldMappingPanel from "../components/FieldMappingPanel";
import { useI18n } from "../i18n/I18nContext";
import { useCaseContext } from "../state/CaseContext";

const fallbackSourceTypes = [
  "bulletin",
  "firewall_log",
  "router_nat",
  "dhcp_inventory",
  "dns_log",
  "packet_capture",
  "file_sample",
  "archive_file",
  "image_file",
  "registry_hive",
  "yara_ruleset",
  "windows_scheduled_tasks",
  "windows_startup_commands",
  "windows_run_keys",
  "windows_wmi_persistence",
  "windows_persistence_collection_manifest",
  "generic_log"
];

const sourceTypeLabels: Record<string, string> = {
  bulletin: "bulletin",
  firewall_log: "firewall_log",
  router_nat: "router_nat",
  dhcp_inventory: "dhcp_inventory",
  asset_inventory: "asset_inventory",
  customer_supplement: "customer_supplement",
  windows_netstat: "windows_netstat",
  windows_process: "windows_process",
  web_log: "web_log",
  auth_log: "auth_log",
  linux_processes: "linux_processes",
  linux_network: "linux_network",
  linux_cron: "linux_cron",
  linux_systemd: "linux_systemd",
  dns_log: "dns_log (CSV / JSONL)",
  packet_capture: "packet_capture (PCAP / PCAPNG)",
  file_sample: "file_sample (offline static analysis)",
  archive_file: "archive_file (ZIP metadata inventory)",
  image_file: "image_file (PNG / JPEG OCR)",
  registry_hive: "registry_hive (offline Windows Registry)",
  yara_ruleset: "yara_ruleset (auditable YARA Ruleset Pack)",
  windows_scheduled_tasks: "windows_scheduled_tasks (canonical CSV)",
  windows_startup_commands: "windows_startup_commands (canonical JSON)",
  windows_run_keys: "windows_run_keys (canonical JSON)",
  customer_note: "customer_note",
  generic_log: "generic_log"
};

function LogImport() {
  const { t } = useI18n();
  const { caseId } = useCaseContext();
  const [bundleForm] = Form.useForm<Omit<UploadBundleRequest, "file">>();
  const [uploadForm] = Form.useForm<Omit<UploadEvidenceRequest, "file">>();
  const [pathForm] = Form.useForm<ImportEvidenceRequest>();
  const [pasteForm] = Form.useForm<PasteEvidenceRequest>();
  const [sourceTypes, setSourceTypes] = useState<string[]>(fallbackSourceTypes);
  const [loadingSourceTypes, setLoadingSourceTypes] = useState(false);
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportedEvidenceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [promotedKeys, setPromotedKeys] = useState<Set<string>>(new Set());
  const [selectedBundleFile, setSelectedBundleFile] = useState<File | null>(null);
  const [bundleResult, setBundleResult] = useState<BundleImportResponse | null>(null);
  const [selectedUploadFile, setSelectedUploadFile] = useState<File | null>(null);

  const sourceTypeOptions = useMemo(
    () =>
      sourceTypes.map((sourceType) => ({
        value: sourceType,
        label:
          sourceType === "file_sample"
            ? t("import.sourceType.fileSample")
            : sourceType === "archive_file"
              ? t("import.sourceType.archiveFile")
              : sourceType === "image_file"
                ? t("import.sourceType.imageFile")
                : sourceType === "registry_hive"
                  ? t("import.sourceType.registryHive")
                  : sourceType === "yara_ruleset"
                    ? t("import.sourceType.yaraRuleset")
                    : sourceType === "windows_wmi_persistence"
                      ? t("import.sourceType.windowsWmiPersistence")
                      : sourceType === "windows_persistence_collection_manifest"
                        ? t("import.sourceType.windowsPersistenceManifest")
                        : sourceTypeLabels[sourceType] ?? sourceType
      })),
    [sourceTypes, t]
  );
  const pasteSourceTypeOptions = useMemo(
    () =>
      sourceTypeOptions.filter(
        ({ value }) =>
          value !== "file_sample" &&
          value !== "archive_file" &&
          value !== "image_file" &&
          value !== "registry_hive" &&
          value !== "yara_ruleset"
      ),
    [sourceTypeOptions]
  );

  const refreshSourceTypes = async () => {
    setLoadingSourceTypes(true);
    try {
      const payload = await listImportSourceTypes();
      setSourceTypes(payload.source_types);
    } catch {
      setSourceTypes(fallbackSourceTypes);
    } finally {
      setLoadingSourceTypes(false);
    }
  };

  useEffect(() => {
    void refreshSourceTypes();
  }, []);

  useEffect(() => {
    bundleForm.setFieldsValue({ case_id: caseId, source_type: "generic_log" });
    uploadForm.setFieldsValue({ case_id: caseId, source_type: "generic_log" });
    pathForm.setFieldsValue({ case_id: caseId, source_type: "generic_log" });
    pasteForm.setFieldsValue({ case_id: caseId, source_type: "customer_note" });
    setSelectedBundleFile(null);
    setSelectedUploadFile(null);
    setBundleResult(null);
    setResult(null);
    setError(null);
    setPromotedKeys(new Set());
  }, [bundleForm, caseId, pasteForm, pathForm, uploadForm]);

  const handleBundleImport = async (
    values: Omit<UploadBundleRequest, "file">
  ) => {
    if (!selectedBundleFile) {
      setError(t("import.bundleFileRequired"));
      return;
    }
    setImporting(true);
    setError(null);
    try {
      const payload = await uploadBundleEvidence({
        case_id: values.case_id.trim(),
        source_type: values.source_type,
        file: selectedBundleFile
      });
      setBundleResult(payload);
      setResult(null);
      setPromotedKeys(new Set());
      message.success(
        t("import.bundleImported", {
          bundleId: payload.bundle_id,
          count: payload.imported.length
        })
      );
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "bundle upload failed");
    } finally {
      setImporting(false);
    }
  };

  const handleUploadImport = async (
    values: Omit<UploadEvidenceRequest, "file">
  ) => {
    if (!selectedUploadFile) {
      setError(t("import.fileRequired"));
      return;
    }
    setImporting(true);
    setError(null);
    try {
      const payload = await uploadEvidence({
        case_id: values.case_id.trim(),
        source_type: values.source_type,
        file: selectedUploadFile
      });
      setResult(payload);
      setPromotedKeys(new Set());
      message.success(
        t("import.uploadImported", { evidenceId: payload.evidence_id })
      );
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "evidence upload failed");
    } finally {
      setImporting(false);
    }
  };

  const handlePathImport = async (values: ImportEvidenceRequest) => {
    setImporting(true);
    setError(null);
    try {
      const payload = await importEvidence({
        case_id: values.case_id.trim(),
        source_path: values.source_path.trim(),
        source_type: values.source_type
      });
      setResult(payload);
      setPromotedKeys(new Set());
      message.success(
        t("import.evidenceImported", { evidenceId: payload.evidence_id })
      );
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "evidence import failed");
    } finally {
      setImporting(false);
    }
  };

  const handlePasteImport = async (values: PasteEvidenceRequest) => {
    setImporting(true);
    setError(null);
    try {
      const payload = await pasteEvidence({
        case_id: values.case_id.trim(),
        text: values.text,
        source_type: values.source_type,
        filename: values.filename?.trim() || undefined
      });
      setResult(payload);
      setPromotedKeys(new Set());
      message.success(
        t("import.evidenceImported", { evidenceId: payload.evidence_id })
      );
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "paste import failed");
    } finally {
      setImporting(false);
    }
  };

  const handlePromote = async (iocType: string, value: string) => {
    if (!result) {
      return;
    }
    const key = `${iocType}:${value}`;
    try {
      const payload = await promoteIoc({
        case_id: result.case_id,
        evidence_id: result.evidence_id,
        ioc_type: iocType,
        value
      });
      setPromotedKeys((current) => new Set([...current, key]));
      message.success(
        t("import.graphPromoted", { label: payload.node.label })
      );
    } catch (currentError) {
      message.error(currentError instanceof Error ? currentError.message : "ioc promote failed");
    }
  };

  return (
    <section className="page-section" id="log-import">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>{t("import.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("import.subtitle")}
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={loadingSourceTypes}
          onClick={refreshSourceTypes}
        >
          {t("import.refreshSourceTypes")}
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        message="Raw Evidence Import"
        description={t("import.boundary")}
        className="workbench-alert"
      />
      <Alert
        type="info"
        showIcon
        message={t("import.sourceType.archiveFile")}
        description={t("import.archiveFileHint")}
        className="workbench-alert"
      />
      <Alert
        type="info"
        showIcon
        message={t("import.sourceType.fileSample")}
        description={t("import.fileSampleHint")}
        className="workbench-alert"
      />
      <Alert
        type="info"
        showIcon
        message={t("import.sourceType.imageFile")}
        description={t("import.imageFileHint")}
        className="workbench-alert"
      />
      <Alert
        type="info"
        showIcon
        message={t("import.sourceType.registryHive")}
        description={t("import.registryHiveHint")}
        className="workbench-alert"
      />
      <Alert
        type="info"
        showIcon
        message={t("import.sourceType.yaraRuleset")}
        description={t("import.yaraRulesetHint")}
        className="workbench-alert"
      />

      {error && (
        <Alert
          type="warning"
          showIcon
          message={t("import.failed")}
          description={error}
          className="workbench-alert"
        />
      )}

      <Tabs
        className="log-import-tabs"
        items={[
          {
            key: "bundle",
            label: t("import.tab.bundle"),
            forceRender: true,
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={9}>
                  <div className="panel log-import-control-panel">
                    <Alert
                      type="info"
                      showIcon
                      message="ZIP Bundle Import"
                      description={t("import.bundleDescription")}
                      className="workbench-alert"
                    />
                    <Form
                      form={bundleForm}
                      layout="vertical"
                      onFinish={handleBundleImport}
                      initialValues={{
                        case_id: caseId,
                        source_type: "generic_log"
                      }}
                    >
                      <Form.Item
                        label="case_id"
                        name="case_id"
                        rules={[
                          { required: true, message: t("import.caseRequired") }
                        ]}
                      >
                        <Input />
                      </Form.Item>
                      <Form.Item
                        label="source_type"
                        name="source_type"
                        rules={[
                          {
                            required: true,
                            message: t("import.sourceTypeRequired")
                          }
                        ]}
                      >
                        <Select options={sourceTypeOptions} />
                      </Form.Item>
                      <Form.Item label="zip_file">
                        <Upload
                          maxCount={1}
                          accept=".zip,application/zip"
                          beforeUpload={(file) => {
                            setSelectedBundleFile(file);
                            return false;
                          }}
                          onRemove={() => {
                            setSelectedBundleFile(null);
                          }}
                          fileList={
                            selectedBundleFile
                              ? ([
                                  {
                                    uid: "selected-bundle",
                                    name: selectedBundleFile.name
                                  }
                                ] as AntUploadFile[])
                              : []
                          }
                        >
                          <Button icon={<UploadOutlined />}>
                            {t("import.selectZip")}
                          </Button>
                        </Upload>
                      </Form.Item>
                      <Button
                        block
                        type="primary"
                        htmlType="submit"
                        icon={<UploadOutlined />}
                        loading={importing}
                      >
                        {t("import.uploadZip")}
                      </Button>
                    </Form>
                  </div>
                </Col>
                <Col xs={24} xl={15}>
                  <BundleImportResultPanel
                    importing={importing}
                    result={bundleResult}
                  />
                </Col>
              </Row>
            )
          },
          {
            key: "upload",
            label: t("import.tab.upload"),
            forceRender: true,
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={9}>
                  <div className="panel log-import-control-panel">
                    <Alert
                      type="info"
                      showIcon
                      message={t("import.browserUpload")}
                      description={t("import.uploadDescription")}
                      className="workbench-alert"
                    />
                    <Form
                      form={uploadForm}
                      layout="vertical"
                      onFinish={handleUploadImport}
                      initialValues={{
                        case_id: caseId,
                        source_type: "generic_log"
                      }}
                    >
                      <Form.Item
                        label="case_id"
                        name="case_id"
                        rules={[
                          { required: true, message: t("import.caseRequired") }
                        ]}
                      >
                        <Input />
                      </Form.Item>
                      <Form.Item
                        label="source_type"
                        name="source_type"
                        rules={[
                          {
                            required: true,
                            message: t("import.sourceTypeRequired")
                          }
                        ]}
                      >
                        <Select options={sourceTypeOptions} />
                      </Form.Item>
                      <Form.Item label="file">
                        <Upload
                          maxCount={1}
                          beforeUpload={(file) => {
                            setSelectedUploadFile(file);
                            return false;
                          }}
                          onRemove={() => {
                            setSelectedUploadFile(null);
                          }}
                          fileList={
                            selectedUploadFile
                              ? ([
                                  {
                                    uid: "selected-upload",
                                    name: selectedUploadFile.name
                                  }
                                ] as AntUploadFile[])
                              : []
                          }
                        >
                          <Button icon={<UploadOutlined />}>
                            {t("import.selectFile")}
                          </Button>
                        </Upload>
                      </Form.Item>
                      <Button
                        block
                        type="primary"
                        htmlType="submit"
                        icon={<UploadOutlined />}
                        loading={importing}
                      >
                        {t("import.uploadEvidence")}
                      </Button>
                    </Form>
                  </div>
                </Col>
                <Col xs={24} xl={15}>
                  <ImportResultPanel
                    importing={importing}
                    result={result}
                    promotedKeys={promotedKeys}
                    onPromote={handlePromote}
                  />
                </Col>
              </Row>
            )
          },
          {
            key: "path",
            label: t("import.tab.path"),
            forceRender: true,
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={9}>
                  <div className="panel log-import-control-panel">
                    <Form
                      form={pathForm}
                      layout="vertical"
                      onFinish={handlePathImport}
                      initialValues={{
                        case_id: caseId,
                        source_type: "generic_log"
                      }}
                    >
                      <Form.Item
                        label="case_id"
                        name="case_id"
                        rules={[
                          { required: true, message: t("import.caseRequired") }
                        ]}
                      >
                        <Input />
                      </Form.Item>
                      <Form.Item
                        label="source_type"
                        name="source_type"
                        rules={[
                          {
                            required: true,
                            message: t("import.sourceTypeRequired")
                          }
                        ]}
                      >
                        <Select options={sourceTypeOptions} />
                      </Form.Item>
                      <Form.Item
                        label="source_path"
                        name="source_path"
                        rules={[
                          {
                            required: true,
                            message: t("import.pathRequired")
                          }
                        ]}
                      >
                        <Input placeholder="D:\\logs\\firewall.csv" />
                      </Form.Item>
                      <Button
                        block
                        type="primary"
                        htmlType="submit"
                        icon={<ImportOutlined />}
                        loading={importing}
                      >
                        {t("import.importEvidence")}
                      </Button>
                    </Form>
                  </div>
                </Col>
                <Col xs={24} xl={15}>
                  <ImportResultPanel
                    importing={importing}
                    result={result}
                    promotedKeys={promotedKeys}
                    onPromote={handlePromote}
                  />
                </Col>
              </Row>
            )
          },
          {
            key: "paste",
            label: t("import.tab.paste"),
            forceRender: true,
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={9}>
                  <div className="panel log-import-control-panel">
                    <Form
                      form={pasteForm}
                      layout="vertical"
                      onFinish={handlePasteImport}
                      initialValues={{
                        case_id: caseId,
                        source_type: "customer_note"
                      }}
                    >
                      <Form.Item
                        label="case_id"
                        name="case_id"
                        rules={[
                          { required: true, message: t("import.caseRequired") }
                        ]}
                      >
                        <Input />
                      </Form.Item>
                      <Form.Item
                        label="source_type"
                        name="source_type"
                        rules={[
                          {
                            required: true,
                            message: t("import.sourceTypeRequired")
                          }
                        ]}
                      >
                        <Select options={pasteSourceTypeOptions} />
                      </Form.Item>
                      <Form.Item label="filename" name="filename">
                        <Input placeholder="customer-note.txt" />
                      </Form.Item>
                      <Form.Item
                        label="raw_text"
                        name="text"
                        rules={[
                          { required: true, message: t("import.textRequired") }
                        ]}
                      >
                        <Input.TextArea rows={9} />
                      </Form.Item>
                      <Button
                        block
                        type="primary"
                        htmlType="submit"
                        icon={<FileSearchOutlined />}
                        loading={importing}
                      >
                        {t("import.saveAndImport")}
                      </Button>
                    </Form>
                  </div>
                </Col>
                <Col xs={24} xl={15}>
                  <ImportResultPanel
                    importing={importing}
                    result={result}
                    promotedKeys={promotedKeys}
                    onPromote={handlePromote}
                  />
                </Col>
              </Row>
            )
          },
          {
            key: "mapping",
            label: t("import.tab.mapping"),
            children: <FieldMappingPanel />
          }
        ]}
      />
    </section>
  );
}

function ImportResultPanel({
  importing,
  result,
  promotedKeys,
  onPromote
}: {
  importing: boolean;
  result: ImportedEvidenceResponse | null;
  promotedKeys: Set<string>;
  onPromote: (iocType: string, value: string) => void;
}) {
  const { t } = useI18n();

  if (importing) {
    return (
      <div className="panel log-import-result-panel">
        <Skeleton active paragraph={{ rows: 12 }} />
      </div>
    );
  }

  if (result) {
    return (
      <ImportResultView
        result={result}
        promotedKeys={promotedKeys}
        onPromote={onPromote}
      />
    );
  }

  return (
    <div className="panel log-import-result-panel">
      <Empty description={t("import.resultEmpty")} />
    </div>
  );
}

function BundleImportResultPanel({
  importing,
  result
}: {
  importing: boolean;
  result: BundleImportResponse | null;
}) {
  const { t } = useI18n();

  if (importing) {
    return (
      <div className="panel log-import-result-panel">
        <Skeleton active paragraph={{ rows: 12 }} />
      </div>
    );
  }

  if (!result) {
    return (
      <div className="panel log-import-result-panel">
        <Empty description={t("import.bundleResultEmpty")} />
      </div>
    );
  }

  const importedColumns: ColumnsType<BundleImportResponse["imported"][number]> = [
    {
      title: "Evidence ID",
      dataIndex: "evidence_id",
      key: "evidence_id",
      render: (value: string) => <Tag color="blue">{value}</Tag>
    },
    {
      title: "ZIP Entry",
      dataIndex: "zip_entry",
      key: "zip_entry",
      render: (value: string) => <Typography.Text>{value}</Typography.Text>
    },
    {
      title: "Detected Format",
      dataIndex: "detected_format",
      key: "detected_format"
    },
    {
      title: "Stored Rel Path",
      dataIndex: "stored_rel_path",
      key: "stored_rel_path",
      render: (value: string) => (
        <Typography.Text copyable className="path-text">
          {value}
        </Typography.Text>
      )
    },
    {
      title: "SHA256",
      dataIndex: "sha256",
      key: "sha256",
      render: (value: string) => (
        <Typography.Text copyable className="hash-text">
          {value}
        </Typography.Text>
      )
    }
  ];

  const skippedColumns: ColumnsType<BundleImportResponse["skipped"][number]> = [
    {
      title: "ZIP Entry",
      dataIndex: "zip_entry",
      key: "zip_entry"
    },
    {
      title: "Reason",
      dataIndex: "reason",
      key: "reason",
      render: (value: string) => <Tag color="orange">{value}</Tag>
    },
    {
      title: "Detail",
      dataIndex: "detail",
      key: "detail"
    }
  ];

  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>ZIP Bundle Import Result</Typography.Title>
          <Space wrap>
            <Tag color="blue">{result.bundle_id}</Tag>
            <Tag color={result.status === "completed" ? "green" : "orange"}>
              {result.status}
            </Tag>
            <Tag>{result.imported.length} Evidence</Tag>
            <Tag>{result.skipped.length} skipped</Tag>
          </Space>
        </div>
        <Descriptions bordered column={1} size="small" className="path-table">
          <Descriptions.Item label="Source Type">{result.source_type}</Descriptions.Item>
          <Descriptions.Item label="Original Filename">
            {result.original_filename}
          </Descriptions.Item>
          <Descriptions.Item label="Bundle Manifest Rel Path">
            <Typography.Text copyable className="path-text">
              {result.manifest_rel_path}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Bundle Manifest SHA256">
            <Typography.Text copyable className="hash-text">
              {result.manifest_sha256}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="ZIP Rel Path">
            <Typography.Text copyable className="path-text">
              {result.zip_rel_path}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Audit ID">
            {result.audit.audit_id ?? "n/a"}
          </Descriptions.Item>
        </Descriptions>
      </div>

      {result.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="Bundle Warnings"
          description={result.warnings.join("\n")}
        />
      )}

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Imported Evidence</Typography.Title>
          <Tag color="green">{result.imported.length}</Tag>
        </div>
        <Table
          size="small"
          columns={importedColumns}
          dataSource={result.imported}
          rowKey={(row) => row.evidence_id}
          pagination={false}
          scroll={{ x: 960 }}
        />
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Skipped Entries</Typography.Title>
          <Tag color={result.skipped.length > 0 ? "orange" : "green"}>
            {result.skipped.length}
          </Tag>
        </div>
        {result.skipped.length > 0 ? (
          <Table
            size="small"
            columns={skippedColumns}
            dataSource={result.skipped}
            rowKey={(row) => `${row.zip_entry}:${row.reason}`}
            pagination={false}
          />
        ) : (
          <Empty description={t("import.skippedEmpty")} />
        )}
      </div>
    </Space>
  );
}

function ImportResultView({
  result,
  promotedKeys,
  onPromote
}: {
  result: ImportedEvidenceResponse;
  promotedKeys: Set<string>;
  onPromote: (iocType: string, value: string) => void;
}) {
  const { t } = useI18n();
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Evidence Import Result</Typography.Title>
          <Space wrap>
            <Tag color="blue">{result.evidence_id}</Tag>
            <Tag color={result.parser_status === "parsed" ? "green" : "orange"}>
              {result.parser_status}
            </Tag>
          </Space>
        </div>
        <Descriptions bordered column={1} size="small" className="path-table">
          <Descriptions.Item label="Source Type">{result.source_type}</Descriptions.Item>
          <Descriptions.Item label="Original Filename">
            {result.original_filename}
          </Descriptions.Item>
          <Descriptions.Item label="Detected Format">
            {result.detected_format}
          </Descriptions.Item>
          <Descriptions.Item label="Stored Rel Path">
            <Typography.Text copyable className="path-text">
              {result.stored_rel_path}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Stored Abs Path">
            <Typography.Text copyable className="path-text">
              {result.stored_abs_path}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="SHA256">
            <Typography.Text copyable className="hash-text">
              {result.sha256}
            </Typography.Text>
          </Descriptions.Item>
        </Descriptions>
      </div>

      {result.source_type === "yara_ruleset" && (
        <YaraRulesetPreview preview={result.raw_preview} />
      )}

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>IOC Summary</Typography.Title>
          <Tag>candidate</Tag>
        </div>
        <IocSummary
          summary={result.ioc_summary}
          promotedKeys={promotedKeys}
          onPromote={onPromote}
        />
      </div>

      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Raw Preview</Typography.Title>
          <Tag>{String(result.raw_preview.format ?? result.detected_format)}</Tag>
        </div>
        <RawPreview preview={result.raw_preview} />
      </div>
    </Space>
  );
}

function YaraRulesetPreview({
  preview
}: {
  preview: Record<string, unknown>;
}) {
  const { t } = useI18n();
  const source = recordValue(preview.source);
  const license = recordValue(preview.license);
  const compilePolicy = recordValue(preview.compile_policy);
  const modules = stringList(compilePolicy.imported_modules);
  const name = stringValue(preview.name) || "—";
  const version = stringValue(preview.version) || "—";
  const sourceKind = stringValue(source.kind) || "—";
  const sourceRevision = stringValue(source.revision) || "—";
  const sourceUri = stringValue(source.uri);
  const licenseExpression = stringValue(license.expression) || "—";
  const ruleFileCount = numberValue(preview.rule_file_count);
  const totalRuleBytes = numberValue(preview.total_rule_bytes);
  const payloadDigest = stringValue(preview.payload_files_manifest_sha256);

  return (
    <div className="panel yara-ruleset-preview">
      <div className="panel-heading">
        <Typography.Title level={5}>
          {t("import.yaraRulesetPreviewTitle")}
        </Typography.Title>
        <Space wrap>
          <Tag color="purple">traceusb.yara_ruleset_pack.v1</Tag>
          <Tag color="blue">{stringValue(preview.namespace) || "traceusb_rules"}</Tag>
        </Space>
      </div>
      <Space direction="vertical" size={10} className="full-width">
        <Descriptions bordered column={1} size="small">
          <Descriptions.Item label={t("import.yaraRulesetIdentityLabel")}>
            <Typography.Text className="path-text">
              {t("import.yaraRulesetIdentity", { name, version })}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label={t("import.yaraRulesetSourceLabel")}>
            <Space direction="vertical" size={2}>
              <Typography.Text className="path-text">
                {t("import.yaraRulesetSource", {
                  kind: sourceKind,
                  revision: sourceRevision
                })}
              </Typography.Text>
              {sourceUri && (
                <Typography.Text copyable className="path-text" type="secondary">
                  {sourceUri}
                </Typography.Text>
              )}
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label={t("import.yaraRulesetLicenseLabel")}>
            <Typography.Text className="path-text">
              {t("import.yaraRulesetLicense", {
                license: licenseExpression
              })}
            </Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label={t("import.yaraRulesetRulesLabel")}>
            {t("import.yaraRulesetRuleSummary", {
              count: ruleFileCount ?? 0,
              bytes: totalRuleBytes ?? 0
            })}
          </Descriptions.Item>
          <Descriptions.Item label={t("import.yaraRulesetModules")}>
            <Space wrap>
              {modules.length > 0 ? (
                modules.map((module) => (
                  <Tag key={module} color="cyan">
                    {module}
                  </Tag>
                ))
              ) : (
                <Typography.Text type="secondary">
                  {t("import.yaraRulesetNoModules")}
                </Typography.Text>
              )}
            </Space>
          </Descriptions.Item>
          {payloadDigest && (
            <Descriptions.Item label="Payload Manifest SHA256">
              <Typography.Text copyable className="hash-text">
                {payloadDigest}
              </Typography.Text>
            </Descriptions.Item>
          )}
        </Descriptions>
        <Alert
          type="warning"
          showIcon
          message={t("import.yaraRulesetDeclarationTitle")}
          description={t("import.yaraRulesetOperatorDeclaration")}
        />
      </Space>
    </div>
  );
}

function IocSummary({
  summary,
  promotedKeys,
  onPromote
}: {
  summary: Record<string, string[]>;
  promotedKeys: Set<string>;
  onPromote: (iocType: string, value: string) => void;
}) {
  const { t } = useI18n();
  const entries = Object.entries(summary).filter(([, values]) => values.length > 0);
  if (entries.length === 0) {
    return <Empty description={t("import.iocEmpty")} />;
  }

  return (
    <Space direction="vertical" size={12} className="full-width">
      {entries.map(([iocType, values]) => (
        <div className="ioc-group" key={iocType}>
          <Space wrap className="full-width">
            <Tag color="purple">{iocType}</Tag>
            {values.map((value) => {
              const key = `${iocType}:${value}`;
              const promoted = promotedKeys.has(key);
              return (
                <Space.Compact key={key} className="ioc-token">
                  <Button size="small">{value}</Button>
                  <Button
                    size="small"
                    icon={<NodeIndexOutlined />}
                    disabled={promoted}
                    onClick={() => onPromote(iocType, value)}
                  >
                    {promoted
                      ? t("import.promoted")
                      : t("import.promoteGraph")}
                  </Button>
                </Space.Compact>
              );
            })}
          </Space>
        </div>
      ))}
    </Space>
  );
}

function RawPreview({ preview }: { preview: Record<string, unknown> }) {
  const rows = normalizeRows(preview.rows);
  if (rows.length > 0) {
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
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        rowKey={(_, index) => String(index)}
        pagination={false}
        scroll={{ x: Math.max(keys.length * 180, 720) }}
      />
    );
  }

  const lines = normalizeLines(preview.lines);
  if (lines.length > 0) {
    return <pre className="markdown-preview log-preview">{lines.join("\n")}</pre>;
  }

  return (
    <pre className="markdown-preview log-preview">
      {JSON.stringify(preview.data ?? preview, null, 2)}
    </pre>
  );
}

function normalizeRows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is Record<string, unknown> => {
    return typeof item === "object" && item !== null && !Array.isArray(item);
  });
}

function normalizeLines(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.map((item) => String(item));
}

function recordValue(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

export default LogImport;
