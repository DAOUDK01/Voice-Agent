import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Phone, Lock } from "lucide-react";
import { useAuth, HOME } from "../../lib/auth";
import { Alert, Button, Field } from "../../components/ui";
import { AuthSide } from "./Register";
import { ThemeToggle } from "../../components/Layout";

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [forgot, setForgot] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const u = await login(phone, password);
      const from = loc.state?.from;
      nav(from && from.startsWith(HOME[u.role]) ? from : HOME[u.role], { replace: true });
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="auth-wrap">
      <AuthSide />
      <div className="auth-form">
        <form className="auth-card col" style={{ gap: 18 }} onSubmit={submit} noValidate>
          <div className="row between"><h2 style={{ fontSize: 26 }}>Sign in</h2><ThemeToggle /></div>
          <p className="muted">Use the phone number and password of your sandbox account.</p>
          {error && <Alert tone="red">{error}</Alert>}
          <Field label="Mobile number" id="phone">
            <div className="input-group"><Phone size={16} aria-hidden /><input id="phone" className="input" inputMode="tel" autoComplete="username" placeholder="0300 1234567" value={phone} onChange={(e) => setPhone(e.target.value)} required /></div>
          </Field>
          <Field label="Password" id="pw">
            <div className="input-group"><Lock size={16} aria-hidden /><input id="pw" type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
          </Field>
          <Button variant="primary" size="lg" type="submit" loading={busy} disabled={!phone || !password}>Sign in</Button>
          <button type="button" className="btn ghost sm" onClick={() => setForgot((f) => !f)}>Forgot your password?</button>
          {forgot && <Alert>For your security, passwords are never reset just because a phone number is known. Contact support so an agent can verify your identity.</Alert>}
          <p className="small">New here? <Link to="/register">Create an account</Link></p>
        </form>
      </div>
    </div>
  );
}
