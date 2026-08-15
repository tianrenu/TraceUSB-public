import React from "react";
import ReactDOM from "react-dom/client";
import { ConfigProvider, theme } from "antd";
import enUS from "antd/locale/en_US";
import zhCN from "antd/locale/zh_CN";
import App from "./App";
import { I18nProvider, useI18n } from "./i18n/I18nContext";
import "./styles.css";

function TraceUSBRoot() {
  const { locale } = useI18n();
  return (
    <ConfigProvider
      locale={locale === "en-US" ? enUS : zhCN}
      theme={{
        algorithm: theme.defaultAlgorithm,
        token: {
          colorPrimary: "#2f6df6",
          colorInfo: "#2f6df6",
          colorSuccess: "#168f5b",
          colorWarning: "#c67a00",
          colorError: "#c63c3c",
          borderRadius: 8,
          borderRadiusLG: 12,
          fontFamily:
            'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif'
        },
        components: {
          Button: {
            controlHeight: 38,
            fontWeight: 600
          },
          Card: {
            headerBg: "transparent"
          },
          Menu: {
            itemBorderRadius: 8,
            itemHeight: 40
          }
        }
      }}
    >
      <App />
    </ConfigProvider>
  );
}

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <I18nProvider>
      <TraceUSBRoot />
    </I18nProvider>
  </React.StrictMode>
);
