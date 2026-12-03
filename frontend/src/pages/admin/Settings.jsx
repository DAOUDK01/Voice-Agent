import { useEffect, useState } from "react";
import { AlertTriangle, Lock, Play, Plus, RotateCcw, Save, X } from "lucide-react";
import { api } from "../../api";
import { Badge, ErrorState, Loading, Switch, useToast } from "../../components/ui";
import { fmtMs, humanize } from "../../format";

const TONES = [
  ["professional", "Professional", "Polite and clear"],
  ["friendly", "Friendly", "Warm and upbeat"],
  ["empathetic", "Empathetic", "Acknowledges feelings"],
  ["concise", "Concise", "Straight to the point"],
];
const LENGTHS = [["short", "Short", "1–2 sentences"], ["medium", "Medium", "Up to 3 sentences"], ["detailed", "Detailed", "Full explanation"]];
const SOURCES = [
  ["knowledge_base_and_ai", "Knowledge base + AI", "GPT phrases answers from KB content (RAG) when an API key is set"],
  ["knowledge_base_only", "Knowledge base only", "Answers come strictly from approved entries"],
];

function OptionCards({ options, value, onChange, name }) {
  return (
    <div className="option-cards" role="radiogroup" aria-label={name}>
      {options.map(([v, label, desc]) => (
        <button type="button" key={v} role="radio" aria-checked={value === v} className={`option-card ${value === v ? "active" : ""}`} onClick={() => onChange(v)}>
          <b>{label}</b><span>{desc}</span>
        </button>
      ))}
    </div>
  );
}

function Section({ title, desc, children }) {
  return (
    <div className="card">
      <div className="card-h"><div><h3>{title}</h3>{desc && <div className="sub">{desc}</div>}</div></div>
      <div className="card-b stack">{children}</div>
    </div>
  );
}

