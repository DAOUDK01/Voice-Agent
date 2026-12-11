import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle, ArrowRightLeft, Bot, CheckCircle2, Hand, Headphones, Inbox, Lock, MessageSquare, PauseCircle, Search,
  Send, ShieldAlert, StickyNote, Undo2, UserCheck, UserRound,
} from "lucide-react";
import { api, qs, uid } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useInterval, useResource } from "../../lib/hooks";
import { dateTime, hasUrdu, mb, relative, rupees, time, titleCase } from "../../lib/format";
import {
  Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, Modal, PriorityBadge, Segmented, Select, Skeleton,
  StatusBadge, useToast,
} from "../../components/ui";

// Scoped layout styles for the console (shared stylesheet is not modified).
const CSS = `
.ac-split { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 18px; align-items: start; }
.ac-work { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 18px; align-items: start; }
.ac-list { max-height: calc(100vh - 290px); min-height: 280px; overflow-y: auto; }
.ac-item { border-left: 3px solid transparent; }
.ac-item.st-waiting, .ac-item.st-open, .ac-item.st-reopened { border-left-color: var(--amber); }
.ac-item.st-assigned { border-left-color: var(--blue); }
.ac-item.st-in_progress, .ac-item.st-awaiting_customer { border-left-color: var(--green); }
.ac-item.st-resolved, .ac-item.st-closed { border-left-color: var(--line-strong); opacity: .75; }
.ac-chat { display: flex; flex-direction: column; height: calc(100vh - 250px); min-height: 460px; }
.ac-chat .transcript { flex: 1; max-height: none; }
.ac-unread { background: var(--red); color: #fff; font-size: 11px; font-weight: 700; border-radius: 99px; padding: 0 7px; line-height: 18px; }
.ac-state { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; }
.ac-side { display: flex; flex-direction: column; gap: 14px; }
.ac-note { background: var(--amber-soft); border-radius: 10px; padding: 10px 12px; font-size: 13px; }
.ac-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.ac-filters { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
@media (max-width: 1280px) { .ac-work { grid-template-columns: minmax(0, 1fr); } .ac-chat { height: 560px; } }
@media (max-width: 1000px) { .ac-split { grid-template-columns: minmax(0, 1fr); } .ac-list { max-height: 420px; } }
`;

const CONNECTION = {
  open: { label: "Waiting", tone: "amber" },
  waiting: { label: "Waiting in queue", tone: "amber" },
  reopened: { label: "Reopened – waiting", tone: "amber" },
  assigned: { label: "Assigned – not accepted", tone: "blue" },
  in_progress: { label: "Connected", tone: "green" },
  awaiting_customer: { label: "Awaiting customer", tone: "green" },
  resolved: { label: "Resolved", tone: "" },
  closed: { label: "Closed", tone: "" },
};

const PRIORITY_OPTS = [
  { value: "", label: "All priorities" }, { value: "critical", label: "Critical" }, { value: "high", label: "High" },
  { value: "medium", label: "Medium" }, { value: "standard", label: "Standard" },
];
const STATUS_OPTS = [
  { value: "", label: "All statuses" }, { value: "waiting", label: "Waiting" }, { value: "assigned", label: "Assigned" },
  { value: "in_progress", label: "In progress" }, { value: "awaiting_customer", label: "Awaiting customer" },
  { value: "reopened", label: "Reopened" }, { value: "resolved", label: "Resolved" }, { value: "closed", label: "Closed" },
];

function ConnDot({ status }) {
  const c = CONNECTION[status] || { label: status, tone: "" };
  return <span className="ac-state" style={{ color: c.tone ? `var(--${c.tone})` : "var(--muted)" }}><span className={`dot ${c.tone}`} />{c.label}</span>;
}

