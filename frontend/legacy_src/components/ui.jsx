import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Inbox, X } from "lucide-react";
import { humanize } from "../format";

/* ---------------- toasts ---------------- */
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((text, kind = "success") => {
    const id = Math.random();
    setToasts((t) => [...t, { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.kind === "error" ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/* ---------------- overlays ---------------- */
function useEscape(onClose) {
  useEffect(() => {
    const h = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
}

export function Modal({ title, onClose, children, footer, size }) {
  useEscape(onClose);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${size || ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-h">
          <h3>{title}</h3>
          <button className="btn ghost sm icon" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-b">{children}</div>
        {footer && <div className="modal-f">{footer}</div>}
      </div>
    </div>
  );
}

export function Drawer({ title, subtitle, onClose, children, actions }) {
  useEscape(onClose);
  return (
    <>
      <div className="drawer-overlay" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : "Details"}>
        <div className="drawer-h">
          <div style={{ minWidth: 0 }}>
            <h3 style={{ fontSize: 17 }}>{title}</h3>
            {subtitle && <div className="muted small" style={{ marginTop: 4 }}>{subtitle}</div>}
          </div>
          <div className="row">{actions}<button className="btn ghost sm icon" onClick={onClose} aria-label="Close"><X size={18} /></button></div>
        </div>
        <div className="drawer-b">{children}</div>
      </aside>
    </>
  );
}

export function ConfirmDialog({ title, message, confirmLabel = "Delete", onConfirm, onCancel, busy }) {
  return (
    <Modal title={title} onClose={onCancel} size="sm" footer={
      <>
        <button className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn danger" onClick={onConfirm} disabled={busy}>{busy ? "Working…" : confirmLabel}</button>
      </>
    }>
      <p style={{ margin: 0, lineHeight: 1.55 }} className="muted">{message}</p>
    </Modal>
  );
}

/* ---------------- display helpers ---------------- */
export const Spinner = () => <div className="spinner" aria-label="Loading" />;
export const Loading = () => <div className="center-fill"><Spinner /></div>;

export function Empty({ icon: Icon = Inbox, title, children }) {
  return (
    <div className="empty">
      <div className="ico"><Icon size={22} /></div>
      <h4>{title}</h4>
      <div className="small">{children}</div>
    </div>
  );
}

const TONE = {
  // statuses
  active: "teal", ended: "", escalated: "amber", resolved: "green", open: "blue", pending: "amber",
  assigned: "violet", in_review: "teal", draft: "", archived: "",
  // priorities
  urgent: "red", high: "amber", medium: "blue", low: "",
  // quality
  good: "green", needs_review: "amber", poor: "red",
  // sources
  kb: "teal", ai: "violet", smalltalk: "", fallback: "amber", escalation: "red", clarify: "",
  // sentiment
  positive: "green", neutral: "", negative: "amber", angry: "red",
};
const LABEL = { kb: "Knowledge base", ai: "AI generated", in_review: "In review", needs_review: "Needs review" };

export function Badge({ value, dot = true, children }) {
  if (!value && !children) return <span className="muted">—</span>;
  return (
    <span className={`badge ${TONE[value] || ""}`}>
      {dot && <span className="dot" />}
      {children || LABEL[value] || humanize(value)}
    </span>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="alert error" role="alert">
      <AlertTriangle size={16} />
      <div style={{ flex: 1 }}>{error}</div>
      {onRetry && <button className="btn sm" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Switch({ on, onChange, disabled, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} className={`switch ${on ? "on" : ""}`} disabled={disabled} onClick={() => onChange?.(!on)} />
  );
}

/* ---------------- data hook ---------------- */
export function useAsync(fn, deps) {
  const [state, setState] = useState({ loading: true, error: null, data: null });
  const run = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await fn();
      setState({ loading: false, error: null, data });
    } catch (e) {
      setState({ loading: false, error: e.message, data: null });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { run(); }, [run]);
  return { ...state, reload: run, setData: (data) => setState((s) => ({ ...s, data })) };
}
