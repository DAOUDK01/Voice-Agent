import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarChart3, BookOpen, ExternalLink, Headphones, LayoutDashboard, LogOut, Menu, PhoneCall, Settings, Ticket } from "lucide-react";
import { api } from "../../api";
import { useAuth } from "../../App";

const NAV = [
  { to: "/admin", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/admin/calls", label: "Voice Calls", icon: PhoneCall },
  { to: "/admin/knowledge", label: "Knowledge Base", icon: BookOpen },
  { to: "/admin/tickets", label: "Tickets", icon: Ticket, badge: true },
  { to: "/admin/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/admin/settings", label: "Settings", icon: Settings },
];

export default function AdminLayout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [openTickets, setOpenTickets] = useState(0);
  const loc = useLocation();

  useEffect(() => { setOpen(false); }, [loc.pathname]);
  useEffect(() => {
    api("/api/admin/tickets?status=open").then((r) => setOpenTickets(r.tickets.length)).catch(() => {});
  }, [loc.pathname]);

  const initials = (user?.display_name || user?.username || "A").split(" ").map((p) => p[0]).join("").slice(0, 2).toUpperCase();

  return (
    <div className="admin">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand"><div className="brand-mark"><Headphones size={18} /></div><div><b>VoiceDesk AI</b><span>Support console</span></div></div>
        <nav className="nav" aria-label="Admin">
          {NAV.map(({ to, label, icon: Icon, end, badge }) => (
            <NavLink key={to} to={to} end={end}>
              <Icon size={18} /> {label}
              {badge && openTickets > 0 && <span className="count">{openTickets}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <a href="/" target="_blank" rel="noreferrer"><ExternalLink size={17} /> Open customer page</a>
          <div className="user-chip">
            <div className="avatar">{initials}</div>
            <div style={{ minWidth: 0 }}>
              <div style={{ color: "#fff", fontWeight: 500 }} className="truncate">{user?.display_name}</div>
              <div className="small" style={{ color: "#94a3b8" }}>@{user?.username}</div>
            </div>
          </div>
          <button onClick={logout}><LogOut size={17} /> Sign out</button>
        </div>
      </aside>
      {open && <div className="drawer-overlay" style={{ zIndex: 55 }} onClick={() => setOpen(false)} />}
      <div className="main">
        <div className="topbar">
          <button className="btn ghost icon" style={{ color: "#fff" }} onClick={() => setOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <b>VoiceDesk AI</b>
        </div>
        <Outlet context={{ refreshTicketCount: () => api("/api/admin/tickets?status=open").then((r) => setOpenTickets(r.tickets.length)).catch(() => {}) }} />
      </div>
    </div>
  );
}
