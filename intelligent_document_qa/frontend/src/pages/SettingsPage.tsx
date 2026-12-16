import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { formatTime } from "../utils";
import AdminPage from "./AdminPage";
import ModelsPage from "./ModelsPage";

export type SettingsTab = "account" | "health" | "models" | "admin";

interface ServiceStatus {
  key: string;
  name: string;
  status: "ok" | "warn" | "down";
  detail?: string;
  latency_ms?: number;
}

interface SystemHealth {
  overall: "ok" | "degraded" | "error";
  checked_at: string;
  services: ServiceStatus[];
}

const STATUS_TEXT: Record<ServiceStatus["status"], string> = { ok: "正常", warn: "注意", down: "异常" };
const STATUS_CLASS: Record<ServiceStatus["status"], string> = { ok: "ok", warn: "warn", down: "down" };

function AccountTab() {
  const { user, logout } = useAuth();
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    setError("");
    if (newPassword !== confirm) {
      setError("两次输入的新密码不一致");
      return;
    }
    setSaving(true);
    try {
      await api("/api/auth/change-password", { body: { old_password: oldPassword, new_password: newPassword } });
      setMessage("密码已修改，请使用新密码重新登录…");
      window.setTimeout(logout, 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "修改失败");
      setSaving(false);
    }
  }

  return (
    <>
      <section className="panel">
        <h3>账号信息</h3>
        <div className="status-row"><span>用户名</span><b>{user?.username}</b></div>
        <div className="status-row"><span>身份</span><b>{user?.role === "admin" ? "管理员" : "普通用户"}</b></div>
        <div className="status-row"><span>邮箱</span><b>{user?.email ?? "未填写"}</b></div>
        <div className="status-row"><span>注册时间</span><b>{formatTime(user?.created_at ?? null)}</b></div>
        <div className="status-row"><span>最近登录</span><b>{formatTime(user?.last_login_at ?? null)}</b></div>
      </section>

      <section className="panel" style={{ marginTop: 16 }}>
        <h3>修改密码</h3>
        <form className="stack" onSubmit={submit} style={{ maxWidth: 420 }}>
          <label>原密码
            <input type="password" value={oldPassword} autoComplete="current-password"
              onChange={(e) => setOldPassword(e.target.value)} required />
          </label>
          <label>新密码（8-128 位，需同时包含字母和数字）
            <input type="password" value={newPassword} autoComplete="new-password"
              onChange={(e) => setNewPassword(e.target.value)} required />
          </label>
          <label>确认新密码
            <input type="password" value={confirm} autoComplete="new-password"
              onChange={(e) => setConfirm(e.target.value)} required />
          </label>
          {error && <div className="form-error">{error}</div>}
          {message && <div className="ok small-text">{message}</div>}
          <div><button className="btn primary" disabled={saving}>{saving ? "提交中…" : "修改密码"}</button></div>
        </form>
        <p className="hint" style={{ marginTop: 10 }}>修改密码后当前登录状态会失效，需要用新密码重新登录。</p>
      </section>
    </>
  );
}

function HealthTab() {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  const load = useCallback(async (refresh: boolean) => {
    setChecking(true);
    try {
      // 只读用 GET（命中缓存，不触发远程调用）；强制重新探测走 POST（后端按用户限频）
      const data = refresh
        ? await api<SystemHealth>("/health/system/refresh", { method: "POST" })
        : await api<SystemHealth>("/health/system");
      setHealth(data);
      setError("");
    } catch (e) {
      setHealth(null);
      setError(e instanceof Error ? e.message : "无法连接后端");
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => { void load(false); }, [load]);

  const rows: ServiceStatus[] = [
    { key: "frontend", name: "前端服务", status: "ok", detail: "页面运行中" },
    ...(health
      ? health.services
      : [{ key: "backend", name: "后端 API", status: "down" as const, detail: error || "无法连接" }]),
  ];
  const overallText =
    health?.overall === "ok" ? "全部正常" : health?.overall === "degraded" ? "部分服务需要注意" : "存在异常服务";

  return (
    <section className="panel">
      <div className="toolbar" style={{ justifyContent: "space-between" }}>
        <div>
          <h3 style={{ margin: 0 }}>系统运行状态</h3>
          <p className="hint">
            {health ? `${overallText} · 最近检测 ${formatTime(health.checked_at)}` : "后端不可用，无法获取完整状态"}
          </p>
        </div>
        <button className="btn small" onClick={() => void load(true)} disabled={checking}>
          {checking ? "检测中…" : "重新检测"}
        </button>
      </div>
      {rows.map((s) => (
        <div className="status-row" key={s.key} style={{ alignItems: "flex-start" }}>
          <div>
            <span>{s.name}</span>
            {s.detail && <div className="hint">{s.detail}</div>}
          </div>
          <b className={STATUS_CLASS[s.status]}>
            {STATUS_TEXT[s.status]}{s.latency_ms !== undefined ? ` · ${s.latency_ms} ms` : ""}
          </b>
        </div>
      ))}
    </section>
  );
}

export default function SettingsPage({ initialTab }: { initialTab?: SettingsTab }) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  // 运行状态会展示数据库版本、模型名称等信息，后端已限制为管理员；前端同步只对管理员开放入口
  const isAllowed = (t?: SettingsTab): t is SettingsTab => !!t && (t === "account" || isAdmin);
  const [tab, setTab] = useState<SettingsTab>(isAllowed(initialTab) ? initialTab : "account");

  const tabs: [SettingsTab, string][] = [["account", "账号与安全"]];
  if (isAdmin) tabs.push(["health", "运行状态"], ["models", "模型设置"], ["admin", "系统管理"]);

  return (
    <>
      <header className="topbar">
        <div>
          <div className="eyebrow">SETTINGS</div>
          <h1>设置</h1>
          <p>账号安全；管理员还可以查看运行状态、配置模型与管理系统。</p>
        </div>
      </header>
      <div className="tabs">
        {tabs.map(([key, label]) => (
          <button key={key} className={`tab${tab === key ? " active" : ""}`} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>
      {tab === "account" && <AccountTab />}
      {tab === "health" && isAdmin && <HealthTab />}
      {tab === "models" && isAdmin && <ModelsPage embedded />}
      {tab === "admin" && isAdmin && <AdminPage embedded />}
    </>
  );
}
