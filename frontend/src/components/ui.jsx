import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Inbox, Info, Loader2, X } from "lucide-react";

export function Button({ variant = "", size = "", loading = false, icon: Icon, children, className = "", ...rest }) {
  return (
    <button className={`btn ${variant} ${size} ${className}`} disabled={loading || rest.disabled} aria-busy={loading || undefined} {...rest}>
      {loading ? <Loader2 size={16} className="spin" aria-hidden /> : Icon ? <Icon size={16} aria-hidden /> : null}
      {children}
    </button>
  );
}

export function Card({ title, action, children, pad = false, className = "", ...rest }) {
  return (
    <section className={`card ${pad ? "pad" : ""} ${className}`} {...rest}>
      {title && (
        <div className="card-head">
          <h3>{title}</h3>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export const Badge = ({ tone = "", children, ...rest }) => <span className={`badge ${tone}`} {...rest}>{children}</span>;

export function Field({ label, error, hint, children, id }) {
  return (
    <div className="field">
      {label && <label htmlFor={id}>{label}</label>}
      {children}
      {hint && !error && <span className="hint" id={id ? `${id}-hint` : undefined}>{hint}</span>}
      {error && <span className="error" id={id ? `${id}-err` : undefined} role="alert">{error}</span>}
    </div>
  );
}

export function Input({ id, error, ...rest }) {
  return <input id={id} className="input" aria-invalid={error ? "true" : undefined} aria-describedby={error ? `${id}-err` : undefined} {...rest} />;
}

export function Skeleton({ h = 16, w = "100%", style }) {
  return <span className="skeleton" style={{ display: "block", height: h, width: w, ...style }} aria-hidden />;
}

export function SkeletonCards({ n = 3, h = 120 }) {
  return (
    <div className={`grid cols-${Math.min(n, 4)}`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }).map((_, i) => <Skeleton key={i} h={h} style={{ borderRadius: 14 }} />)}
    </div>
  );
}

export function PageLoader() {
  return (
    <div className="state" style={{ minHeight: "60vh" }} role="status">
      <Loader2 className="spin" size={28} aria-hidden />
      <span>Loading…</span>
    </div>
  );
}

export function EmptyState({ icon: Icon = Inbox, title, children, action }) {
  return (
    <div className="state">
      <div className="state-icon"><Icon size={22} aria-hidden /></div>
      <h4>{title}</h4>
      {children && <p className="small" style={{ maxWidth: 420 }}>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="state" role="alert">
      <div className="state-icon" style={{ color: "var(--red)" }}><AlertTriangle size={22} aria-hidden /></div>
      <h4>Something went wrong</h4>
      <p className="small">{error?.message || "Please try again."}</p>
      {onRetry && <Button size="sm" onClick={() => onRetry()}>Try again</Button>}
    </div>
  );
}

export function Alert({ tone = "", icon: Icon = Info, children }) {
  return <div className={`alert ${tone}`} role={tone === "red" ? "alert" : "status"}><Icon size={18} aria-hidden style={{ flexShrink: 0, marginTop: 1 }} /><div>{children}</div></div>;
}

export function Meter({ value, max, tone = "", label }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const [w, setW] = useState(0);
  useEffect(() => { const t = requestAnimationFrame(() => setW(pct)); return () => cancelAnimationFrame(t); }, [pct]);
  return (
    <div className={`meter ${tone}`} role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
      <span style={{ width: `${w}%` }} />
    </div>
  );
}

export function Modal({ open, title, onClose, children, footer, wide = false, labelledBy }) {
  const ref = useRef(null);
  const lastFocus = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    lastFocus.current = document.activeElement;
    const el = ref.current;
    const first = el?.querySelector("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])");
    first?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
      if (e.key === "Tab" && el) {
        const items = [...el.querySelectorAll("button:not(:disabled), [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")];
        if (!items.length) return;
        const f = items[0];
        const l = items[items.length - 1];
        if (e.shiftKey && document.activeElement === f) { e.preventDefault(); l.focus(); }
        else if (!e.shiftKey && document.activeElement === l) { e.preventDefault(); f.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); lastFocus.current?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  const titleId = labelledBy || "modal-title";
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={`modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={titleId} ref={ref}>
        <div className="modal-head">
          <h3 id={titleId} style={{ fontSize: 18 }}>{title}</h3>
          <button className="btn ghost icon sm" onClick={onClose} aria-label="Close dialog"><X size={18} /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Select({ value, onChange, options, label, id, ...rest }) {
  return (
    <select id={id} className="select" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} {...rest}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

export function Stat({ label, value, foot, icon: Icon, tone }) {
  return (
    <div className="card kpi">
      <span className="kpi-label">{Icon && <Icon size={15} aria-hidden style={{ color: tone ? `var(--${tone})` : undefined }} />}{label}</span>
      <span className="kpi-value num">{value}</span>
      {foot && <span className="kpi-foot">{foot}</span>}
    </div>
  );
}

const PRIORITY_TONE = { critical: "red", high: "amber", medium: "blue", standard: "" };
export const PriorityBadge = ({ p }) => <Badge tone={PRIORITY_TONE[p]}>{p ? p[0].toUpperCase() + p.slice(1) : "–"}</Badge>;
const STATUS_TONE = { open: "", waiting: "amber", assigned: "blue", in_progress: "violet", awaiting_customer: "amber", resolved: "green", closed: "", reopened: "red" };
export const StatusBadge = ({ s, label }) => <Badge tone={STATUS_TONE[s]}>{label || (s || "").replace(/_/g, " ")}</Badge>;

// ---------------------------------------------------------------- toasts
const ToastCtx = createContext(() => {});
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((message, tone = "") => {
    const id = Math.random();
    setItems((x) => [...x, { id, message, tone }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.tone}`}>
            {t.tone === "success" ? <CheckCircle2 size={18} aria-hidden /> : t.tone === "error" ? <AlertTriangle size={18} aria-hidden /> : <Info size={18} aria-hidden />}
            <span>{t.message}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

export function ConfirmDialog({ open, title, children, confirmLabel = "Confirm", onConfirm, onCancel, loading, danger }) {
  return (
    <Modal open={open} title={title} onClose={onCancel}
      footer={<><Button onClick={onCancel} disabled={loading}>Cancel</Button><Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirmLabel}</Button></>}>
      {children}
    </Modal>
  );
}
