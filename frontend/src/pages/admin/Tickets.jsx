import { useState } from "react";
import { Search } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { dateTime, relative, rupees, titleCase } from "../../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Modal, PriorityBadge, Select, Skeleton, StatusBadge, useToast } from "../../components/ui";
import { DEPARTMENTS, JsonBlock, PageHead, PRIORITIES, TICKET_STATUSES } from "./common";

function TicketDetail({ id, onClose, onChanged }) {
  const toast = useToast();
  const { data, error, reload } = useResource(`/api/admin/tickets/${id}`);
  const agents = useResource("/api/agent/agents");
  const [agentId, setAgentId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const reassign = async () => {
    setBusy(true);
    try {
      await api(`/api/admin/tickets/${id}/reassign`, { method: "POST", body: { agent_id: Number(agentId), note: note || undefined } });
      toast("Ticket reassigned", "success");
      setAgentId(""); setNote("");
      reload(); onChanged();
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const open = data && !["resolved", "closed"].includes(data.status);
  return (
    <Modal open title={data ? `Complaint ${data.reference}` : "Complaint"} onClose={onClose} wide>
      {error && <ErrorState error={error} onRetry={reload} />}
      {!data && !error && <div className="col"><Skeleton h={24} /><Skeleton h={160} /></div>}
      {data && (
        <div className="col" style={{ gap: 18 }}>
          <div className="row wrap">
            <StatusBadge s={data.status} label={data.status_label} /><PriorityBadge p={data.priority} />
            <Badge>{data.department?.name}</Badge><Badge>{data.category}</Badge>
            {data.handover ? <Badge tone="violet">Live handover</Badge> : null}
          </div>
          <dl className="kv">
            <dt>Customer</dt><dd>{data.customer ? `${data.customer.full_name} · ${data.customer.masked_phone} · ${data.customer.city} · ${rupees(data.customer.balance_paisa)}` : "–"}</dd>
            <dt>Reason</dt><dd>{data.reason}</dd>
            <dt>Assigned agent</dt><dd>{data.agent_name || "Unassigned (queue)"}</dd>
            <dt>Created</dt><dd>{dateTime(data.created_at)}</dd>
            {data.resolution_notes && <><dt>Resolution</dt><dd>{data.resolution_notes}</dd></>}
            {data.feedback && <><dt>Customer rating</dt><dd>{data.feedback.rating} / 5 {data.feedback.comment && `– ${data.feedback.comment}`}</dd></>}
          </dl>
          {data.summary && <div><div className="section-title" style={{ marginBottom: 6 }}>AI conversation summary</div><p className="small" style={{ whiteSpace: "pre-wrap" }} dir="auto">{data.summary}</p></div>}
          {data.verification && <div><div className="section-title" style={{ marginBottom: 6 }}>Verification evidence</div><JsonBlock value={data.verification} /></div>}
          <div>
            <div className="section-title" style={{ marginBottom: 8 }}>Status timeline</div>
            <div className="timeline">
              {data.history.map((h, i) => (
                <div key={i} className={`tl-item ${i === data.history.length - 1 ? "current" : "done"}`}>
                  <div className="small bold">{titleCase(h.to_status)}</div>
                  <div className="tiny muted">{dateTime(h.created_at)}{h.note ? ` · ${h.note}` : ""}</div>
                </div>
              ))}
            </div>
          </div>
          {data.notes?.length > 0 && (
            <div>
              <div className="section-title" style={{ marginBottom: 6 }}>Internal notes (staff only)</div>
              {data.notes.map((n) => <div key={n.id} className="small" style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}><b>{n.author}</b> · <span className="muted">{relative(n.created_at)}</span><br />{n.body}</div>)}
            </div>
          )}
          <div>
            <div className="section-title" style={{ marginBottom: 6 }}>Conversation</div>
            <div className="transcript" style={{ maxHeight: 280, border: "1px solid var(--line)", borderRadius: 12 }}>
              {data.messages.length === 0 && <p className="small muted">No messages.</p>}
              {data.messages.map((m) => (
                <div key={m.id} className={`bubble ${m.sender}`} dir="auto">
                  {m.sender !== "system" && <div className="bubble-meta">{m.sender === "ai" ? "AI assistant" : m.sender === "agent" ? `Agent ${m.sender_name || ""}` : "Customer"} · {dateTime(m.created_at)}</div>}
                  {m.text}
                </div>
              ))}
            </div>
          </div>
          {open && (
            <div className="card pad col" style={{ background: "var(--surface-2)" }}>
              <strong>Reassign</strong>
              <div className="row wrap" style={{ alignItems: "flex-end" }}>
                <Field label="Agent" id="ra-agent">
                  <Select id="ra-agent" value={agentId} onChange={setAgentId}
                    options={[{ value: "", label: agents.data ? "Choose an agent" : "Loading…" },
                      ...(agents.data?.items || []).filter((a) => a.id !== data.assigned_agent_id).map((a) => ({ value: String(a.id), label: `${a.full_name} · ${titleCase(a.department)} · ${a.availability} · ${a.active_tickets} active` }))]} />
                </Field>
                <Field label="Note (optional)" id="ra-note"><input id="ra-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} /></Field>
                <Button variant="primary" disabled={!agentId} loading={busy} onClick={reassign}>Reassign</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

export default function Tickets() {
  const [f, setF] = useState({ status: "", priority: "", department: "", q: "" });
  const [search, setSearch] = useState("");
  const [sel, setSel] = useState(null);
  const { data, error, loading, reload } = useResource(`/api/admin/tickets${qs(f)}`);
  return (
    <div>
      <PageHead title="Complaints" desc="All tickets across departments, prioritised by urgency." />
      <div className="row wrap" style={{ marginBottom: 14 }}>
        <form className="input-group" style={{ width: 280 }} onSubmit={(e) => { e.preventDefault(); setF({ ...f, q: search }); }}>
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Reference, reason or customer" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search tickets" />
        </form>
        <Select label="Status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 190 }} options={[{ value: "", label: "All statuses" }, ...TICKET_STATUSES.map((s) => ({ value: s, label: titleCase(s) }))]} />
        <Select label="Priority" value={f.priority} onChange={(v) => setF({ ...f, priority: v })} style={{ width: 160 }} options={[{ value: "", label: "All priorities" }, ...PRIORITIES.map((p) => ({ value: p, label: titleCase(p) }))]} />
        <Select label="Department" value={f.department} onChange={(v) => setF({ ...f, department: v })} style={{ width: 200 }} options={DEPARTMENTS} />
      </div>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3, 4].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState title="No complaints match these filters" />}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Reference</th><th>Customer</th><th>Category</th><th>Department</th><th>Priority</th><th>Status</th><th>Agent</th><th>Updated</th></tr></thead>
              <tbody>{data.items.map((t) => (
                <tr key={t.id} className="clickable" tabIndex={0} onClick={() => setSel(t.id)} onKeyDown={(e) => e.key === "Enter" && setSel(t.id)}>
                  <td className="bold small">{t.reference}{t.handover ? <Badge tone="violet" style={{ marginLeft: 6 }}>Live</Badge> : null}</td>
                  <td className="small">{t.customer_name}</td><td className="small">{t.category}</td><td className="small">{t.department_name}</td>
                  <td><PriorityBadge p={t.priority} /></td><td><StatusBadge s={t.status} label={t.status_label} /></td>
                  <td className="small">{t.agent_name || <span className="muted">Queue</span>}</td><td className="small muted">{relative(t.updated_at)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {sel && <TicketDetail id={sel} onClose={() => setSel(null)} onChanged={() => reload(true)} />}
    </div>
  );
}
