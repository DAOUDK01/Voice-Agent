import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CheckCircle2, Copy, Headphones, MessageSquare, Send, Ticket } from "lucide-react";
import { api, uid } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useInterval } from "../lib/hooks";
import { dateTime, hasUrdu, time } from "../lib/format";
import { Button, Modal, PriorityBadge, StatusBadge, useToast } from "./ui";

// Customer popup for complaint events: complaint registered (tracking token), agent assigned,
// new reply from support, resolved. Polls the notification feed; the call page can trigger an
// immediate check with window.dispatchEvent(new Event("ticket-alerts:check")).
const KINDS = [
  { test: /^New reply/i, title: "New reply from customer support", icon: MessageSquare },
  { test: /^Agent assigned/i, title: "An agent has been assigned", icon: Headphones },
  { test: /Resolved$/i, title: "Your complaint has been resolved", icon: CheckCircle2 },
  { test: /created$/i, title: "Complaint registered", icon: Ticket },
];
const kindOf = (n) => KINDS.find((k) => k.test.test(n.title)) || { title: "Complaint update", icon: Ticket };
const ticketIdOf = (n) => Number((n.link || "").match(/\/app\/complaints\/(\d+)/)?.[1]) || null;
const DAY = 24 * 3600 * 1000;

export default function TicketAlerts() {
  const { user } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [queue, setQueue] = useState([]); // [{ ticket, notes: [notification] }]
  const [copied, setCopied] = useState(false);
  const [reply, setReply] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const toast = useToast();
  const seen = useRef(null);
  const key = `ticketAlerts.seen.${user?.id}`;

  const check = useCallback(async () => {
    let data;
    try { data = await api("/api/customer/notifications"); } catch { return; }
    if (seen.current === null) {
      try { seen.current = new Set(JSON.parse(sessionStorage.getItem(key) || "[]")); } catch { seen.current = new Set(); }
    }
    const fresh = data.items.filter((n) => n.type === "ticket" && !n.read_at && !seen.current.has(n.id)
      && Date.now() - new Date(n.created_at).getTime() < DAY && ticketIdOf(n));
    if (!fresh.length) return;
    fresh.forEach((n) => seen.current.add(n.id));
    try { sessionStorage.setItem(key, JSON.stringify([...seen.current].slice(-200))); } catch { /* unavailable */ }
    const byTicket = new Map();
    fresh.forEach((n) => { const id = ticketIdOf(n); byTicket.set(id, [...(byTicket.get(id) || []), n]); });
    const entries = [];
    for (const [id, notes] of byTicket) {
      // Already looking at this complaint: the page shows the change itself.
      if (loc.pathname === `/app/complaints/${id}`) {
        api("/api/customer/notifications/read", { method: "POST", body: { ids: notes.map((n) => n.id) } }).catch(() => {});
        continue;
      }
      try { entries.push({ ticket: await api(`/api/customer/tickets/${id}`), notes: notes.sort((a, b) => b.id - a.id) }); } catch { /* not visible */ }
    }
    if (entries.length) setQueue((q) => [...q.filter((e) => !entries.some((x) => x.ticket.id === e.ticket.id)), ...entries]);
  }, [key, loc.pathname]);

  useEffect(() => { check(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(check, 5000, !!user);
  useEffect(() => {
    const h = () => check();
    window.addEventListener("ticket-alerts:check", h);
    return () => window.removeEventListener("ticket-alerts:check", h);
  }, [check]);

  const current = queue[0];
  const close = async (go) => {
    if (!current) return;
    setQueue((q) => q.slice(1));
    setCopied(false); setReply(""); setSent(false);
    api("/api/customer/notifications/read", { method: "POST", body: { ids: current.notes.map((n) => n.id) } }).catch(() => {});
    if (go) nav(`/app/complaints/${current.ticket.id}`);
  };
  const closeRef = useRef(close);
  closeRef.current = close;
  const dismiss = useCallback(() => closeRef.current(false), []); // stable: keeps focus in the reply box while typing
  if (!current) return null;
  const t = current.ticket;
  const latest = current.notes[0];
  const kind = kindOf(latest);
  const Icon = kind.icon;
  const isReply = /^New reply/i.test(latest.title);
  // The agent's own words, newest last (up to three since the customer last looked).
  const agentMsgs = (t.messages || []).filter((m) => m.sender === "agent").slice(-3);
  const send = async (e) => {
    e.preventDefault();
    if (!reply.trim() || sending) return;
    setSending(true);
    try {
      await api(`/api/customer/tickets/${t.id}/messages`, { method: "POST", body: { text: reply.trim(), client_msg_id: uid() } });
      setSent(true); setReply("");
    } catch (err) { toast(err.message, "error"); } finally { setSending(false); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(t.reference); setCopied(true); } catch { /* clipboard blocked */ } };

  return (
    <Modal open title={kind.title} onClose={dismiss} labelledBy="ticket-alert-title"
      footer={<><Button onClick={() => close(false)}>OK</Button><Button variant="primary" onClick={() => close(true)}>View complaint</Button></>}>
      <div className="col" style={{ gap: 14 }} data-testid="ticket-alert">
        <div className="ticket-token">
          <Icon size={22} aria-hidden />
          <div className="grow">
            <div className="tiny muted">Tracking ID</div>
            <div className="ticket-token-ref num" aria-label={`Tracking ID ${t.reference}`}>{t.reference}</div>
          </div>
          <button type="button" className="btn ghost sm" onClick={copy} aria-label="Copy tracking ID"><Copy size={14} /> {copied ? "Copied" : "Copy"}</button>
        </div>
        {isReply && agentMsgs.length ? (
          <div className="col" style={{ gap: 8 }} aria-label="Message from customer support">
            {agentMsgs.map((m) => (
              <div key={m.id} className={`bubble agent ${hasUrdu(m.text) ? "urdu-text" : ""}`} dir="auto" style={{ maxWidth: "100%" }}>
                <div className="bubble-meta"><Headphones size={12} aria-hidden /> {m.sender_name || "Agent"} · Customer support · {time(m.created_at)}</div>
                {m.text}
              </div>
            ))}
            {t.status !== "closed" && (sent ? <p className="small" style={{ color: "var(--green)" }}>Reply sent. The agent will see it right away.</p> : (
              <form className="row" style={{ gap: 8 }} onSubmit={send}>
                <label htmlFor="alert-reply" className="sr-only">Reply to the agent</label>
                <input id="alert-reply" className="input grow" dir="auto" value={reply} maxLength={2000} onChange={(e) => setReply(e.target.value)} placeholder="Write a reply…" />
                <Button variant="primary" type="submit" icon={Send} loading={sending} disabled={!reply.trim()} aria-label="Send reply">Send</Button>
              </form>
            ))}
          </div>
        ) : <p className="small" dir="auto">{latest.body}</p>}
        <dl className="kv">
          <dt>Status</dt><dd><StatusBadge s={t.status} label={t.status_label} /></dd>
          <dt>Issue</dt><dd>{t.category} · {t.department?.name}</dd>
          <dt>Priority</dt><dd><PriorityBadge p={t.priority} /></dd>
          <dt>Agent</dt><dd>{t.agent_name || "Waiting for the next available agent"}</dd>
          <dt>Opened</dt><dd>{dateTime(t.created_at)}</dd>
        </dl>
        {queue.length > 1 && <p className="tiny muted">{queue.length - 1} more complaint update{queue.length > 2 ? "s" : ""} after this.</p>}
      </div>
    </Modal>
  );
}
