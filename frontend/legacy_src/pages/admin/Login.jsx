import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowLeft, BarChart3, BookOpen, Headphones, KeyRound, Lock, Ticket, User } from "lucide-react";
import { api } from "../../api";
import { useAuth } from "../../App";

export default function Login() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState(null);

  useEffect(() => {
    api("/api/public/config").then((c) => setDemo(c.demo_login)).catch(() => {});
  }, []);

  if (user) return <Navigate to={loc.state?.from || "/admin"} replace />;

  const submit = async (e) => {
    e.preventDefault();
    if (!form.username.trim() || !form.password) { setError("Please enter your username and password."); return; }
    setBusy(true);
    setError("");
    try {
      const r = await api("/api/auth/login", { method: "POST", body: form });
      login(r.token, r.user);
      nav(loc.state?.from || "/admin", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-hero">
        <div className="brand"><div className="brand-mark"><Headphones size={18} /></div><div><b>VoiceDesk AI</b><span>Admin console</span></div></div>
        <div>
          <h2>Run your AI voice support from one place.</h2>
          <ul>
            <li><BookOpen size={18} /> Keep the knowledge base accurate and up to date</li>
            <li><Ticket size={18} /> Pick up escalated calls with full transcripts</li>
            <li><BarChart3 size={18} /> Track resolution rate, response time and trends</li>
          </ul>
        </div>
        <span className="small" style={{ color: "#64748b" }}>AI Voice Assistant for Automated Customer Support · FYP 2023–2027</span>
      </div>
      <div className="login-form-wrap">
        <form className="login-card stack" onSubmit={submit} noValidate>
          <Link to="/" className="small row" style={{ gap: 6 }}><ArrowLeft size={14} /> Back to customer support</Link>
          <div>
            <h1>Admin sign in</h1>
            <p className="muted" style={{ margin: 0 }}>Only authorised administrators can access the console.</p>
          </div>
          {error && <div className="alert error" role="alert"><AlertTriangle size={16} />{error}</div>}
          <div className="field">
            <label htmlFor="username">Username</label>
            <div className="input-icon"><User size={16} /><input id="username" className="input" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoFocus /></div>
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div className="input-icon"><Lock size={16} /><input id="password" type="password" className="input" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
          </div>
          <button className="btn primary" style={{ height: 42 }} disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          {demo && (
            <div className="alert info" style={{ alignItems: "center" }}>
              <KeyRound size={16} />
              <div style={{ flex: 1 }}>
                Demo login: <span className="mono">{demo.username}</span> / <span className="mono">{demo.password}</span>
                <div className="small" style={{ opacity: 0.8 }}>Change it in <span className="mono">backend/.env</span> before deploying.</div>
              </div>
              <button type="button" className="btn sm" onClick={() => { setForm({ username: demo.username, password: demo.password }); setError(""); }}>Fill in</button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}
