import type { ReactNode } from "react";
import { useAuth } from "./auth/AuthContext";
import { useHashRoute } from "./hooks/useHashRoute";
import ChatPage from "./pages/ChatPage";
import AuthPage from "./pages/AuthPage";
import DocumentsPage from "./pages/DocumentsPage";
import KnowledgePage from "./pages/KnowledgePage";
import SettingsPage, { type SettingsTab } from "./pages/SettingsPage";

interface NavItem {
  path: string;
  label: string;
  element?: ReactNode; // 未实现的页面为空，显示为“即将开放”
}

const NAV: NavItem[] = [
  { path: "/knowledge", label: "知识库管理" },
  { path: "/documents", label: "文档管理" },
  { path: "/chat", label: "智能问答" },
];

// 旧路由兼容：#/dashboard、#/models、#/admin 统一归入「设置」页的对应标签
const LEGACY_SETTINGS: Record<string, SettingsTab> = {
  "/dashboard": "health",
  "/models": "models",
  "/admin": "admin",
};

export default function App() {
  const { user, loading, logout } = useAuth();
  const [path, navigate] = useHashRoute();

  if (loading) return <div className="center-msg">加载中…</div>;
  if (!user) return <AuthPage />;

  // 需要路由参数的页面在此动态生成
  const docKb = path.startsWith("/documents/") ? path.slice("/documents/".length) : undefined;
  const items: NavItem[] = NAV.map((item) =>
    item.path === "/knowledge"
      ? { ...item, element: <KnowledgePage onOpenDocs={(id) => navigate(`/documents/${id}`)} /> }
      : item.path === "/documents"
        ? { ...item, element: <DocumentsPage key={docKb ?? "none"} initialKb={docKb} /> }
        : item.path === "/chat"
          ? { ...item, element: <ChatPage /> }
          : item,
  );

  const legacyTab = LEGACY_SETTINGS[path];
  const isSettings = path === "/settings" || path.startsWith("/settings/") || legacyTab !== undefined;
  const active = items.find((item) => path === item.path || path.startsWith(item.path + "/")) ?? items[0];

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">知库 · AI</div>
        {items.map((item) => (
          <div
            key={item.path}
            className={`nav${item === active && !isSettings ? " active" : ""}${item.element ? "" : " disabled"}`}
            onClick={() => navigate(item.path)}
          >
            {item.label}
          </div>
        ))}
        <div className="sidebar-user">
          <div className="who">
            <b>{user.username}</b>
            <small>{user.role === "admin" ? "管理员" : "普通用户"}</small>
          </div>
          <div className="sidebar-user-actions">
            <button className={`btn ghost small${isSettings ? " active" : ""}`} onClick={() => navigate("/settings")}>设置</button>
            <button className="btn ghost small" onClick={logout}>退出登录</button>
          </div>
        </div>
        <div className="sidebar-note">毕业设计项目 · 本地开发版</div>
      </aside>
      <section className="content">
        {isSettings ? (
          <SettingsPage initialTab={path === "/settings" ? undefined : legacyTab} />
        ) : (
          active.element ?? (
            <div className="panel">
              <h3>{active.label}</h3>
              <p className="muted">该模块将在后续阶段开放。</p>
            </div>
          )
        )}
      </section>
    </main>
  );
}
