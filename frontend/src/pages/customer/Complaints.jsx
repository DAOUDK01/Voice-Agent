import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { LifeBuoy, Plus } from "lucide-react";
import { api } from "../../lib/api";
import { useInterval, useResource } from "../../lib/hooks";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Modal, PriorityBadge, Select, Skeleton, StatusBadge, useToast } from "../../components/ui";
import { dateTime, relative } from "../../lib/format";

const CATS = [{ value: "billing", label: "Billing or wrong deduction" }, { value: "technical", label: "Network or internet problem" }, { value: "sim_security", label: "SIM, fraud or security" }, { value: "general", label: "Something else" }];

function NewComplaint({ onClose }) {
  const [category, setCategory] = useState("technical");
  const [description, setDescription] = useState("");
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const toast = useToast();
  const submit = async () => {
    setBusy(true); setErrors({});
    try {
      const r = await api("/api/customer/tickets", { method: "POST", body: { category, description } });
      toast(r.reused ? `Added to your open complaint ${r.ticket.reference}` : `Complaint ${r.ticket.reference} created`, "success");
      nav(`/app/complaints/${r.ticket.id}`);
    } catch (e) { setErrors(e.fields || { description: e.message }); } finally { setBusy(false); }
  };
  return (
    <Modal open title="New complaint" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={submit}>Submit</Button></>}>
      <div className="col">
        <Field label="What is it about?" id="cat"><Select id="cat" value={category} onChange={setCategory} options={CATS} /></Field>
        <Field label="Describe the problem" id="desc" error={errors.description} hint="Include dates and amounts if it's about a deduction. Never share your PIN or password.">
          <textarea id="desc" className="textarea" dir="auto" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1500} />
        </Field>
      </div>
    </Modal>
  );
}

export default function Complaints() {
  const { data, error, loading, reload } = useResource("/api/customer/tickets");
  useInterval(() => reload(true), 5000); // agent replies and status changes appear without a refresh
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  return (
    <div>
      <div className="page-head">
        <div><h2>Complaints</h2><p>Track your tickets, see each status change and chat with support agents.</p></div>
        <Button variant="primary" icon={Plus} onClick={() => setOpen(true)}>New complaint</Button>
      </div>
      <Card>
        {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <div className="card-body"><Skeleton h={200} /></div> :
          data.items.length === 0 ? <EmptyState icon={LifeBuoy} title="No complaints">If something isn't working, tell the voice assistant or create a complaint.</EmptyState> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Tracking ID</th><th>Category</th><th>Priority</th><th>Status</th><th>Agent</th><th>Updated</th></tr></thead>
                <tbody>
                  {data.items.map((t) => (
                    <tr key={t.id} className="clickable" tabIndex={0} onClick={() => nav(`/app/complaints/${t.id}`)} onKeyDown={(e) => e.key === "Enter" && nav(`/app/complaints/${t.id}`)}>
                      <td className="bold num">{t.reference}{t.unread > 0 && <> <Badge tone="red">{t.unread} new {t.unread === 1 ? "reply" : "replies"}</Badge></>}</td>
                      <td>{t.category}<div className="tiny muted ellipsis" style={{ maxWidth: 280 }}>{t.reason}</div></td>
                      <td><PriorityBadge p={t.priority} /></td>
                      <td><StatusBadge s={t.status} label={t.status_label} /></td>
                      <td className="small">{t.agent_name || <span className="muted">Not assigned</span>}</td>
                      <td className="small" title={dateTime(t.updated_at)}>{relative(t.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
      {open && <NewComplaint onClose={() => setOpen(false)} />}
    </div>
  );
}
