import { Link } from "react-router-dom";
import { Headphones, Languages, PhoneCall, ShieldCheck, Sparkles, Zap } from "lucide-react";
import { BrandMark, PRODUCT, SandboxChip, ThemeToggle } from "../../components/Layout";
import { useAuth, HOME } from "../../lib/auth";

const FEATURES = [
  { icon: PhoneCall, title: "Voice-first support", text: "Talk naturally in English or Urdu and get a spoken answer. Switch to typing at any time." },
  { icon: Zap, title: "Safe package activation", text: "Exact price and benefits are confirmed before anything is charged, with no duplicate charges." },
  { icon: Sparkles, title: "Intelligent decisions", text: "Every request is checked for scope, risk and evidence before the assistant answers or acts." },
  { icon: Headphones, title: "Real human handover", text: "Fraud, billing disputes and unresolved issues go straight to a live support agent." },
  { icon: Languages, title: "English, اردو & Roman Urdu", text: "Understands mixed expressions and replies in a natural female voice." },
  { icon: ShieldCheck, title: "Private by design", text: "The assistant never asks for your PIN or password and only sees what it needs." },
];

export default function Landing() {
  const { user } = useAuth();
  return (
    <div>
      <nav className="landing-nav" aria-label="Site">
        <div className="row"><BrandMark /><span className="bold small" style={{ maxWidth: 360 }}>{PRODUCT}</span></div>
        <div className="row">
          <ThemeToggle />
          {user ? <Link className="btn primary" to={HOME[user.role]}>Open dashboard</Link> : (
            <><Link className="btn ghost" to="/login">Sign in</Link><Link className="btn primary" to="/register">Create account</Link></>
          )}
        </div>
      </nav>
      <section className="hero">
        <div className="col" style={{ gap: 20 }}>
          <SandboxChip />
          <h1>Mobile support that <em>listens</em>, understands and acts safely.</h1>
          <p style={{ fontSize: 17, color: "var(--ink-2)", maxWidth: 560 }}>
            Check your balance, compare and activate packages, fix network problems or reach a human agent, just by talking. Built for Jazz prepaid customers.
          </p>
          <div className="row wrap">
            <Link className="btn primary lg" to={user ? "/app/call" : "/register"}><PhoneCall size={18} /> Start a voice call</Link>
            <Link className="btn lg" to="/login">I already have an account</Link>
          </div>
          <p className="tiny muted">Independent sandbox service using synthetic accounts and balances. Not affiliated with, endorsed by or operated by Jazz. Never enter your real Jazz credentials.</p>
        </div>
        <div className="card pad col" style={{ alignItems: "center", gap: 14, padding: 32 }}>
          <div className="orb" style={{ width: 130, height: 130 }}><PhoneCall size={42} /></div>
          <div className="bubble customer" style={{ alignSelf: "flex-end" }}>Mera balance kitna hai?</div>
          <div className="bubble ai">Aap ka maujooda balance Rs 750 hai.</div>
          <div className="bubble customer" style={{ alignSelf: "flex-end" }}>Activate Weekly Super Max</div>
          <div className="bubble ai">It costs Rs 608 for 30 GB data and more, valid for 7 days. Shall I activate it?</div>
        </div>
      </section>
      <section style={{ maxWidth: 1240, margin: "0 auto", padding: "0 32px 60px" }}>
        <div className="grid cols-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="card feature"><div className="ficon"><f.icon size={20} /></div><h3 style={{ fontSize: 16, marginBottom: 6 }}>{f.title}</h3><p className="small muted">{f.text}</p></div>
          ))}
        </div>
      </section>
      <div className="footer-note">{PRODUCT} · Independent sandbox · Synthetic data only</div>
    </div>
  );
}
