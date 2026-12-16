import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// 端口与后端地址统一从项目根目录的 .env 读取（与后端、启动脚本共用一份配置）：
//   FRONTEND_PORT   前端开发服务器端口，默认 5173
//   BACKEND_PORT    后端端口，默认 8000（代理目标 http://127.0.0.1:<BACKEND_PORT>）
//   VITE_PORT / VITE_API_TARGET 可单独覆盖上面两项
const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, rootDir, "");
  const port = Number(env.VITE_PORT || env.FRONTEND_PORT) || 5173;
  const target = env.VITE_API_TARGET || `http://127.0.0.1:${env.BACKEND_PORT || 8000}`;
  return {
    plugins: [react()],
    server: {
      port,
      proxy: {
        "/api": target,
        "/health": target,
      },
    },
  };
});