// ------------------------------------------------------------------ header
function AgentHeader({ me, onChange }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const set = async (availability) => {
    if (!me || availability === me.availability) return;
    setBusy(true);
    try {
      const r = await api("/api/agent/availability", { method: "PUT", body: { availability } });
      toast(r.assigned_from_queue ? `You're ${availability}. ${r.assigned_from_queue} queued ticket(s) assigned to you.` : `You're now ${availability}.`, "success");
      onChange();
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <div className="page-head">
      <div>
        <h2>Support console</h2>
        <p className="row wrap" style={{ gap: 8 }}>
          {me ? <>
            <Badge tone="violet"><Headphones size={12} aria-hidden /> {me.department?.name || "No department"}</Badge>
            <span className="small">{me.active_tickets} active · {me.queued_in_department} waiting in your department queue</span>
          </> : <Skeleton w={260} h={18} />}
        </p>
      </div>
      <div className="col" style={{ gap: 6, alignItems: "flex-end" }}>
        <span className="small muted bold" id="avail-label">Availability</span>
        <div aria-labelledby="avail-label" aria-busy={busy}>
          <Segmented label="Availability" value={me?.availability || "offline"} onChange={set}
            options={[{ value: "online", label: "● Online" }, { value: "busy", label: "Busy" }, { value: "offline", label: "Offline" }]} />
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ ticket list
function TicketList({ selectedId, onSelect, refreshKey }) {
  const [scope, setScope] = useState("mine");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [priority, setPriority] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(qInput.trim()), 300); return () => clearTimeout(t); }, [qInput]);
  const path = `/api/agent/tickets${qs({ scope, q, priority, status })}`;
  const { data, error, loading, reload } = useResource(path, [refreshKey]);
  useInterval(() => reload(true), 4000);
  const items = data?.items || [];
  return (
    <Card>
      <div className="card-body col" style={{ gap: 10, paddingBottom: 12 }}>
        <div role="tablist" aria-label="Ticket lists" className="segmented" style={{ width: "100%" }}>
          {[["mine", "My tickets"], ["queue", "Department queue"]].map(([v, l]) => (
            <button key={v} role="tab" aria-selected={scope === v} style={{ flex: 1 }} onClick={() => setScope(v)}>{l}</button>
          ))}
        </div>
        <div className="input-group">
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Search reference, reason or customer" value={qInput} onChange={(e) => setQInput(e.target.value)} aria-label="Search tickets" />
        </div>
        <div className="ac-filters">
          <Select label="Filter by priority" value={priority} onChange={setPriority} options={PRIORITY_OPTS} />
          <Select label="Filter by status" value={status} onChange={setStatus} options={STATUS_OPTS} />
        </div>
      </div>
      <div className="ac-list" role="list" aria-label={scope === "mine" ? "My tickets" : "Department queue"}>
        {loading && !data && <div className="col" style={{ padding: 16 }}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={64} />)}</div>}
        {error && !data && <ErrorState error={error} onRetry={reload} />}
        {data && items.length === 0 && (
          <EmptyState icon={Inbox} title={scope === "mine" ? "No tickets assigned to you" : "The queue is empty"}>
            {scope === "mine" ? "Go online to receive tickets automatically, or claim one from the department queue." : "New escalations for your department will appear here."}
          </EmptyState>
        )}
        {items.map((t) => (
          <div key={t.id} role="listitem">
            <button type="button" onClick={() => onSelect(t.id)} aria-current={selectedId === t.id ? "true" : undefined}
              className={`list-item ac-item st-${t.status} ${selectedId === t.id ? "selected" : ""}`}
              style={{ width: "100%", textAlign: "left", background: selectedId === t.id ? undefined : "transparent", border: 0, borderBottom: "1px solid var(--line)", font: "inherit", color: "inherit" }}>
              <div className="row between">
                <span className="bold small num">{t.reference}</span>
                <span className="row" style={{ gap: 6 }}>
                  {t.unread > 0 && <span className="ac-unread" aria-label={`${t.unread} unread`}>{t.unread}</span>}
                  <PriorityBadge p={t.priority} />
                </span>
              </div>
              <div className="small ellipsis">{t.customer_name} · {t.category}</div>
              <div className="tiny muted ellipsis">{t.reason}</div>
              <div className="row between">
                <ConnDot status={t.status} />
                <span className="tiny muted">{t.handover ? "Live handover · " : ""}{relative(t.created_at)}</span>
              </div>
            </button>
          </div>
        ))}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ transcript
const SENDER = {
  customer: { label: "Customer", icon: UserRound },
  ai: { label: "AI assistant", icon: Bot },
  agent: { label: "Agent", icon: Headphones },
};

function Message({ m, myName }) {
  if (m.sender === "system") return <div className="bubble system" role="note">{m.text}</div>;
  const s = SENDER[m.sender] || SENDER.customer;
  const Icon = s.icon;
  const cls = m.sender === "customer" ? "ai" : m.sender === "ai" ? "ai" : "agent";
  const style = m.sender === "agent"
    ? { alignSelf: "flex-end" }
    : m.sender === "customer"
      ? { alignSelf: "flex-start", background: "var(--surface)", border: "1px solid var(--line-strong)" }
      : { alignSelf: "flex-start", background: "var(--violet-soft)", borderColor: "transparent" };
  const label = m.sender === "agent" ? (m.sender_name && m.sender_name !== myName ? m.sender_name : "You") : s.label;
  return (
    <div className={`bubble ${cls} ${hasUrdu(m.text) ? "urdu-text" : ""}`} style={{ ...style, opacity: m.pending ? 0.6 : 1 }} dir="auto">
      <div className="bubble-meta"><Icon size={12} aria-hidden /> {label} · {m.pending ? "Sending…" : time(m.created_at)}{m.input_mode === "voice" ? " · voice" : ""}</div>
      {m.text}
    </div>
  );
}

