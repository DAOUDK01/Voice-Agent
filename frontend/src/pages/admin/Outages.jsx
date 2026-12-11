import { useState } from "react";
import { Plus, RadioTower } from "lucide-react";
import { api } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { dateTime, titleCase } from "../../lib/format";
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, Input, Modal, Select, Skeleton, useToast } from "../../components/ui";
import { fieldErr, PageHead } from "./common";

function CreateOutage({ onClose, onDone }) {
  const toast = useToast();
  const [f, setF] = useState({ city: "", service: "data", severity: "minor", description: "" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { await api("/api/admin/outages", { method: "POST", body: f }); toast("Simulated notice published; customers in that city were notified", "success"); onDone(); onClose(); }
    catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  return (
    <Modal open title="New simulated service notice" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="outage-form" loading={busy}>Publish notice</Button></>}>
      <form id="outage-form" className="col" onSubmit={submit}>
        <Alert tone="amber" icon={RadioTower}>Sandbox simulation for troubleshooting demonstrations. This is never real Jazz network status.</Alert>
        <Field label="City" id="o-city" error={fieldErr(err, "city")}><Input id="o-city" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} required /></Field>
        <div className="grid cols-2">
          <Field label="Service" id="o-svc"><Select id="o-svc" value={f.service} onChange={(v) => setF({ ...f, service: v })} options={[{ value: "data", label: "Mobile internet" }, { value: "voice", label: "Calls" }, { value: "sms", label: "SMS" }, { value: "all", label: "All services" }]} /></Field>
          <Field label="Severity" id="o-sev"><Select id="o-sev" value={f.severity} onChange={(v) => setF({ ...f, severity: v })} options={[{ value: "minor", label: "Minor" }, { value: "major", label: "Major" }]} /></Field>
        </div>
        <Field label="Customer-facing description" id="o-desc" error={fieldErr(err, "description")}>
          <textarea id="o-desc" className="textarea" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} maxLength={300} required />
        </Field>
        {err && !Object.keys(err.fields || {}).length && <Alert tone="red">{err.message}</Alert>}
      </form>
    </Modal>
  );
}

export default function Outages() {
  const toast = useToast();
  const { data, error, loading, reload } = useResource("/api/admin/outages");
  const [creating, setCreating] = useState(false);
  const [resolve, setResolve] = useState(null);
  const [busy, setBusy] = useState(false);
  const doResolve = async () => {
    setBusy(true);
    try { await api(`/api/admin/outages/${resolve.id}`, { method: "PATCH", body: { status: "resolved" } }); toast("Notice resolved", "success"); setResolve(null); reload(true); }
    catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <div>
      <PageHead title="Service notices" desc="Simulated area outages used by the assistant's network troubleshooting. Sandbox only — never real Jazz status.">
        <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>New notice</Button>
      </PageHead>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState icon={RadioTower} title="No service notices">Create a simulated notice to demonstrate area-aware troubleshooting.</EmptyState>}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>City</th><th>Service</th><th>Severity</th><th>Description</th><th>Status</th><th>Started</th><th>Ended</th><th /></tr></thead>
              <tbody>{data.items.map((o) => (
                <tr key={o.id}>
                  <td className="bold small">{o.city}</td><td className="small">{titleCase(o.service)}</td>
                  <td><Badge tone={o.severity === "major" ? "red" : "amber"}>{o.severity}</Badge></td>
                  <td className="small">{o.description} <Badge>Simulated</Badge></td>
                  <td><Badge tone={o.status === "active" ? "red" : "green"}>{o.status}</Badge></td>
                  <td className="small">{dateTime(o.starts_at)}</td><td className="small">{o.ends_at ? dateTime(o.ends_at) : "–"}</td>
                  <td>{o.status === "active" && <Button size="sm" onClick={() => setResolve(o)}>Mark resolved</Button>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {creating && <CreateOutage onClose={() => setCreating(false)} onDone={() => reload(true)} />}
      <ConfirmDialog open={!!resolve} title="Resolve this notice?" loading={busy} onConfirm={doResolve} onCancel={() => setResolve(null)} confirmLabel="Mark resolved">
        <p>The assistant will stop reporting a {resolve?.service} issue in {resolve?.city}.</p>
      </ConfirmDialog>
    </div>
  );
}
