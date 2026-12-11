import { useState } from "react";
import { Search, ShieldAlert, Wallet } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { date, rupees } from "../../lib/format";
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, Input, Modal, Skeleton, useToast } from "../../components/ui";
import { fieldErr, PageHead } from "./common";

function TopupModal({ customer, onClose, onDone }) {
  const toast = useToast();
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const rs = Number(amount);
  const valid = rs > 0 && rs <= 5000 && note.trim().length >= 5;
  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api(`/api/admin/accounts/${customer.account_id}/topup`, { method: "POST", body: { amount_paisa: Math.round(rs * 100), note: note.trim() } });
      toast(`Sandbox top-up recorded (${r.reference}). New balance ${rupees(r.balance_paisa)}`, "success");
      onDone(); onClose();
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Modal open title={`Sandbox top-up · ${customer.full_name}`} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!valid} loading={busy} onClick={submit}>Add sandbox balance</Button></>}>
      <div className="col">
        <Alert tone="amber" icon={ShieldAlert}>Sandbox only: no real payment is made. Each top-up is limited to Rs 5,000, recorded as a transaction and written to the audit history with your name and reason.</Alert>
        <p className="small">Current balance: <b>{rupees(customer.balance_paisa)}</b></p>
        <Field label="Amount (Rs)" id="tu-amt" error={fieldErr(err, "amount_paisa")} hint="1 – 5,000">
          <Input id="tu-amt" type="number" min="1" max="5000" step="1" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Field label="Reason" id="tu-note" error={fieldErr(err, "note")} hint="Required for the audit trail">
          <Input id="tu-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="e.g. Demo preparation for low-balance scenario" />
        </Field>
        {err && !err.fields?.amount_paisa && !err.fields?.note && <Alert tone="red">{err.message}</Alert>}
      </div>
    </Modal>
  );
}

function CityModal({ customer, onClose, onDone }) {
  const toast = useToast();
  const [city, setCity] = useState(customer.city || "");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setErr(null);
    try { await api(`/api/admin/users/${customer.id}`, { method: "PATCH", body: { city: city.trim() } }); toast("City updated", "success"); onDone(); onClose(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Modal open title={`Service area · ${customer.full_name}`} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={city.trim().length < 2} onClick={save}>Save</Button></>}>
      <Field label="City" id="city" error={fieldErr(err, "city") || err?.message} hint="Used for regional package eligibility and simulated service notices">
        <Input id="city" value={city} onChange={(e) => setCity(e.target.value)} maxLength={40} />
      </Field>
    </Modal>
  );
}

export default function Customers() {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const { data, error, loading, reload } = useResource(`/api/admin/customers${qs({ q: search })}`);
  const [topup, setTopup] = useState(null);
  const [city, setCity] = useState(null);
  const [toggle, setToggle] = useState(null);
  const [busy, setBusy] = useState(false);
  const doToggle = async () => {
    setBusy(true);
    try {
      await api(`/api/admin/users/${toggle.id}`, { method: "PATCH", body: { status: toggle.status === "active" ? "disabled" : "active" } });
      toast(toggle.status === "active" ? "Account disabled and signed out" : "Account re-enabled", "success");
      setToggle(null); reload(true);
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <div>
      <PageHead title="Customers" desc="Synthetic sandbox accounts. Phone numbers are masked." />
      <form className="row wrap" style={{ marginBottom: 14 }} onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()); }}>
        <div className="input-group" style={{ width: 320 }}>
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Search name or number" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search customers" />
        </div>
        <Button type="submit">Search</Button>
      </form>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState title="No customers found" />}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Customer</th><th>Number</th><th>Balance</th><th>City</th><th>Active packages</th><th>Open complaints</th><th>Status</th><th>Joined</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{data.items.map((c) => (
                <tr key={c.id}>
                  <td className="bold small">{c.full_name}</td><td className="small num">{c.masked_phone}</td>
                  <td className="num">{rupees(c.balance_paisa)}</td><td className="small">{c.city || "–"}</td>
                  <td className="num">{c.active_packages ?? 0}</td><td>{c.open_tickets ? <Badge tone="amber">{c.open_tickets}</Badge> : 0}</td>
                  <td><Badge tone={c.status === "active" ? "green" : "red"}>{c.status}</Badge></td>
                  <td className="small muted">{date(c.created_at)}</td>
                  <td>
                    <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
                      <Button size="sm" icon={Wallet} disabled={!c.account_id} onClick={() => setTopup(c)}>Top-up</Button>
                      <Button size="sm" variant="ghost" onClick={() => setCity(c)}>City</Button>
                      <Button size="sm" variant="ghost" onClick={() => setToggle(c)}>{c.status === "active" ? "Disable" : "Enable"}</Button>
                    </div>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {topup && <TopupModal customer={topup} onClose={() => setTopup(null)} onDone={() => reload(true)} />}
      {city && <CityModal customer={city} onClose={() => setCity(null)} onDone={() => reload(true)} />}
      <ConfirmDialog open={!!toggle} title={toggle?.status === "active" ? "Disable this account?" : "Re-enable this account?"} danger={toggle?.status === "active"}
        confirmLabel={toggle?.status === "active" ? "Disable account" : "Enable account"} loading={busy} onConfirm={doToggle} onCancel={() => setToggle(null)}>
        <p>{toggle?.status === "active" ? `${toggle?.full_name} will be signed out everywhere and cannot sign in until re-enabled.` : `${toggle?.full_name} will be able to sign in again.`} This action is audited.</p>
      </ConfirmDialog>
    </div>
  );
}