function Conversation({ ticket, messages, isMine, onSend }) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const ref = useRef(null);
  const atBottom = useRef(true);
  const { user } = useAuth();
  const canChat = isMine && ["assigned", "in_progress", "awaiting_customer"].includes(ticket.status);
  useEffect(() => {
    const el = ref.current;
    if (el && atBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages.length]);
  const send = async () => {
    const body = text.trim();
    if (!body || sending) return;
    setSending(true);
    setText("");
    const ok = await onSend(body);
    if (!ok) setText(body);
    setSending(false);
  };
  const mode = ticket.conversation_mode;
  return (
    <Card className="ac-chat">
      <div className="card-head">
        <h3 className="row" style={{ gap: 8 }}><MessageSquare size={16} aria-hidden /> Live conversation</h3>
        <ConnDot status={ticket.status} />
      </div>
      {mode === "human" && isMine && (
        <div style={{ padding: "10px 16px 0" }}><Alert tone="green" icon={PauseCircle}>AI paused — you own this conversation. Automated answers stay off until you hand back.</Alert></div>
      )}
      {mode === "handover_pending" && (
        <div style={{ padding: "10px 16px 0" }}><Alert tone="amber" icon={Hand}>Customer is waiting for an agent to accept. The AI is paused for this customer.</Alert></div>
      )}
      <div className="transcript" ref={ref} aria-live="polite" aria-label="Conversation transcript"
        onScroll={(e) => { const el = e.currentTarget; atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60; }}>
        {messages.length === 0 && <div className="state small">No messages in this conversation yet.</div>}
        {messages.map((m) => <Message key={m.id} m={m} myName={user?.full_name?.split(" ")[0]} />)}
      </div>
      {canChat ? (
        <div className="composer">
          <label htmlFor="agent-reply" className="sr-only">Reply to customer</label>
          <textarea id="agent-reply" className="textarea" rows={2} style={{ minHeight: 44 }} placeholder={ticket.status === "assigned" ? "Write your first reply — sending it accepts the ticket and connects you…" : "Reply to the customer… (Enter to send, Shift+Enter for a new line)"}
            value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} dir="auto"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
          <Button variant="primary" icon={Send} loading={sending} disabled={!text.trim()} onClick={send} aria-label="Send reply">Send</Button>
        </div>
      ) : (
        <div className="composer small muted" style={{ alignItems: "center" }}>
          <Lock size={14} aria-hidden />
          {!isMine ? "Claim this ticket to work on it." : ticket.status === "assigned" ? "Accept the ticket to connect to the customer's live chat."
            : ["resolved", "closed"].includes(ticket.status) ? "This ticket is " + ticket.status + "; the chat is read-only." : "Chat is not available in this state."}
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ context panel
const VERIFY = {
  matching_transaction: { tone: "green", title: "Matching transaction found", text: "A recorded deduction matches the customer's claim." },
  ambiguous: { tone: "amber", title: "Several possible matches", text: "More than one deduction could match; confirm the details with the customer." },
  no_match: { tone: "amber", title: "No matching deduction", text: "No record matched. Absence of a match is not proof the claim is false." },
  insufficient_evidence: { tone: "blue", title: "Insufficient detail to match", text: "The customer gave no amount; recent deductions are listed for review. Absence of a match is not proof the claim is false." },
  unavailable: { tone: "red", title: "Verification unavailable", text: "Records could not be checked automatically. Verify manually." },
};

function Verification({ v }) {
  if (!v) return <p className="small muted">No automated verification was recorded for this ticket.</p>;
  if (v.diagnostics) {
    const d = v.diagnostics;
    return (
      <dl className="kv">
        <dt>Area</dt><dd>{d.city}</dd>
        <dt>Outage</dt><dd>{d.outage ? <Badge tone="red">{d.outage.service} · {d.outage.severity} (simulated)</Badge> : "None recorded"}</dd>
        <dt>Active packages</dt><dd>{d.active_packages}</dd>
        <dt>Data remaining</dt><dd>{mb(d.data_remaining_mb)}</dd>
        <dt>Account</dt><dd style={{ textTransform: "capitalize" }}>{d.account_status}</dd>
      </dl>
    );
  }
  const meta = VERIFY[v.result] || { tone: "", title: titleCase(v.result), text: "" };
  return (
    <div className="col" style={{ gap: 10 }}>
      <Alert tone={meta.tone} icon={v.result === "matching_transaction" ? CheckCircle2 : AlertTriangle}>
        <strong>{meta.title}</strong><div className="small">{meta.text}</div>
      </Alert>
      <dl className="kv">
        <dt>Claimed amount</dt><dd>{v.claimed_amount_paisa ? rupees(v.claimed_amount_paisa) : "Not stated"}</dd>
        <dt>Window checked</dt><dd>{v.window || "–"}</dd>
        <dt>Deductions in window</dt><dd>{v.deductions_in_window ?? "–"}</dd>
      </dl>
      {v.candidates?.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Reference</th><th>Amount</th><th>Description</th><th>When</th></tr></thead>
            <tbody>
              {v.candidates.map((c) => (
                <tr key={c.reference}><td className="small num">{c.reference}</td><td className="num">{c.amount}</td><td className="small">{c.description}</td><td className="tiny">{dateTime(c.created_at)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Notes({ ticket, isMine, onAdded }) {
  const [body, setBody] = useState("");
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const add = async () => {
    if (!body.trim()) return;
    setSaving(true);
    try {
      await api(`/api/agent/tickets/${ticket.id}/notes`, { method: "POST", body: { body: body.trim() } });
      setBody("");
      onAdded();
    } catch (e) { toast(e.message, "error"); } finally { setSaving(false); }
  };
  return (
    <div className="col" style={{ gap: 8 }}>
      {(ticket.notes || []).length === 0 && <p className="small muted">No internal notes yet.</p>}
      {(ticket.notes || []).map((n) => (
        <div key={n.id} className="ac-note"><div className="tiny bold">{n.author} · {dateTime(n.created_at)}</div><div style={{ whiteSpace: "pre-wrap" }}>{n.body}</div></div>
      ))}
      {isMine && (
        <>
          <label htmlFor="note" className="sr-only">Internal note</label>
          <textarea id="note" className="textarea" rows={2} placeholder="Add a private note (never shown to the customer)" value={body} maxLength={2000} onChange={(e) => setBody(e.target.value)} />
          <Button size="sm" icon={StickyNote} loading={saving} disabled={!body.trim()} onClick={add}>Add note</Button>
        </>
      )}
    </div>
  );
}

function ContextPanel({ ticket, isMine, reload }) {
  const c = ticket.customer;
  return (
    <div className="ac-side">
      <Card title="Customer">
        <div className="card-body">
          {c ? (
            <dl className="kv">
              <dt>Name</dt><dd>{c.full_name}</dd>
              <dt>Mobile</dt><dd className="num">{c.masked_phone}</dd>
              <dt>City</dt><dd>{c.city}</dd>
              <dt>Balance</dt><dd className="num">{rupees(c.balance_paisa)}</dd>
              <dt>Account</dt><dd><Badge tone={c.account_status === "active" ? "green" : "red"}>{c.account_status}</Badge></dd>
            </dl>
          ) : <p className="small muted">Customer details unavailable.</p>}
        </div>
      </Card>
      <Card title="Verification evidence"><div className="card-body"><Verification v={ticket.verification} /></div></Card>
      {ticket.troubleshooting?.length > 0 && (
        <Card title="Troubleshooting already tried">
          <ol className="card-body small" style={{ margin: 0, paddingLeft: 36 }}>
            {ticket.troubleshooting.map((s) => <li key={s.step}>{s.guidance}</li>)}
          </ol>
        </Card>
      )}
      <Card title="Previous AI handling">
        <div className="card-body col" style={{ gap: 10 }}>
          {ticket.conversation_summary && <p className="small">{ticket.conversation_summary}</p>}
          {(ticket.ai_attempts || []).length === 0 && <p className="small muted">No AI decisions recorded for this conversation.</p>}
          {(ticket.ai_attempts || []).slice(0, 6).map((a) => (
            <div key={a.turn_id} style={{ borderBottom: "1px dashed var(--line)", paddingBottom: 8 }}>
              <div className="small" dir="auto">“{a.redacted_query}”</div>
              <div className="row wrap" style={{ gap: 6, marginTop: 4 }}>
                <Badge>{titleCase(a.intent)}</Badge><Badge tone="blue">{a.final_action}</Badge>
                {a.sentiment_label && a.sentiment_label !== "neutral" && <Badge tone={a.sentiment_label === "positive" ? "green" : "amber"}>{a.sentiment_label}</Badge>}
                <span className="tiny muted">{relative(a.created_at)}</span>
              </div>
              {a.policy_reason && <div className="tiny muted" style={{ marginTop: 3 }}>{a.policy_reason}</div>}
            </div>
          ))}
        </div>
      </Card>
      <Card title="Status timeline">
        <div className="card-body">
          <div className="timeline">
            {(ticket.history || []).map((h, i, arr) => (
              <div key={i} className={`tl-item ${i === arr.length - 1 ? "current" : "done"}`}>
                <div className="small bold">{titleCase(h.to_status)}</div>
                {h.note && <div className="small muted">{h.note}</div>}
                <div className="tiny muted">{dateTime(h.created_at)}</div>
              </div>
            ))}
          </div>
        </div>
      </Card>
      <Card title={<span className="row" style={{ gap: 6 }}><Lock size={14} aria-hidden /> Internal notes</span>}>
        <div className="card-body"><Notes ticket={ticket} isMine={isMine} onAdded={reload} /></div>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ actions
function Actions({ ticket, isMine, onDone }) {
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const [resolveOpen, setResolveOpen] = useState(false);
  const [resolveNote, setResolveNote] = useState("");
  const [resolveErr, setResolveErr] = useState("");
  const [handbackOpen, setHandbackOpen] = useState(false);
  const [releaseOpen, setReleaseOpen] = useState(false);
  const [reassignOpen, setReassignOpen] = useState(false);
  const [agents, setAgents] = useState(null);
  const [target, setTarget] = useState("");
  const [reNote, setReNote] = useState("");

  const call = async (key, path, body, success) => {
    setBusy(key);
    try {
      await api(`/api/agent/tickets/${ticket.id}/${path}`, { method: "POST", body: body || {} });
      if (success) toast(success, "success");
      await onDone(key);
      return true;
    } catch (e) {
      toast(e.code === "already_claimed" ? "Another agent already claimed this ticket." : e.message, "error");
      if (e.status === 409) onDone("refresh");
      return false;
    } finally { setBusy(""); }
  };

  const openReassign = async () => {
    setReassignOpen(true);
    setTarget("");
    setReNote("");
    try { setAgents((await api("/api/agent/agents")).items); } catch (e) { toast(e.message, "error"); setAgents([]); }
  };

  const s = ticket.status;
  const queueable = ["open", "waiting", "reopened"].includes(s) && !ticket.assigned_agent_id;
  const open = ["assigned", "in_progress", "awaiting_customer", "reopened"].includes(s);
  return (
    <>
      <div className="ac-actions">
        {queueable && <Button variant="primary" icon={Hand} loading={busy === "claim"} onClick={() => call("claim", "claim", null, "Ticket claimed. Write a reply to connect with the customer.")}>Claim ticket</Button>}
        {isMine && s === "assigned" && <Button variant="primary" icon={UserCheck} loading={busy === "accept"} onClick={() => call("accept", "accept", null, "Connected. The AI is paused for this customer.")}>Accept & connect</Button>}
        {isMine && s === "in_progress" && <Button icon={PauseCircle} loading={busy === "await"} onClick={() => call("await", "status", { status: "awaiting_customer", note: "Waiting for customer reply" })}>Awaiting customer</Button>}
        {isMine && s === "awaiting_customer" && <Button icon={MessageSquare} loading={busy === "resume"} onClick={() => call("resume", "status", { status: "in_progress" })}>Back to in progress</Button>}
        {isMine && ["in_progress", "awaiting_customer"].includes(s) && <Button variant="dark" icon={CheckCircle2} onClick={() => { setResolveOpen(true); setResolveErr(""); }}>Resolve</Button>}
        {isMine && ticket.conversation_mode === "human" && <Button icon={Bot} onClick={() => setHandbackOpen(true)}>Hand back to AI</Button>}
        {isMine && open && <Button icon={ArrowRightLeft} onClick={openReassign}>Reassign</Button>}
        {isMine && ["assigned", "in_progress"].includes(s) && <Button variant="ghost" icon={Undo2} onClick={() => setReleaseOpen(true)}>Release to queue</Button>}
      </div>

      <Modal open={resolveOpen} title={`Resolve ${ticket.reference}`} onClose={() => setResolveOpen(false)}
        footer={<><Button onClick={() => setResolveOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy === "resolve"} onClick={async () => {
            if (resolveNote.trim().length < 5) { setResolveErr("Describe how the issue was resolved (at least 5 characters)."); return; }
            if (await call("resolve", "status", { status: "resolved", note: resolveNote.trim() }, "Ticket resolved. The customer has been notified.")) { setResolveOpen(false); setResolveNote(""); }
          }}>Mark resolved</Button></>}>
        <div className="col">
          <Alert tone="amber" icon={ShieldAlert}>Record your decision here; real refunds/SIM changes are performed in operator systems, not in this sandbox. Do not promise outcomes you have not recorded.</Alert>
          <Field label="Resolution notes" id="res-note" error={resolveErr} hint="Shared with the customer in their complaint timeline.">
            <textarea id="res-note" className="textarea" value={resolveNote} maxLength={2000} onChange={(e) => setResolveNote(e.target.value)} aria-invalid={resolveErr ? "true" : undefined} />
          </Field>
        </div>
      </Modal>

      <ConfirmDialog open={handbackOpen} title="Hand the conversation back to the AI?" confirmLabel="Hand back" loading={busy === "handback"}
        onCancel={() => setHandbackOpen(false)}
        onConfirm={async () => { if (await call("handback", "handback", null, "The AI assistant will answer the customer again.")) setHandbackOpen(false); }}>
        <p>The AI assistant will resume automatic answers for this customer. The ticket stays assigned to you until you resolve or release it.</p>
      </ConfirmDialog>

      <ConfirmDialog open={releaseOpen} title="Release ticket to the queue?" confirmLabel="Release" loading={busy === "release"}
        onCancel={() => setReleaseOpen(false)}
        onConfirm={async () => { if (await call("release", "status", { status: "waiting", note: "Released to the department queue" }, "Ticket returned to the queue.")) setReleaseOpen(false); }}>
        <p>The ticket returns to the department queue and may be assigned to another available agent.</p>
      </ConfirmDialog>

      <Modal open={reassignOpen} title={`Reassign ${ticket.reference}`} onClose={() => setReassignOpen(false)}
        footer={<><Button onClick={() => setReassignOpen(false)}>Cancel</Button>
          <Button variant="primary" disabled={!target} loading={busy === "reassign"} onClick={async () => {
            if (await call("reassign", "reassign", { agent_id: Number(target), note: reNote.trim() || undefined }, "Ticket reassigned.")) setReassignOpen(false);
          }}>Reassign</Button></>}>
        {agents === null ? <Skeleton h={120} /> : (
          <div className="col">
            <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="col">
              <legend className="small bold" style={{ marginBottom: 6 }}>Choose an agent</legend>
              {agents.filter((a) => a.id !== ticket.assigned_agent_id).length === 0 && <p className="small muted">No other active agents.</p>}
              {agents.filter((a) => a.id !== ticket.assigned_agent_id).map((a) => (
                <label key={a.id} className="row card" style={{ padding: "10px 12px", cursor: "pointer", borderColor: String(a.id) === target ? "var(--red)" : undefined }}>
                  <input type="radio" name="agent" value={a.id} checked={String(a.id) === target} onChange={(e) => setTarget(e.target.value)} />
                  <span className="grow"><span className="bold small">{a.full_name}</span> <span className="tiny muted">· {titleCase(a.department)}</span></span>
                  <span className="row" style={{ gap: 6 }}>
                    <span className={`dot ${a.availability === "online" ? "green" : a.availability === "busy" ? "amber" : ""}`} aria-hidden />
                    <span className="tiny" style={{ textTransform: "capitalize" }}>{a.availability}</span>
                    <Badge>{a.active_tickets} active</Badge>
                  </span>
                </label>
              ))}
            </fieldset>
            <Field label="Handover note (optional)" id="re-note">
              <input id="re-note" className="input" value={reNote} maxLength={500} onChange={(e) => setReNote(e.target.value)} />
            </Field>
          </div>
        )}
      </Modal>
    </>
  );
}

// ------------------------------------------------------------------ workspace
function mergeMessages(prev, incoming) {
  const byId = new Map(prev.filter((m) => !m.pending).map((m) => [m.id, m]));
  incoming.forEach((m) => byId.set(m.id, m));
  const real = [...byId.values()].sort((a, b) => a.id - b.id);
  const realClientIds = new Set(real.map((m) => m.client_msg_id).filter(Boolean));
  const pending = prev.filter((m) => m.pending && !realClientIds.has(m.client_msg_id));
  return [...real, ...pending];
}

function Workspace({ id, onListChange, onGone }) {
  const { user } = useAuth();
  const toast = useToast();
  const [ticket, setTicket] = useState(null);
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState(null);
  const lastId = useRef(0);
  const lastRead = useRef(0);
  const loaded = useRef(false);

  const load = useCallback(async (full = false) => {
    try {
      const after = full ? 0 : lastId.current;
      const r = await api(`/api/agent/tickets/${id}?after=${after}`);
      const { messages: msgs, ...rest } = r;
      setTicket(rest);
      loaded.current = true;
      setError(null);
      if (full) setMessages((prev) => mergeMessages(prev.filter((m) => m.pending), msgs));
      else if (msgs.length) setMessages((prev) => mergeMessages(prev, msgs));
      if (msgs.length) lastId.current = Math.max(lastId.current, ...msgs.map((m) => m.id));
      const isMine = rest.assigned_agent_id === user?.id;
      if (isMine && lastId.current > lastRead.current) {
        lastRead.current = lastId.current;
        api(`/api/agent/tickets/${id}/read`, { method: "POST" }).then(() => onListChange()).catch(() => {});
      }
    } catch (e) {
      if ((e.status === 404 || e.status === 403) && loaded.current) { onGone?.(true); return; }
      setError(e);
    }
  }, [id, user?.id, onListChange, onGone]);

  useEffect(() => {
    lastId.current = 0;
    lastRead.current = 0;
    loaded.current = false;
    setTicket(null);
    setMessages([]);
    setError(null);
    load(true);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(() => load(false), 2500, !!ticket);

  const send = async (text) => {
    const client_msg_id = uid();
    setMessages((prev) => [...prev, { id: `p-${client_msg_id}`, client_msg_id, pending: true, sender: "agent", text, sender_name: user?.full_name?.split(" ")[0], created_at: new Date().toISOString() }]);
    try {
      const r = await api(`/api/agent/tickets/${id}/messages`, { method: "POST", body: { text, client_msg_id } });
      setMessages((prev) => mergeMessages(prev, [r.message]));
      lastId.current = Math.max(lastId.current, r.message.id);
      lastRead.current = lastId.current;
      return true;
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.client_msg_id !== client_msg_id || !m.pending));
      toast(e.message, "error");
      if (e.status === 409) load(true);
      return false;
    }
  };

  const afterAction = async (key) => {
    onListChange();
    if (key === "release" || key === "reassign") { onGone?.(true); return; }
    await load(false);
  };

  if (error && !ticket) {
    return <Card><ErrorState error={error.status === 404 ? { message: "This ticket is not available to you. It may have been reassigned or claimed by another agent." } : error} onRetry={() => load(true)} /></Card>;
  }
  if (!ticket) {
    return <div className="ac-work"><Skeleton h={520} style={{ borderRadius: 14 }} /><Skeleton h={520} style={{ borderRadius: 14 }} /></div>;
  }
  const isMine = ticket.assigned_agent_id === user?.id;
  return (
    <div className="col" style={{ gap: 16 }}>
      <Card>
        <div className="card-body col" style={{ gap: 12 }}>
          <div className="row between wrap" style={{ gap: 12 }}>
            <div className="col" style={{ gap: 4 }}>
              <div className="row wrap" style={{ gap: 8 }}>
                <h3 style={{ fontSize: 18 }} className="num">{ticket.reference}</h3>
                <PriorityBadge p={ticket.priority} />
                <StatusBadge s={ticket.status} label={ticket.status_label} />
                {ticket.handover ? <Badge tone="violet">Live handover</Badge> : <Badge>Logged complaint</Badge>}
              </div>
              <div className="small muted">{ticket.category} · {ticket.department?.name} · opened {dateTime(ticket.created_at)}{ticket.agent_name ? ` · ${isMine ? "assigned to you" : `assigned to ${ticket.agent_name}`}` : " · unassigned"}</div>
            </div>
            <ConnDot status={ticket.status} />
          </div>
          <p className="small" dir="auto"><strong>Reason:</strong> {ticket.reason}</p>
          {ticket.resolution_notes && <Alert tone="green" icon={CheckCircle2}><strong>Resolution:</strong> {ticket.resolution_notes}</Alert>}
          {error && <Alert tone="amber" icon={AlertTriangle}>Connection issue — retrying. {error.message}</Alert>}
          <Actions ticket={ticket} isMine={isMine} onDone={afterAction} />
        </div>
      </Card>
      <div className="ac-work">
        <Conversation ticket={ticket} messages={messages} isMine={isMine} onSend={send} />
        <ContextPanel ticket={ticket} isMine={isMine} reload={() => load(false)} />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ assignment popup
// Pops up when a ticket is assigned to this agent by the system or another agent/admin (not when
// the agent claims it themselves: that ticket is already open on screen).
function AssignmentAlerts({ selectedId, onOpen }) {
  const known = useRef(null);
  const [queue, setQueue] = useState([]);
  const check = useCallback(async () => {
    let items;
    try { items = (await api("/api/agent/tickets?scope=mine")).items; } catch { return; }
    const open = items.filter((t) => ["assigned", "in_progress", "awaiting_customer"].includes(t.status));
    if (known.current === null) {
      known.current = new Set(open.filter((t) => t.status !== "assigned").map((t) => t.id)); // first load: announce only not-yet-accepted tickets
    }
    const fresh = open.filter((t) => !known.current.has(t.id));
    fresh.forEach((t) => known.current.add(t.id));
    const show = fresh.filter((t) => t.id !== selectedId);
    if (show.length) setQueue((q) => [...q, ...show]);
  }, [selectedId]);
  useEffect(() => { check(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(check, 4000);
  const t = queue[0];
  if (!t) return null;
  const next = (open) => { setQueue((q) => q.slice(1)); if (open) onOpen(t.id); };
  return (
    <Modal open title="New ticket assigned to you" onClose={() => next(false)} labelledBy="assign-alert-title"
      footer={<><Button onClick={() => next(false)}>Later</Button><Button variant="primary" icon={Headphones} onClick={() => next(true)}>Open ticket</Button></>}>
      <div className="col" style={{ gap: 12 }} data-testid="assignment-alert">
        <div className="row between wrap" style={{ gap: 8, padding: "12px 14px", borderRadius: 12, background: "var(--surface-2)", border: "1px dashed var(--line-strong)" }}>
          <div>
            <div className="tiny muted">Ticket</div>
            <div className="num" style={{ fontSize: 22, fontWeight: 800, letterSpacing: ".04em" }}>{t.reference}</div>
          </div>
          <div className="row" style={{ gap: 6 }}><PriorityBadge p={t.priority} />{t.handover ? <Badge tone="violet">Live handover</Badge> : <Badge>Logged complaint</Badge>}</div>
        </div>
        <dl className="kv">
          <dt>Customer</dt><dd>{t.customer_name}</dd>
          <dt>Issue</dt><dd>{t.category} · {t.department_name}</dd>
          <dt>Reason</dt><dd dir="auto">{t.reason}</dd>
          <dt>Opened</dt><dd>{relative(t.created_at)}</dd>
        </dl>
        <p className="tiny muted">{t.handover ? "The customer is waiting in a live chat. Open the ticket and send a reply to connect." : "Open the ticket and reply; your first reply connects you to the customer."}
          {queue.length > 1 ? ` ${queue.length - 1} more new ticket(s) after this.` : ""}</p>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ page
export default function AgentConsole() {
  const { id } = useParams();
  const navigate = useNavigate();
  const selectedId = id ? Number(id) : null;
  const [refreshKey, setRefreshKey] = useState(0);
  const me = useResource("/api/agent/me", [refreshKey]);
  useInterval(() => me.reload(true), 8000);
  const bump = useCallback(() => setRefreshKey((k) => k + 1), []);
  const onGone = useCallback((navigateAway) => { bump(); if (navigateAway) navigate("/agent"); }, [bump, navigate]);
  const offline = me.data?.availability === "offline";
  const header = useMemo(() => <AgentHeader me={me.data} onChange={bump} />, [me.data, bump]);
  return (
    <>
      <style>{CSS}</style>
      {header}
      {me.error && <div style={{ marginBottom: 14 }}><Alert tone="red" icon={AlertTriangle}>{me.error.message}</Alert></div>}
      {offline && <div style={{ marginBottom: 14 }}><Alert tone="blue">You're offline, so new escalations won't be assigned to you. Set yourself Online to receive queued tickets automatically.</Alert></div>}
      <AssignmentAlerts selectedId={selectedId} onOpen={(tid) => navigate(`/agent/tickets/${tid}`)} />
      <div className="ac-split">
        <TicketList selectedId={selectedId} onSelect={(tid) => navigate(`/agent/tickets/${tid}`)} refreshKey={refreshKey} />
        {selectedId ? <Workspace key={selectedId} id={selectedId} onListChange={bump} onGone={onGone} />
          : <Card><EmptyState icon={Headphones} title="Select a ticket">Choose a ticket from your list or claim one from the department queue to see the live conversation, verification evidence and customer context.</EmptyState></Card>}
      </div>
    </>
  );
}
