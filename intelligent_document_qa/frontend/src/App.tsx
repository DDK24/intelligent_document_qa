import type { ReactNode } from "react";
import { useAuth } from "./auth/AuthContext";
import { useHashRoute } from "./hooks/useHashRoute";
import ChatPage from "./pages/ChatPage";
import ModelsPage from "./pages/ModelsPage";
import AdminPage from "./pages/AdminPage";
import AuthPage from "./pages/AuthPage";
import Dashboard from "./pages/Dashboard";
import DocumentsPage from "./pages/DocumentsPage";
import KnowledgePage from "./pages/KnowledgePage";

interface NavItem {
  path: string;
  label: string;
  adminOnly?: boolean;
  element?: ReactNode; // 未实现的页面为空，显示为“即将开放”
}

const NAV: NavItem[] = [
  { path: "/dashboard", label: "系统概览", element: <Dashboard /> },
  { path: "/knowledge", label: "知识库管理" },
  { path: "/documents", label: "文档管理" },

  { path: "/chat", label: "智能问答" },
  { path: "/models", label: "模型设置" },
  { path: "/admin", label: "系统管理", adminOnly: true },
];

export default function App() {
  const { user, loading, logout } = useAuth();
  const [path, navigate] = useHashRoute();

  if (loading) return <div className="center-msg">加载中…</div>;
  if (!user) return <AuthPage />;

  // 需要路由参数的页面在此动态生成
  const docKb = path.startsWith("/documents/") ? path.slice("/documents/".length) : undefined;
  const nav = NAV.map((item) =>
    item.path === "/knowledge"
      ? { ...item, element: <KnowledgePage onOpenDocs={(id) => navigate(`/documents/${id}`)} /> }
      : item.path === "/documents"
        ? { ...item, element: <DocumentsPage key={docKb ?? "none"} initialKb={docKb} /> }
        : item.path === "/chat"
          ? { ...item, element: <ChatPage /> }
          : item.path === "/models"
            ? { ...item, element: <ModelsPage /> }
            : item.path === "/admin"
              ? { ...item, element: <AdminPage /> }
              : item,
  );
  const items = nav.filter((item) => !item.adminOnly || user.role === "admin");
  const active = items.find((item) => path === item.path || path.startsWith(item.path + "/")) ?? items[0];

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">知库 · AI</div>
        {items.map((item) => (
          <div
            key={item.path}
            className={`nav${item === active ? " active" : ""}${item.element ? "" : " disabled"}`}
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
          <button className="btn ghost small" onClick={logout}>退出登录</button>
        </div>
        <div className="sidebar-note">毕业设计项目 · 本地开发版</div>
      </aside>
      <section className="content">
        {active.element ?? (
          <div className="panel">
            <h3>{active.label}</h3>
            <p className="muted">该模块将在后续阶段开放。</p>
          </div>
        )}
      </section>
    </main>
  );
}
