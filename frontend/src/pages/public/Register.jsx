import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../../lib/auth";
import { Alert, Button, Field, Input } from "../../components/ui";
import { BrandMark, PRODUCT, ThemeToggle } from "../../components/Layout";

export function AuthSide() {
  return (
    <aside className="auth-side">
      <div className="row"><span style={{ background: "#fff", borderRadius: 12 }}><BrandMark /></span><span className="bold" style={{ maxWidth: 380 }}>{PRODUCT}</span></div>
      <div className="col" style={{ gap: 14 }}>
        <h2 style={{ fontSize: 36, color: "#fff" }}>Support that talks back.</h2>
        <p style={{ opacity: 0.85, maxWidth: 440 }}>Balance, packages, network help and human agents in English and Urdu, by voice or text.</p>
      </div>
      <p className="tiny" style={{ opacity: 0.75 }}>Independent sandbox with synthetic data. Not affiliated with Jazz. Never enter your real Jazz credentials.</p>
    </aside>
  );
}

const PHONE_RE = /^(\+?92|0092|0)?3\d{2}[\s-]?\d{7}$/;

export default function Register() {
  const { register } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ full_name: "", phone: "", password: "", confirm_password: "" });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const validate = () => {
    const e = {};
    if (f.full_name.trim().length < 3) e.full_name = "Enter your full name";
    if (!PHONE_RE.test(f.phone.replace(/[\s-]/g, ""))) e.phone = "Enter a valid Pakistani mobile number, e.g. 0300 1234567";
    if (f.password.length < 8) e.password = "Use at least 8 characters";
    else if (!/[a-z]/i.test(f.password) || !/\d/.test(f.password)) e.password = "Use at least one letter and one number";
    if (f.confirm_password && f.confirm_password !== f.password) e.confirm_password = "Passwords do not match";
    return e;
  };
  const submit = async (e) => {
    e.preventDefault();
    const v = validate();
    setErrors(v); setError(null);
    if (Object.keys(v).length) return;
    setBusy(true);
    try {
      await register({ ...f, confirm_password: f.confirm_password || undefined });
      nav("/app", { replace: true });
    } catch (err) { setErrors(err.fields || {}); setError(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="auth-wrap">
      <AuthSide />
      <div className="auth-form">
        <form className="auth-card col" style={{ gap: 16 }} onSubmit={submit} noValidate>
          <div className="row between"><h2 style={{ fontSize: 26 }}>Create your account</h2><ThemeToggle /></div>
          <p className="muted">Your sandbox account starts with a Rs 500 demo balance.</p>
          {error && <Alert tone="red">{error}</Alert>}
          <Field label="Full name" id="fn" error={errors.full_name}><Input id="fn" autoComplete="name" value={f.full_name} onChange={set("full_name")} error={errors.full_name} /></Field>
          <Field label="Mobile number" id="ph" error={errors.phone} hint="Any format: 0300 1234567 or +92 300 1234567"><Input id="ph" inputMode="tel" autoComplete="tel" value={f.phone} onChange={set("phone")} error={errors.phone} /></Field>
          <Field label="Password" id="pw" error={errors.password} hint="At least 8 characters with a letter and a number"><Input id="pw" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} error={errors.password} /></Field>
          <Field label="Confirm password (optional)" id="cpw" error={errors.confirm_password}><Input id="cpw" type="password" autoComplete="new-password" value={f.confirm_password} onChange={set("confirm_password")} error={errors.confirm_password} /></Field>
          <Button variant="primary" size="lg" type="submit" loading={busy}>Create account</Button>
          <p className="small">Already registered? <Link to="/login">Sign in</Link></p>
        </form>
      </div>
    </div>
  );
}
