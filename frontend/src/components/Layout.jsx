import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Bell, LogOut, Menu, Mic, Moon, ShieldCheck, Sun } from "lucide-react";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { api } from "../lib/api";
import { useInterval } from "../lib/hooks";
import { relative } from "../lib/format";
import { Badge } from "./ui";
import TicketAlerts from "./TicketAlerts";

export const PRODUCT = "AI Voice Assisstant For Automated Customer Support Using Intelligent Decision Making";

export function BrandMark({ size = 38 }) {
  return (
    <span className="brand-mark" style={{ width: size, height: size }} aria-hidden>
      <Mic size={size * 0.5} strokeWidth={2.4} />
    </span>
  );
}

export function Brand({ sub }) {
  return (
    <div className="brand">
      <BrandMark />
      <div>
        <div className="brand-name">{PRODUCT}</div>
        {sub && <div className="brand-sub">{sub}</div>}
      </div>
    </div>
  );
}

export function SandboxChip() {
  return (
    <span className="sandbox-chip" title="Independent sandbox service with synthetic accounts. Not affiliated with or operated by Jazz.">
      <ShieldCheck size={13} aria-hidden /> Independent sandbox · synthetic data
    </span>
  );
}

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  return (
    <button className="btn ghost icon" onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} title="Toggle theme">
      {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  );
}

function Notifications() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState({ items: [], unread: 0 });
  const ref = useRef(null);
  const load = async () => { try { setData(await api("/api/customer/notifications")); } catch { /* keep previous */ } };
  useEffect(() => { load(); }, []);
  useInterval(load, 15000);
  useEffect(() => {
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const markAll = async () => { try { setData(await api("/api/customer/notifications/read", { method: "POST", body: {} })); } catch { /* ignore */ } };
  return (
    <div style={{ position: "relative" }} ref={ref}>
      <button className="btn ghost icon" aria-label={`Notifications, ${data.unread} unread`} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Bell size={18} />
        {data.unread > 0 && <span style={{ position: "absolute", top: 6, right: 6, width: 9, height: 9, borderRadius: 9, background: "var(--red)" }} />}
      </button>
      {open && (
        <div className="popover" role="dialog" aria-label="Notifications">
          <div className="row between" style={{ padding: "12px 16px", borderBottom: "1px solid var(--line)" }}>
            <strong>Notifications</strong>
            {data.unread > 0 && <button className="btn ghost sm" onClick={markAll}>Mark all read</button>}
          </div>
          <div style={{ maxHeight: 380, overflowY: "auto" }}>
            {data.items.length === 0 && <div className="state small">You're all caught up.</div>}
            {data.items.map((n) => (
              <a key={n.id} href={n.link || "#"} className={`notif ${n.read_at ? "" : "unread"}`} style={{ color: "inherit", textDecoration: "none" }}>
                <div className="grow">
                  <div className="bold small">{n.title}</div>
                  <div className="small muted">{n.body}</div>
                  <div className="tiny muted">{relative(n.created_at)}</div>
                </div>
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default function Layout({ nav, sub, topRight }) {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  const current = nav.flatMap((g) => g.items).find((i) => (i.end ? loc.pathname === i.to : loc.pathname.startsWith(i.to)));
  return (
    <div className="shell">
      {open && <div className="scrim" onClick={() => setOpen(false)} aria-hidden />}
      <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Main navigation">
        <Brand sub={sub} />
        {nav.map((group) => (
          <nav className="nav" key={group.label || "main"} aria-label={group.label || "Primary"}>
            {group.label && <div className="nav-label">{group.label}</div>}
            {group.items.map((i) => (
              <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => (isActive ? "active" : "")}>
                <i.icon size={18} aria-hidden /> {i.label}
                {i.count ? <span className="count">{i.count}</span> : null}
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidebar-foot">
          <div className="row">
            <div className="avatar" aria-hidden>{(user?.full_name || "?").split(" ").map((p) => p[0]).slice(0, 2).join("")}</div>
            <div className="grow">
              <div className="bold small ellipsis">{user?.full_name}</div>
              <div className="tiny muted">{user?.masked_phone} · <span style={{ textTransform: "capitalize" }}>{user?.role}</span></div>
            </div>
            <button className="btn ghost icon sm" onClick={logout} aria-label="Sign out" title="Sign out"><LogOut size={16} /></button>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="btn ghost icon menu-btn" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu size={20} /></button>
          <h1 className="grow ellipsis">{current?.label || ""}</h1>
          <SandboxChip />
          {topRight}
          <Notifications />
          <ThemeToggle />
        </header>
        <main className="content" id="main">
          <Outlet />
        </main>
        {user?.role === "customer" && <TicketAlerts />}
        <div className="footer-note">
          {PRODUCT} · Independent sandbox service using synthetic accounts. Not affiliated with, endorsed by or operated by Jazz. <Badge>Demo data</Badge>
        </div>
      </div>
    </div>
  );
}
