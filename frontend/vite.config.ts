import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

function splitVendorChunk(id: string): string | undefined {
  const normalizedId = id.replaceAll("\\", "/");
  if (normalizedId.endsWith("/src/pages/AIInvestigationConsole.tsx")) {
    return "app-investigation-console";
  }
  if (!normalizedId.includes("/node_modules/")) {
    return undefined;
  }
  if (
    /\/node_modules\/(?:react|react-dom|scheduler)\//.test(normalizedId)
  ) {
    return "vendor-react";
  }
  if (normalizedId.includes("/node_modules/@ant-design/icons")) {
    return "vendor-icons";
  }
  if (normalizedId.endsWith("/node_modules/antd/es/index.js")) {
    return undefined;
  }
  if (
    /\/node_modules\/antd\/es\/(?:descriptions|list|statistic|table|timeline|tree|transfer)\//.test(
      normalizedId
    )
  ) {
    return "vendor-antd-workbench";
  }
  if (normalizedId.includes("/node_modules/antd/")) {
    return "vendor-antd";
  }
  if (normalizedId.includes("/node_modules/@ant-design/")) {
    return "vendor-rc";
  }
  if (
    normalizedId.includes("/node_modules/@rc-component/") ||
    /\/node_modules\/rc-[^/]+\//.test(normalizedId)
  ) {
    return "vendor-rc";
  }
  if (
    normalizedId.includes("/node_modules/@xyflow/") ||
    /\/node_modules\/d3-[^/]+\//.test(normalizedId) ||
    normalizedId.includes("/node_modules/zustand/")
  ) {
    return "vendor-graph";
  }
  return "vendor-utils";
}

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: splitVendorChunk
      }
    }
  },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000"
    }
  }
});