export default function Settings() {
  const toast = useToast();
  const [saved, setSaved] = useState(null);
  const [s, setS] = useState(null);
  const [error, setError] = useState(null);
  const [saveError, setSaveError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [kw, setKw] = useState("");
  const [previewQ, setPreviewQ] = useState("How long does a refund take?");
  const [preview, setPreview] = useState(null);
  const [previewBusy, setPreviewBusy] = useState(false);

  const load = () => api("/api/admin/settings").then((d) => { setSaved(d); setS(structuredClone(d)); }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (error) return <div className="page"><ErrorState error={error} onRetry={load} /></div>;
  if (!s) return <div className="page"><Loading /></div>;

  const dirty = JSON.stringify(s) !== JSON.stringify(saved);
  const set = (k, v) => setS((p) => ({ ...p, [k]: v }));
  const setEsc = (k, v) => setS((p) => ({ ...p, escalation: { ...p.escalation, [k]: v } }));
  const setVoice = (k, v) => setS((p) => ({ ...p, voice: { ...p.voice, [k]: v } }));

  const addKeyword = (e) => {
    e.preventDefault();
    const v = kw.trim().toLowerCase();
    if (v && !s.escalation.sensitive_keywords.includes(v)) setEsc("sensitive_keywords", [...s.escalation.sensitive_keywords, v]);
    setKw("");
  };

  const save = async () => {
    setBusy(true);
    setSaveError(null);
    try {
      const d = await api("/api/admin/settings", { method: "PUT", body: s });
      setSaved(d);
      setS(structuredClone(d));
      toast("Settings saved — applied to all new responses");
    } catch (e) {
      setSaveError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const runPreview = async (e) => {
    e?.preventDefault();
    if (!previewQ.trim()) return;
    setPreviewBusy(true);
    try {
      setPreview(await api("/api/admin/settings/preview", { method: "POST", body: { settings: s, query: previewQ } }));
    } catch (err) {
      setPreview({ error: err.message });
    } finally {
      setPreviewBusy(false);
    }
  };

  const text = (k, label, opts = {}) => (
    <div className="field">
      <label htmlFor={`s-${k}`}>{label}</label>
      {opts.area ? <textarea id={`s-${k}`} className={`textarea ${!s[k].trim() ? "invalid" : ""}`} rows={2} value={s[k]} onChange={(e) => set(k, e.target.value)} />
        : <input id={`s-${k}`} className={`input ${!s[k].trim() ? "invalid" : ""}`} value={s[k]} onChange={(e) => set(k, e.target.value)} />}
      {!s[k].trim() ? <span className="error">This field is required</span> : opts.hint && <span className="hint">{opts.hint}</span>}
    </div>
  );

  return (
    <div className="page">
      <div className="page-h">
        <div><h1>Assistant Settings</h1><p>Control how the AI assistant speaks, what it knows, and when it escalates.</p></div>
        <div className="row">
          <button className="btn" onClick={() => { setS(structuredClone(saved)); setSaveError(null); }} disabled={!dirty || busy}><RotateCcw size={15} /> Discard</button>
          <button className="btn primary" onClick={save} disabled={!dirty || busy}><Save size={15} /> {busy ? "Saving…" : "Save changes"}</button>
        </div>
      </div>
      {saveError && <div className="alert error" role="alert" style={{ marginBottom: 16 }}><AlertTriangle size={16} />{saveError}</div>}

      <div className="g-2-1" style={{ alignItems: "start" }}>
        <div className="stack" style={{ gap: 16 }}>
          <Section title="Assistant identity" desc="Who the assistant is and which business it supports.">
            <div className="g-1-1">{text("assistant_name", "Assistant name")}{text("company_name", "Company name")}</div>
            {text("support_domain", "Support domain", { hint: "e.g. E-commerce, telecom, banking customer support" })}
            {text("greeting", "Greeting", { area: true, hint: "Spoken when a customer starts a call." })}
          </Section>

          <Section title="Response style" desc="Tone and length apply to every spoken answer.">
            <div className="field"><label>Tone</label><OptionCards name="Tone" options={TONES} value={s.tone} onChange={(v) => set("tone", v)} /></div>
            <div className="field"><label>Response length</label><OptionCards name="Response length" options={LENGTHS} value={s.response_length} onChange={(v) => set("response_length", v)} /></div>
            <div className="field"><label>Knowledge source</label><OptionCards name="Knowledge source" options={SOURCES} value={s.knowledge_source} onChange={(v) => set("knowledge_source", v)} /></div>
          </Section>

          <Section title="Escalation rules" desc="When the assistant hands a conversation to a human agent.">
            <div className="row" style={{ alignItems: "flex-start" }}>
              <Switch on label="Escalation enabled" disabled />
              <div>
                <div style={{ fontWeight: 500 }}>Escalation to human agents <Lock size={12} style={{ verticalAlign: -1 }} className="muted" /></div>
                <div className="small muted">Always on — sensitive, legal, emotional or unresolved issues must reach a human (BR-6).</div>
              </div>
            </div>
            <div className="g-1-1">
              <div className="field">
                <label htmlFor="s-conf">Minimum answer confidence: <b>{Number(s.escalation.confidence_threshold).toFixed(2)}</b></label>
                <input id="s-conf" type="range" className="range" min="0.05" max="0.6" step="0.01" value={s.escalation.confidence_threshold} onChange={(e) => setEsc("confidence_threshold", Number(e.target.value))} />
                <span className="hint">Below this retrieval score the assistant gives a safe fallback and offers a human.</span>
              </div>
              <div className="field">
                <label htmlFor="s-sent">Escalate when sentiment is below: <b>{Number(s.escalation.sentiment_threshold).toFixed(2)}</b></label>
                <input id="s-sent" type="range" className="range" min="-1" max="0" step="0.05" value={s.escalation.sentiment_threshold} onChange={(e) => setEsc("sentiment_threshold", Number(e.target.value))} />
                <span className="hint">−1 = furious, 0 = neutral. Angry customers are routed to a human.</span>
              </div>
            </div>
            <div className="g-1-1">
              <div className="field">
                <label htmlFor="s-fail">Unanswered attempts before escalating</label>
                <select id="s-fail" className="select" value={s.escalation.max_failed_attempts} onChange={(e) => setEsc("max_failed_attempts", Number(e.target.value))}>
                  {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
              </div>
              <div className="field">
                <label>Customer asks for a human</label>
                <div className="row"><Switch label="Escalate on human request" on={s.escalation.escalate_on_human_request} onChange={(v) => setEsc("escalate_on_human_request", v)} /><span className="small muted">{s.escalation.escalate_on_human_request ? "Escalate immediately" : "Keep trying to help"}</span></div>
              </div>
            </div>
            <div className="field">
              <label htmlFor="s-kw">Sensitive topics (always escalated)</label>
              <div className="chips">
                {s.escalation.sensitive_keywords.map((k) => (
                  <span className="chip" key={k}>{k}<button type="button" aria-label={`Remove ${k}`} onClick={() => setEsc("sensitive_keywords", s.escalation.sensitive_keywords.filter((x) => x !== k))}><X size={12} /></button></span>
                ))}
              </div>
              <form className="row" onSubmit={addKeyword} style={{ marginTop: 6 }}>
                <input id="s-kw" className="input" placeholder="Add a keyword or phrase, e.g. medical" value={kw} onChange={(e) => setKw(e.target.value)} />
                <button className="btn" disabled={!kw.trim()}><Plus size={15} /> Add</button>
              </form>
            </div>
          </Section>

          <Section title="Voice" desc="How responses are spoken to customers.">
            <div className="g-1-1">
              <div className="field">
                <label htmlFor="s-tts">Voice engine</label>
                <select id="s-tts" className="select" value={s.voice.tts_provider} onChange={(e) => setVoice("tts_provider", e.target.value)}>
                  <option value="auto">Automatic (best available)</option>
                  <option value="elevenlabs">ElevenLabs (natural voice)</option>
                  <option value="openai">OpenAI TTS</option>
                  <option value="browser">Browser voice (free, offline)</option>
                </select>
                <span className="hint">Cloud voices need an API key; otherwise the browser voice is used.</span>
              </div>
              <div className="field">
                <label htmlFor="s-gender">Voice</label>
                <select id="s-gender" className="select" value={s.voice.voice_gender} onChange={(e) => setVoice("voice_gender", e.target.value)}>
                  <option value="female">Female</option><option value="male">Male</option>
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="s-rate">Speaking rate: <b>{Number(s.voice.speaking_rate).toFixed(1)}×</b></label>
              <input id="s-rate" type="range" className="range" min="0.5" max="2" step="0.1" value={s.voice.speaking_rate} onChange={(e) => setVoice("speaking_rate", Number(e.target.value))} />
            </div>
          </Section>
        </div>

        <div className="card" style={{ position: "sticky", top: 20 }}>
          <div className="card-h"><div><h3><Play size={15} style={{ verticalAlign: -2 }} /> Preview response</h3><div className="sub">Try your unsaved settings. Nothing is logged.</div></div></div>
          <div className="card-b stack">
            <form className="stack" style={{ gap: 8 }} onSubmit={runPreview}>
              <input className="input" value={previewQ} onChange={(e) => setPreviewQ(e.target.value)} placeholder="Type a customer question…" aria-label="Preview question" />
              <div className="row wrap" style={{ gap: 6 }}>
                {["Where is my order?", "I'm furious, my refund is late!", "I'll call my lawyer", "Do you sell cars?"].map((q) => (
                  <button type="button" key={q} className="badge blue" style={{ border: 0, cursor: "pointer" }} onClick={() => setPreviewQ(q)}>{q}</button>
                ))}
              </div>
              <button className="btn primary" disabled={previewBusy || !previewQ.trim()}>{previewBusy ? "Generating…" : "Preview"}</button>
            </form>
            {preview && (preview.error ? <div className="alert error"><AlertTriangle size={16} />{preview.error}</div> : (
              <div className="stack" style={{ gap: 10 }}>
                <div className="bubble-row assistant"><div className="bubble" style={{ maxWidth: "100%" }}>{preview.reply}</div></div>
                <div className="row wrap" style={{ gap: 6 }}>
                  <Badge value={preview.source} />
                  <span className="badge blue">{humanize(preview.intent)}</span>
                  <Badge value={preview.sentiment_label} />
                  <span className="badge">conf {preview.confidence.toFixed(2)}</span>
                  <span className="badge">{fmtMs(preview.response_ms)}</span>
                </div>
                {preview.escalated && <div className="alert warn"><AlertTriangle size={16} /><div>Would escalate: <b>{preview.escalation_reason}</b> · priority <b>{preview.ticket?.priority}</b></div></div>}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
