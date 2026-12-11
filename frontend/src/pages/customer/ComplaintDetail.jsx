import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Send, Star } from "lucide-react";
import { api, uid } from "../../lib/api";
import { useInterval } from "../../lib/hooks";
import { Alert, Button, Card, ErrorState, Field, Modal, PageLoader, PriorityBadge, StatusBadge, useToast } from "../../components/ui";
import { dateTime, hasUrdu, time } from "../../lib/format";

export default function ComplaintDetail() {
  const { id } = useParams();
  const [t, setT] = useState(null);
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [reopen, setReopen] = useState(false);
  const [reason, setReason] = useState("");
  const [rating, setRating] = useState(0);
  const last = useRef(0);
  const box = useRef(null);
  const toast = useToast();

  const merge = (list) => {
    if (!list?.length) return;
    setMessages((prev) => {
      const map = new Map(prev.map((m) => [m.id, m]));
      list.forEach((m) => map.set(m.id, m));
      const out = [...map.values()].sort((a, b) => a.id - b.id);
      last.current = out[out.length - 1].id;
      return out;
    });
  };
  const load = async () => {
    try {
      const d = await api(`/api/customer/tickets/${id}?after=${last.current}`);
      setT(d);
      merge(d.messages);
    } catch (e) { setError(e); }
  };
  useEffect(() => { last.current = 0; setMessages([]); load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(load, 3000, !!t && t.status !== "closed");
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [messages.length]);

  if (error) return <ErrorState error={error} onRetry={() => { setError(null); load(); }} />;
  if (!t) return <PageLoader />;

  const send = async (e) => {
    e.preventDefault();
    if (!draft.trim() || sending) return;
    setSending(true);
    try {
      const r = await api(`/api/customer/tickets/${id}/messages`, { method: "POST", body: { text: draft.trim(), client_msg_id: uid() } });
      merge([r.message]);
      setDraft("");
    } catch (e2) { toast(e2.message, "error"); } finally { setSending(false); }
  };
  const doReopen = async () => {
    try { setT({ ...t, ...(await api(`/api/customer/tickets/${id}/reopen`, { method: "POST", body: { reason } })) }); setReopen(false); toast("Complaint reopened", "success"); }
    catch (e) { toast(e.message, "error"); }
  };
  const close = async () => {
    try { setT({ ...t, ...(await api(`/api/customer/tickets/${id}/close`, { method: "POST" })) }); } catch (e) { toast(e.message, "error"); }
  };
  const rate = async (n) => {
    setRating(n);
    try { await api("/api/customer/feedback", { method: "POST", body: { ticket_id: t.id, rating: n } }); toast("Thanks for your feedback", "success"); load(); }
    catch (e) { toast(e.message, "error"); }
  };
  const done = ["resolved", "closed"].includes(t.status);

  return (
    <div className="col" style={{ gap: 18 }}>
      <Link to="/app/complaints" className="small bold row" style={{ gap: 6 }}><ArrowLeft size={14} /> All complaints</Link>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>Complaint {t.reference}</h2>
          <p>{t.category} · {t.department?.name} · opened {dateTime(t.created_at)}</p>
        </div>
        <div className="row"><PriorityBadge p={t.priority} /><StatusBadge s={t.status} label={t.status_label} /></div>
      </div>
      <div className="split">
        <div className="col">
          <Card title="Status timeline">
            <div className="card-body">
              <div className="timeline">
                {t.history.map((h, i) => (
                  <div key={i} className={`tl-item ${i === t.history.length - 1 ? "current" : "done"}`}>
                    <div className="bold small" style={{ textTransform: "capitalize" }}>{h.to_status.replace(/_/g, " ")}</div>
                    {h.note && <div className="small muted">{h.note}</div>}
                    <div className="tiny muted">{dateTime(h.created_at)}</div>
                  </div>
                ))}
              </div>
            </div>
          </Card>
          <Card title="Details">
            <div className="card-body col">
              <dl className="kv"><dt>Reason</dt><dd>{t.reason}</dd><dt>Agent</dt><dd>{t.agent_name || "Not assigned yet"}</dd>
                {t.resolution_notes && <><dt>Resolution</dt><dd>{t.resolution_notes}</dd></>}</dl>
              {done && (
                <div className="row wrap">
                  {t.status === "resolved" && <Button size="sm" onClick={close}>Confirm & close</Button>}
                  <Button size="sm" variant="danger" onClick={() => setReopen(true)}>Reopen</Button>
                </div>
              )}
              {done && (t.feedback ? <Alert tone="green">You rated this {t.feedback.rating}/5.</Alert> : (
                <div className="row" role="radiogroup" aria-label="Rate how this complaint was handled">
                  <span className="small bold">Rate support:</span>
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button key={n} className="btn ghost icon sm" role="radio" aria-checked={rating === n} aria-label={`${n} stars`} onClick={() => rate(n)}>
                      <Star size={18} color="var(--amber)" fill={n <= rating ? "var(--amber)" : "none"} />
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </Card>
        </div>
        <Card title="Messages with support" style={{ display: "flex", flexDirection: "column" }}>
          <div className="small muted" style={{ padding: "8px 16px 0" }}>
            {t.agent_name ? `${t.agent_name.split(" ")[0]} from customer support is handling this complaint. Replies appear here automatically.`
              : "Waiting for a support agent. You can add details now; the agent will see them."}
          </div>
          <div className="transcript" ref={box} aria-live="polite">
            {messages.length === 0 && <p className="muted small">No messages yet.</p>}
            {messages.map((m) => (
              <div key={m.id} className={`bubble ${m.sender} ${hasUrdu(m.text) ? "urdu-text" : ""}`} dir="auto">
                {m.sender !== "system" && <div className="bubble-meta">{m.sender === "customer" ? "You" : m.sender === "ai" ? "AI assistant" : `${m.sender_name || "Agent"} · Support agent`} · {time(m.created_at)}</div>}
                {m.text}
              </div>
            ))}
          </div>
          {t.status !== "closed" && (
            <form className="composer" onSubmit={send}>
              <label htmlFor="tmsg" className="sr-only">Message</label>
              <input id="tmsg" className="input" dir="auto" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Write to the support team…" maxLength={2000} />
              <Button variant="primary" type="submit" icon={Send} loading={sending} aria-label="Send" />
            </form>
          )}
        </Card>
      </div>
      <Modal open={reopen} title="Reopen complaint" onClose={() => setReopen(false)}
        footer={<><Button onClick={() => setReopen(false)}>Cancel</Button><Button variant="primary" onClick={doReopen} disabled={reason.trim().length < 5}>Reopen</Button></>}>
        <Field label="Why are you reopening it?" id="rr"><textarea id="rr" className="textarea" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </Modal>
    </div>
  );
}
