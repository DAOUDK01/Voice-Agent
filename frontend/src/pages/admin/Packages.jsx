import { useState } from "react";
import { ExternalLink, Plus, Search } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { date, mb, num, titleCase } from "../../lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorState, Field, Input, Modal, Select, Skeleton, useToast } from "../../components/ui";
import { fieldErr, PageHead } from "./common";

const PERIODS = ["daily", "weekly", "monthly", "other"];
const TYPES = ["internet", "calls", "sms", "hybrid"];
const EMPTY = { code: "", name: "", period: "weekly", type: "hybrid", price_rs: "", data_mb: 0, onnet_minutes: 0, offnet_minutes: 0, sms: 0, validity_days: 7,
  eligibility: "prepaid", compatibility_group: "", description: "", ussd_code: "", is_available: true, is_sandbox: true, source_url: "", effective_date: "" };

function PackageForm({ pkg, onClose, onDone }) {
  const toast = useToast();
  const editing = !!pkg;
  const [f, setF] = useState(editing ? { ...EMPTY, ...pkg, price_rs: pkg.price_paisa / 100, compatibility_group: pkg.compatibility_group || "", source_url: pkg.source_url || "",
    effective_date: pkg.effective_date || "", ussd_code: pkg.ussd_code || "", is_available: !!pkg.is_available } : EMPTY);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const ints = ["data_mb", "onnet_minutes", "offnet_minutes", "sms", "validity_days"];
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    const base = { name: f.name.trim(), price_paisa: Math.round(Number(f.price_rs) * 100), eligibility: f.eligibility.trim() || "prepaid",
      compatibility_group: f.compatibility_group.trim() || null, description: f.description, is_available: !!f.is_available,
      source_url: f.source_url.trim() || null, effective_date: f.effective_date || null };
    ints.forEach((k) => { base[k] = Number(f[k]) || 0; });
    try {
      if (editing) {
        await api(`/api/admin/packages/${pkg.id}`, { method: "PATCH", body: base });
        toast("Package updated", "success");
      } else {
        await api("/api/admin/packages", { method: "POST", body: { ...base, code: f.code.trim().toUpperCase(), period: f.period, type: f.type, is_sandbox: !!f.is_sandbox, ussd_code: f.ussd_code.trim() || null } });
        toast("Package created", "success");
      }
      onDone(); onClose();
    } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  const fe = (n) => fieldErr(err, n);
  return (
    <Modal open wide title={editing ? `Edit ${pkg.name}` : "New package"} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="pkg-form" loading={busy}>{editing ? "Save changes" : "Create package"}</Button></>}>
      <form id="pkg-form" className="col" onSubmit={submit}>
        {editing && <Alert tone="amber">Changing price, allowances, validity, eligibility or compatibility creates a new version and cancels any pending customer confirmations at the old terms. Historical transactions and active subscriptions keep the price and benefits recorded at purchase.</Alert>}
        <div className="grid cols-2">
          {!editing && <Field label="Code" id="p-code" error={fe("code")} hint="Uppercase letters, digits and dashes"><Input id="p-code" value={f.code} onChange={set("code")} required /></Field>}
          <Field label="Name" id="p-name" error={fe("name")}><Input id="p-name" value={f.name} onChange={set("name")} required /></Field>
          {!editing && <Field label="Period" id="p-per"><Select id="p-per" value={f.period} onChange={(v) => setF({ ...f, period: v })} options={PERIODS.map((p) => ({ value: p, label: titleCase(p) }))} /></Field>}
          {!editing && <Field label="Type" id="p-type"><Select id="p-type" value={f.type} onChange={(v) => setF({ ...f, type: v })} options={TYPES.map((p) => ({ value: p, label: titleCase(p) }))} /></Field>}
          <Field label="Total price (Rs, incl. tax)" id="p-price" error={fe("price_paisa")}><Input id="p-price" type="number" min="0.01" step="0.01" value={f.price_rs} onChange={set("price_rs")} required /></Field>
          <Field label="Validity (days)" id="p-val" error={fe("validity_days")}><Input id="p-val" type="number" min="1" max="365" value={f.validity_days} onChange={set("validity_days")} required /></Field>
          <Field label="Data (MB)" id="p-data" error={fe("data_mb")} hint="1 GB = 1024 MB"><Input id="p-data" type="number" min="0" value={f.data_mb} onChange={set("data_mb")} /></Field>
          <Field label="Jazz minutes" id="p-on" error={fe("onnet_minutes")}><Input id="p-on" type="number" min="0" value={f.onnet_minutes} onChange={set("onnet_minutes")} /></Field>
          <Field label="Other-network minutes" id="p-off" error={fe("offnet_minutes")}><Input id="p-off" type="number" min="0" value={f.offnet_minutes} onChange={set("offnet_minutes")} /></Field>
          <Field label="SMS" id="p-sms" error={fe("sms")}><Input id="p-sms" type="number" min="0" value={f.sms} onChange={set("sms")} /></Field>
          <Field label="Eligibility" id="p-elig" error={fe("eligibility")} hint="'prepaid' for everyone, or a city name for regional offers"><Input id="p-elig" value={f.eligibility} onChange={set("eligibility")} /></Field>
          <Field label="Compatibility group (optional)" id="p-comp" error={fe("compatibility_group")} hint="Only one active package per group"><Input id="p-comp" value={f.compatibility_group} onChange={set("compatibility_group")} /></Field>
          <Field label="Source URL" id="p-src" error={fe("source_url")}><Input id="p-src" type="url" value={f.source_url} onChange={set("source_url")} placeholder="https://" /></Field>
          <Field label="Effective date" id="p-eff" error={fe("effective_date")}><Input id="p-eff" type="date" value={f.effective_date} onChange={set("effective_date")} /></Field>
          {!editing && <Field label="Verified USSD code (optional)" id="p-ussd" error={fe("ussd_code")} hint="Only if confirmed from an official source"><Input id="p-ussd" value={f.ussd_code} onChange={set("ussd_code")} /></Field>}
        </div>
        <Field label="Description" id="p-desc" error={fe("description")}><textarea id="p-desc" className="textarea" value={f.description} onChange={set("description")} maxLength={500} /></Field>
        <div className="row wrap">
          <label className="row small"><input type="checkbox" checked={!!f.is_available} onChange={set("is_available")} /> Available for activation</label>
          {!editing && <label className="row small"><input type="checkbox" checked={!!f.is_sandbox} onChange={set("is_sandbox")} /> Fictional sandbox values</label>}
        </div>
        {err && !Object.keys(err.fields || {}).length && <Alert tone="red">{err.message}</Alert>}
      </form>
    </Modal>
  );
}

