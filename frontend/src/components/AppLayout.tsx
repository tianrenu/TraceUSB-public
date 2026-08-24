import {
  ApartmentOutlined,
  AppstoreOutlined,
  BulbOutlined,
  CodeOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  GlobalOutlined,
  HistoryOutlined,
  ImportOutlined,
  MenuOutlined,
  MessageOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
  SettingOutlined
} from "@ant-design/icons";
import {
  Button,
  Drawer,
  Layout,
  Menu,
  Segmented,
  Space,
  Tag,
  Typography
} from "antd";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import { useCaseContext } from "../state/CaseContext";
import {
  getAvailableWorkspaceIds,
  useWorkspaceNavigation,
  type WorkspaceId
} from "../state/WorkspaceContext";

const { Header, Content } = Layout;

interface AppLayoutProps {
  children: ReactNode;
}

interface NavigationEntry {
  key: WorkspaceId;
  icon: ReactNode;
  labelKey: I18nKey;
  group: "investigate" | "analyze" | "deliver";
  requiresCase?: boolean;
}

const navigationEntries: NavigationEntry[] = [
  {
    key: "ai-investigation-console",
    icon: <MessageOutlined />,
    labelKey: "app.nav.console",
    group: "investigate"
  },
  {
    key: "dashboard",
    icon: <AppstoreOutlined />,
    labelKey: "app.nav.dashboard",
    group: "investigate",
    requiresCase: true
  },
  {
    key: "investigation-notebook",
    icon: <FileTextOutlined />,
    labelKey: "app.nav.notebook",
    group: "investigate",
    requiresCase: true
  },
  {
    key: "scenario-import",
    icon: <ImportOutlined />,
    labelKey: "app.nav.scenario",
    group: "analyze"
  },
  {
    key: "log-import",
    icon: <DatabaseOutlined />,
    labelKey: "app.nav.import",
    group: "analyze",
    requiresCase: true
  },
  {
    key: "evidence-search",
    icon: <FileSearchOutlined />,
    labelKey: "app.nav.evidence",
    group: "analyze",
    requiresCase: true
  },
  {
    key: "case-graph",
    icon: <ApartmentOutlined />,
    labelKey: "app.nav.graph",
    group: "analyze",
    requiresCase: true
  },
  {
    key: "nat-trace",
    icon: <RadarChartOutlined />,
    labelKey: "app.nav.nat",
    group: "analyze",
    requiresCase: true
  },
  {
    key: "command-center",
    icon: <CodeOutlined />,
    labelKey: "app.nav.command",
    group: "deliver",
    requiresCase: true
  },
  {
    key: "ai-recommendations",
    icon: <BulbOutlined />,
    labelKey: "app.nav.recommendations",
    group: "deliver",
    requiresCase: true
  },
  {
    key: "ai-progress",
    icon: <HistoryOutlined />,
    labelKey: "app.nav.progress",
    group: "deliver",
    requiresCase: true
  },
  {
    key: "settings",
    icon: <SettingOutlined />,
    labelKey: "app.nav.settings",
    group: "deliver"
  }
];

