import { useEffect, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { Search, Ticket } from "lucide-react";
import { api, qs } from "../../api";
import { Badge, Drawer, Empty, ErrorState, Loading, useAsync, useToast } from "../../components/ui";
import { fmtDateTime, humanize, relTime } from "../../format";

const STATUSES = ["open", "pending", "assigned", "in_review", "resolved"];
const PRIORITIES = ["urgent", "high", "medium", "low"];
const AGENTS = ["Sara Khan", "Ali Raza", "Hina Malik", "Usman Tariq"];

function TicketDetail({ id, onClose, onChanged }) {
  const toast = useToast();
  const [ticket, setTicket] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  useEffect(() => {
    api(`/api/admin/tickets/${id}`)
      .then((t) => { setTicket(t); setForm({ status: t.status, priority: t.priority, assigned_to: t.assigned_to || "", notes: t.notes || "" }); })
      .catch((e) => setErr(e.message));
  }, [id]);

  const dirty = ticket && form && (form.status !== ticket.status || form.priority !== ticket.priority || (form.assigned_to || "") !== (ticket.assigned_to || "") || form.notes !== (ticket.notes || ""));

  const save = async (override) => {
    setBusy(true);
    try {
      const t = await api(`/api/admin/tickets/${id}`, { method: "PATCH", body: { ...form, ...override } });
      setTicket(t);
      setForm({ status: t.status, priority: t.priority, assigned_to: t.assigned_to || "", notes: t.notes || "" });
      toast(override?.status === "resolved" ? `${t.reference} marked as resolved` : "Ticket updated");
      onChanged();
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  return (
    <Drawer
      title={ticket ? ticket.subject : "Ticket"}
      subtitle={ticket && <>{ticket.reference} · opened {fmtDateTime(ticket.created_at)}</>}
      onClose={onClose}
      actions={ticket && ticket.status !== "resolved" && <button className="btn sm primary" onClick={() => save({ status: "resolved" })} disabled={busy}>Resolve</button>}
    >
      {err ? <ErrorState error={err} /> : !ticket ? <Loading /> : (
        <>
          <dl className="kv">
            <dt>Escalation reason</dt><dd>{ticket.reason}</dd>
            <dt>Detected intent</dt><dd>{humanize(ticket.intent)}</dd>
            <dt>Category</dt><dd>{ticket.category || "—"}</dd>
            <dt>Last updated</dt><dd>{relTime(ticket.updated_at)}</dd>
            {ticket.resolved_at && (<><dt>Resolved</dt><dd>{fmtDateTime(ticket.resolved_at)}</dd></>)}
          </dl>

          <div className="section-title">Manage</div>
          <div className="stack">
            <div className="g-1-1">
              <div className="field">
                <label htmlFor="t-status">Status</label>
                <select id="t-status" className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  {STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="t-priority">Priority</label>
                <select id="t-priority" className="select" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                  {PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="t-agent">Assigned agent</label>
              <input id="t-agent" className="input" list="agents" placeholder="Unassigned" value={form.assigned_to} onChange={(e) => setForm({ ...form, assigned_to: e.target.value })} />
              <datalist id="agents">{AGENTS.map((a) => <option key={a} value={a} />)}</datalist>
              <span className="hint">Assigning an agent to an open ticket moves it to “Assigned”.</span>
            </div>
            <div className="field">
              <label htmlFor="t-notes">Internal notes</label>
              <textarea id="t-notes" className="textarea" rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Called the customer back, issued refund…" />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn primary" onClick={() => save()} disabled={!dirty || busy}>{busy ? "Saving…" : "Save changes"}</button>
            </div>
          </div>

          <div className="section-title">Conversation transcript</div>
          <div className="pre">{ticket.transcript || "No transcript"}</div>
        </>
      )}
    </Drawer>
  );
}

export default function Tickets() {
  const { refreshTicketCount } = useOutletContext() || {};
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(search), 250); return () => clearTimeout(t); }, [search]);
  const { data, loading, error, reload } = useAsync(() => api(`/api/admin/tickets${qs({ status, priority, search: q })}`), [status, priority, q]);
  const openId = params.get("open");
  const counts = data?.counts || {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <div className="page">
      <div className="page-h">
        <div><h1>Escalation Tickets</h1><p>Issues the AI handed over to human agents, with full context.</p></div>
      </div>

      <div className="row wrap" style={{ marginBottom: 14 }}>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={!status} className={!status ? "active" : ""} onClick={() => setStatus("")}>All {total ? `(${total})` : ""}</button>
          {STATUSES.map((s) => (
            <button key={s} role="tab" aria-selected={status === s} className={status === s ? "active" : ""} onClick={() => setStatus(s)}>
              {humanize(s)} {counts[s] ? `(${counts[s]})` : ""}
            </button>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="toolbar">
          <div className="input-icon"><Search size={16} /><input className="input" placeholder="Search by reference, subject, agent…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search tickets" /></div>
          <select className="select" value={priority} onChange={(e) => setPriority(e.target.value)} aria-label="Priority">
            <option value="">All priorities</option>
            {PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
          </select>
        </div>
        {error ? <div style={{ padding: 16 }}><ErrorState error={error} onRetry={reload} /></div> : loading && !data ? <Loading /> : data.tickets.length === 0 ? (
          <Empty icon={Ticket} title={status || priority || q ? "No tickets match" : "No escalations yet"}>
            {status || priority || q ? "Try a different filter." : "When the assistant escalates a call, the ticket appears here."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Ticket</th><th>Subject</th><th>Reason</th><th>Priority</th><th>Status</th><th>Agent</th><th>Created</th></tr></thead>
              <tbody>
                {data.tickets.map((t) => (
                  <tr key={t.id} className={`clickable ${String(t.id) === openId ? "selected" : ""}`} onClick={() => setParams({ open: t.id })} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setParams({ open: t.id })}>
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>{t.reference}</td>
                    <td style={{ maxWidth: 280 }}><div className="truncate" style={{ fontWeight: 500 }}>{t.subject}</div><div className="small muted">{t.category}</div></td>
                    <td style={{ maxWidth: 220 }} className="truncate small">{t.reason}</td>
                    <td><Badge value={t.priority} /></td>
                    <td><Badge value={t.status} /></td>
                    <td>{t.assigned_to || <span className="muted">Unassigned</span>}</td>
                    <td className="muted" style={{ whiteSpace: "nowrap" }}>{relTime(t.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {openId && <TicketDetail key={openId} id={openId} onClose={() => setParams({})} onChanged={() => { reload(); refreshTicketCount?.(); }} />}
    </div>
  );
}
