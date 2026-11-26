// Vite 开发与 preview 配置。Agent 目录固定走同源 /api/v1，因此仅在此处增加受控 /api proxy；
// 目标默认本机后端 8000，可用非 VITE_ 的 AGENT_PROXY_TARGET 覆盖，浏览器端不读取任何密钥。
import path from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { configDefaults, defineConfig } from "vitest/config";

const rootDirectory = path.dirname(fileURLToPath(import.meta.url));
const agentProxyTarget =
  process.env.AGENT_PROXY_TARGET ?? "http://127.0.0.1:8000";
const agentProxy = {
  "/api": {
    target: agentProxyTarget,
    changeOrigin: false,
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(rootDirectory, "src"),
    },
  },
  server: {
    proxy: agentProxy,
  },
  preview: {
    proxy: agentProxy,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
    fileParallelism: false,
    exclude: [...configDefaults.exclude, "e2e/**", "e2e-http/**"],
  },
});