export default function Packages() {
  const toast = useToast();
  const [f, setF] = useState({ q: "", period: "", type: "" });
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useResource(`/api/admin/packages${qs(f)}`);
  const [edit, setEdit] = useState(null);
  const [creating, setCreating] = useState(false);
  const toggle = async (p) => {
    try {
      await api(`/api/admin/packages/${p.id}`, { method: "PATCH", body: { is_available: !p.is_available } });
      toast(p.is_available ? `${p.name} hidden from customers` : `${p.name} available again`, "success");
      reload(true);
    } catch (e) { toast(e.message, "error"); }
  };
  return (
    <div>
      <PageHead title="Package catalog" desc="Prices and allowances used by the portal and the assistant. Public values are marked unverified until re-checked.">
        <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>New package</Button>
      </PageHead>
      <div className="row wrap" style={{ marginBottom: 14 }}>
        <form className="input-group" style={{ width: 280 }} onSubmit={(e) => { e.preventDefault(); setF({ ...f, q }); }}>
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Search name or code" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search packages" />
        </form>
        <Select label="Period" value={f.period} onChange={(v) => setF({ ...f, period: v })} style={{ width: 160 }} options={[{ value: "", label: "All periods" }, ...PERIODS.map((p) => ({ value: p, label: titleCase(p) }))]} />
        <Select label="Type" value={f.type} onChange={(v) => setF({ ...f, type: v })} style={{ width: 160 }} options={[{ value: "", label: "All types" }, ...TYPES.map((p) => ({ value: p, label: titleCase(p) }))]} />
      </div>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3, 4].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState title="No packages match" />}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Package</th><th>Price</th><th>Allowances</th><th>Validity</th><th>Eligibility</th><th>Source</th><th>Version</th><th>Active subs</th><th>Status</th><th /></tr></thead>
              <tbody>{data.items.map((p) => (
                <tr key={p.id}>
                  <td><div className="bold small">{p.name}</div><div className="tiny muted">{p.code} · {titleCase(p.period)} · {titleCase(p.type)}</div></td>
                  <td className="num bold">{p.price_display}</td>
                  <td className="small">{[p.data_mb ? mb(p.data_mb) : null, p.onnet_minutes ? `${num(p.onnet_minutes)} on-net` : null, p.offnet_minutes ? `${num(p.offnet_minutes)} off-net` : null, p.sms ? `${num(p.sms)} SMS` : null].filter(Boolean).join(" · ") || "–"}</td>
                  <td className="small">{p.validity_display}</td>
                  <td className="small">{p.regional ? <Badge tone="blue">{p.eligibility}</Badge> : "All prepaid"}</td>
                  <td className="small">
                    {p.is_sandbox ? <Badge tone="violet">Sandbox values</Badge> : <Badge tone={p.last_verified ? "green" : "amber"}>{p.last_verified ? "Verified" : "Public · unverified"}</Badge>}
                    {p.source_url && <> <a href={p.source_url} target="_blank" rel="noreferrer noopener" aria-label={`Source for ${p.name}`}><ExternalLink size={12} /></a></>}
                    {p.effective_date && <div className="tiny muted">Effective {date(p.effective_date)}</div>}
                  </td>
                  <td className="num">v{p.version}</td>
                  <td className="num">{p.active_subscriptions}</td>
                  <td><Badge tone={p.is_available ? "green" : ""}>{p.is_available ? "Available" : "Hidden"}</Badge></td>
                  <td>
                    <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
                      <Button size="sm" onClick={() => setEdit(p)}>Edit</Button>
                      <Button size="sm" variant="ghost" onClick={() => toggle(p)}>{p.is_available ? "Hide" : "Make available"}</Button>
                    </div>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="tiny muted" style={{ marginTop: 10 }}>Hiding a package stops new activations only; customers' existing subscriptions continue until natural expiry.</p>
      {(creating || edit) && <PackageForm pkg={edit} onClose={() => { setEdit(null); setCreating(false); }} onDone={() => reload(true)} />}
    </div>
  );
}
