import { useState } from "react";
import { UserPlus } from "lucide-react";
import { api } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { relative, titleCase } from "../../lib/format";
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, Input, Modal, Select, Skeleton, useToast } from "../../components/ui";
import { fieldErr, PageHead } from "./common";

function CreateStaff({ departments, onClose, onDone }) {
  const toast = useToast();
  const [f, setF] = useState({ full_name: "", phone: "", password: "", role: "agent", department: "general" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      await api("/api/admin/staff", { method: "POST", body: { ...f, department: f.role === "agent" ? f.department : undefined } });
      toast(`${f.role === "agent" ? "Agent" : "Administrator"} account created`, "success");
      onDone(); onClose();
    } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  return (
    <Modal open title="Provision staff account" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} type="submit" form="staff-form">Create account</Button></>}>
      <form id="staff-form" className="col" onSubmit={submit}>
        <Alert>Staff accounts are provisioned here only; customers cannot self-assign roles. Share the initial password through a secure channel.</Alert>
        <Field label="Full name" id="s-name" error={fieldErr(err, "full_name")}><Input id="s-name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required /></Field>
        <Field label="Mobile number (sign-in ID)" id="s-phone" error={fieldErr(err, "phone")}><Input id="s-phone" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} placeholder="03XX XXXXXXX" required /></Field>
        <Field label="Initial password" id="s-pass" error={fieldErr(err, "password")} hint="At least 8 characters with letters and numbers">
          <Input id="s-pass" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required />
        </Field>
        <div className="grid cols-2">
          <Field label="Role" id="s-role"><Select id="s-role" value={f.role} onChange={(v) => setF({ ...f, role: v })} options={[{ value: "agent", label: "Agent" }, { value: "admin", label: "Administrator" }]} /></Field>
          {f.role === "agent" && (
            <Field label="Department" id="s-dept" error={fieldErr(err, "department")}>
              <Select id="s-dept" value={f.department} onChange={(v) => setF({ ...f, department: v })} options={departments.map((d) => ({ value: d.code, label: d.name }))} />
            </Field>
          )}
        </div>
        {err && !Object.keys(err.fields || {}).length && <Alert tone="red">{err.message}</Alert>}
      </form>
    </Modal>
  );
}

export default function Staff() {
  const toast = useToast();
  const { data, error, loading, reload } = useResource("/api/admin/staff");
  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState(null); // {user, body, title, text}
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    setBusy(true);
    try {
      await api(`/api/admin/users/${pending.user.id}`, { method: "PATCH", body: pending.body });
      toast("Account updated", "success");
      setPending(null); reload(true);
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const departments = data?.departments || [];
  return (
    <div>
      <PageHead title="Agents & roles" desc="Departments, availability and role management. Role changes are audited and sign the user out.">
        <Button variant="primary" icon={UserPlus} onClick={() => setCreating(true)} disabled={!data}>Add staff</Button>
      </PageHead>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState title="No staff accounts" />}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Number</th><th>Role</th><th>Department</th><th>Availability</th><th>Status</th><th>Last sign-in</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{data.items.map((u) => (
                <tr key={u.id}>
                  <td className="bold small">{u.full_name}</td><td className="small num">{u.masked_phone}</td>
                  <td><Badge tone={u.role === "admin" ? "violet" : "blue"}>{titleCase(u.role)}</Badge></td>
                  <td>
                    {u.role === "agent" ? (
                      <Select label={`Department for ${u.full_name}`} value={u.department || ""} style={{ minHeight: 34, padding: "4px 8px" }}
                        onChange={(v) => setPending({ user: u, body: { department: v }, title: "Change department?", text: `${u.full_name} will receive ${departments.find((d) => d.code === v)?.name} tickets.` })}
                        options={departments.map((d) => ({ value: d.code, label: d.name }))} />
                    ) : "–"}
                  </td>
                  <td>{u.role === "agent" ? <span className="row small" style={{ gap: 6 }}><span className={`dot ${u.availability === "online" ? "green" : u.availability === "busy" ? "amber" : ""}`} />{titleCase(u.availability)}</span> : "–"}</td>
                  <td><Badge tone={u.status === "active" ? "green" : "red"}>{u.status}</Badge></td>
                  <td className="small muted">{u.last_login_at ? relative(u.last_login_at) : "Never"}</td>
                  <td>
                    <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
                      <Button size="sm" variant="ghost" onClick={() => setPending({ user: u, body: { role: u.role === "agent" ? "admin" : "agent", ...(u.role === "admin" ? { department: "general" } : {}) },
                        title: u.role === "agent" ? "Promote to administrator?" : "Change to agent?",
                        text: u.role === "agent" ? `${u.full_name} will gain full administrative access, including security data.` : `${u.full_name} will lose administrative access and join General Support.` })}>
                        {u.role === "agent" ? "Make admin" : "Make agent"}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setPending({ user: u, body: { status: u.status === "active" ? "disabled" : "active" },
                        title: u.status === "active" ? "Disable account?" : "Enable account?", text: u.status === "active" ? `${u.full_name} will be signed out and cannot sign in.` : `${u.full_name} will be able to sign in again.` })}>
                        {u.status === "active" ? "Disable" : "Enable"}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {creating && <CreateStaff departments={departments} onClose={() => setCreating(false)} onDone={() => reload(true)} />}
      <ConfirmDialog open={!!pending} title={pending?.title} loading={busy} onConfirm={apply} onCancel={() => setPending(null)} danger={pending?.body?.status === "disabled" || pending?.body?.role === "admin"}>
        <p>{pending?.text} This change is recorded in the audit history.</p>
      </ConfirmDialog>
    </div>
  );
}