function AppLayout({ children }: AppLayoutProps) {
  const { caseId, hasActiveCase, caseBootstrap } = useCaseContext();
  const { locale, setLocale, t } = useI18n();
  const { activeWorkspace, openWorkspace } = useWorkspaceNavigation();
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const isConversationWorkspace = activeWorkspace === "ai-investigation-console";
  const bootstrapCompleted =
    hasActiveCase &&
    caseBootstrap?.case_id === caseId &&
    caseBootstrap.completed &&
    caseBootstrap.status === "completed";
  const availableWorkspaceIds = useMemo(
    () => getAvailableWorkspaceIds({ hasActiveCase, bootstrapCompleted }),
    [hasActiveCase, bootstrapCompleted]
  );
  const visibleNavigationEntries = useMemo(
    () =>
      navigationEntries.filter(
        (entry) => availableWorkspaceIds.includes(entry.key)
      ),
    [availableWorkspaceIds]
  );

  const menuItems = useMemo(
    () =>
      (
        [
          ["investigate", "app.nav.group.investigate"],
          ["analyze", "app.nav.group.analyze"],
          ["deliver", "app.nav.group.deliver"]
        ] as const
      )
        .map(([group, labelKey]) => ({
          type: "group" as const,
          key: `group-${group}`,
          label: t(labelKey),
          children: visibleNavigationEntries
            .filter((item) => item.group === group)
            .map((item) => ({
              key: item.key,
              icon: item.icon,
              label: t(item.labelKey)
            }))
        }))
        .filter((group) => group.children.length > 0),
    [t, visibleNavigationEntries]
  );

  useEffect(() => {
    if (!visibleNavigationEntries.some((entry) => entry.key === activeWorkspace)) {
      openWorkspace(visibleNavigationEntries[0]?.key ?? "settings");
    }
  }, [activeWorkspace, openWorkspace, visibleNavigationEntries]);

  const handleWorkspaceOpen = (workspace: WorkspaceId) => {
    openWorkspace(workspace);
    setAdvancedOpen(false);
  };

  const focusedWorkspaceRef = useRef<WorkspaceId | null>(null);
  useEffect(() => {
    const section = document.getElementById(activeWorkspace);
    const previousWorkspace = focusedWorkspaceRef.current;
    focusedWorkspaceRef.current = activeWorkspace;
    if (previousWorkspace === null || previousWorkspace === activeWorkspace) {
      return;
    }
    if (!section) {
      return;
    }
    section.setAttribute("tabindex", "-1");
    section.focus({ preventScroll: true });
  }, [activeWorkspace]);

  return (
    <Layout className="app-shell">
      <a className="skip-link" href="#main-content">
        {t("app.a11y.skipToMain")}
      </a>
      <Drawer
        className="advanced-workbench-drawer"
        title={
          <div className="advanced-workbench-title">
            <Typography.Text className="section-kicker">
              {t("app.advanced.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>{t("app.advanced.title")}</Typography.Title>
          </div>
        }
        placement="left"
        width={320}
        open={advancedOpen}
        onClose={() => setAdvancedOpen(false)}
        destroyOnClose
      >
        <Typography.Paragraph type="secondary">
          {t("app.advanced.description")}
        </Typography.Paragraph>
        <div className="drawer-case-context">
          <Typography.Text>{t("app.status.currentCase")}</Typography.Text>
          {hasActiveCase ? (
            <Typography.Text code title={caseId}>
              {caseId}
            </Typography.Text>
          ) : (
            <Typography.Text className="sider-no-case">
              {t("app.status.noActiveCase")}
            </Typography.Text>
          )}
        </div>
        <nav aria-label={t("app.a11y.primaryNavigation")}>
          <Menu
            mode="inline"
            selectedKeys={[activeWorkspace]}
            items={menuItems}
            className="app-menu"
            onClick={({ key }) => handleWorkspaceOpen(key as WorkspaceId)}
          />
        </nav>
        <div className="drawer-boundary">
          <SafetyCertificateOutlined />
          <div>
            <strong>{t("app.status.evidenceGated")}</strong>
            <span>{t("app.status.evidenceBoundaryShort")}</span>
          </div>
        </div>
      </Drawer>
      <Layout className="app-main">
        <Header className="app-header">
          <div
            className={`app-header-copy app-header-branding ${
              isConversationWorkspace ? "is-conversation-header" : ""
            }`}
          >
            <div className="app-header-brand-mark" aria-hidden="true">
              <RadarChartOutlined />
            </div>
            <div className="app-header-copy-text">
              {isConversationWorkspace ? (
                <>
                  <Typography.Text className="app-brand-name">
                    TraceUSB
                  </Typography.Text>
                  <Typography.Text type="secondary" className="app-brand-subtitle">
                    {t("app.brand.subtitle")}
                  </Typography.Text>
                </>
              ) : (
                <>
                  <Typography.Text className="app-eyebrow">
                    {t("app.header.eyebrow")}
                  </Typography.Text>
                  <Typography.Title level={3} className="page-title">
                    {t("app.header.title")}
                  </Typography.Title>
                  <Typography.Text type="secondary" className="page-subtitle">
                    {t("app.header.subtitle")}
                  </Typography.Text>
                </>
              )}
            </div>
          </div>
          <Space className="app-header-actions" size={10} wrap>
            {isConversationWorkspace && hasActiveCase && (
              <Tag className="app-header-case" color="blue" title={caseId}>
                {t("app.status.currentCase")}: {caseId}
              </Tag>
            )}
            <Button
              icon={<MenuOutlined />}
              onClick={() => setAdvancedOpen(true)}
              aria-label={t("app.nav.advanced")}
            >
              {t("app.nav.advanced")}
            </Button>
            <Tag icon={<SafetyCertificateOutlined />} color="cyan">
              {t("app.status.conclusionNeedsEvidence")}
            </Tag>
            <div
              className="locale-switch"
              role="group"
              aria-label={t("app.locale.label")}
            >
              <GlobalOutlined />
              <Segmented
                size="small"
                value={locale}
                options={[
                  { label: t("app.locale.zh"), value: "zh-CN" },
                  { label: t("app.locale.en"), value: "en-US" }
                ]}
                onChange={(value) => setLocale(value as "zh-CN" | "en-US")}
              />
            </div>
          </Space>
        </Header>
        <Content
          id="main-content"
          className="app-content"
          tabIndex={-1}
          aria-label={t("app.a11y.mainContent")}
        >
          {children}
        </Content>
      </Layout>
    </Layout>
  );
}

export default AppLayout;
