import { BarChart3, BookOpenText, Building2, ChevronDown, Github, LayoutDashboard, Network, ShieldCheck } from "lucide-react";

const TABS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "workspace", label: "Research workspace", icon: BookOpenText },
  { id: "evaluation", label: "Evaluation", icon: BarChart3 },
  { id: "security", label: "Access control", icon: ShieldCheck },
  { id: "architecture", label: "Architecture", icon: Network },
];

export default function TopNav({ route, navigate, tenants, tenant, onTenant, health }) {
  const live = health?.providers?.gemini_keys > 0 || health?.providers?.openrouter;
  return (
    <header className="topnav">
      <a className="brand" href="#/overview" style={{ textDecoration: "none" }}>
        <span className="brand-mark">F</span>
        <span>
          FinDoc Intelligence
          <small>Cited Q&A over financial reports</small>
        </span>
      </a>
      <nav className="tabs">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} className={`tab ${route === id ? "active" : ""}`} onClick={() => navigate(id)}>
            <Icon size={15} strokeWidth={2} />
            {label}
          </button>
        ))}
      </nav>
      <div className="nav-right">
        <span className="pill ghost" title={health ? `Mode: ${health.mode}` : "API offline"}>
          <span className={`dot ${live ? "" : "amber"}`} />
          {health ? (health.mode === "postgres" ? "PostgreSQL" : "Sample corpus") : "Connecting…"}
        </span>
        {tenants.length > 0 && (
          <label className="tenant-select" title="Tenant scope applied by row-level security">
            <Building2 size={15} className="ico-l" />
            <select value={tenant?.id} onChange={(e) => onTenant(e.target.value)}>
              {tenants.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
            <ChevronDown size={14} className="ico-r" />
          </label>
        )}
        <a className="icon-btn" href={import.meta.env.VITE_GITHUB_URL || "https://github.com/"} target="_blank" rel="noreferrer" title="Source on GitHub">
          <Github size={15} />
        </a>
      </div>
    </header>
  );
}
