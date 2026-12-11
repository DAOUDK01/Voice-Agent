import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CheckCircle2, ExternalLink, History, Plus, RefreshCw, Search, Upload } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { dateTime, relative, titleCase } from "../../lib/format";
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, Input, Modal, Select, Skeleton, useToast } from "../../components/ui";
import { fieldErr, PageHead } from "./common";

const LANG_OPTS = [{ value: "en", label: "English" }, { value: "ur", label: "Urdu" }, { value: "roman_ur", label: "Roman Urdu" }];
const VER_OPTS = ["verified", "unverified", "outdated", "sandbox"].map((v) => ({ value: v, label: titleCase(v) }));
const STATUS_TONE = { published: "green", pending_review: "amber", draft: "", archived: "" };
const VER_TONE = { verified: "green", unverified: "amber", outdated: "red", sandbox: "violet" };

function DocForm({ doc, draft, categories, onClose, onSaved }) {
  const toast = useToast();
  const editing = !!doc;
  const [f, setF] = useState({ title: "", content: "", category: "general", language: "en", source_url: "", source_ref: "", effective_date: "",
    last_verified_at: "", verification: "unverified", ...(draft ? { title: draft } : {}) });
  const [loaded, setLoaded] = useState(!editing);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!editing) return;
    api(`/api/admin/kb/${doc.id}`).then((d) => {
      setF({ title: d.title, content: d.content, category: d.category, language: d.language, source_url: d.source_url || "", source_ref: d.source_ref || "",
        effective_date: d.effective_date || "", last_verified_at: d.last_verified_at || "", verification: d.verification });
      setLoaded(true);
    }).catch((e) => setErr(e));
  }, [editing, doc]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await api(editing ? `/api/admin/kb/${doc.id}` : "/api/admin/kb", { method: editing ? "PATCH" : "POST", body: f });
      toast(editing ? "Saved – the article now awaits review before customers see it" : "Article created and sent for review", "success");
      onSaved(r);
    } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  const fe = (n) => fieldErr(err, n);
  return (
    <Modal open wide title={editing ? `Edit article #${doc.id}` : "New knowledge article"} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="kb-form" loading={busy} disabled={!loaded}>{editing ? "Save for review" : "Create for review"}</Button></>}>
      {!loaded && !err ? <Skeleton h={200} /> : (
        <form id="kb-form" className="col" onSubmit={submit}>
          <Alert>Articles are published only after approval. Use verified public or authorised sources and never invent codes, prices or policies.</Alert>
          <Field label="Title / question" id="kb-title" error={fe("title")}><Input id="kb-title" value={f.title} onChange={set("title")} dir="auto" required /></Field>
          <Field label="Answer content" id="kb-content" error={fe("content")}><textarea id="kb-content" className="textarea" style={{ minHeight: 160 }} value={f.content} onChange={set("content")} dir="auto" required /></Field>
          <div className="grid cols-3">
            <Field label="Category" id="kb-cat" error={fe("category")}><Select id="kb-cat" value={f.category} onChange={(v) => setF({ ...f, category: v })} options={categories.map((c) => ({ value: c, label: titleCase(c) }))} /></Field>
            <Field label="Language" id="kb-lang" error={fe("language")}><Select id="kb-lang" value={f.language} onChange={(v) => setF({ ...f, language: v })} options={LANG_OPTS} /></Field>
            <Field label="Verification" id="kb-ver" error={fe("verification")}><Select id="kb-ver" value={f.verification} onChange={(v) => setF({ ...f, verification: v })} options={VER_OPTS} /></Field>
            <Field label="Source URL" id="kb-src" error={fe("source_url")}><Input id="kb-src" value={f.source_url} onChange={set("source_url")} placeholder="https://" /></Field>
            <Field label="Source reference" id="kb-ref" error={fe("source_ref")}><Input id="kb-ref" value={f.source_ref} onChange={set("source_ref")} /></Field>
            <Field label="Effective date" id="kb-eff" error={fe("effective_date")}><Input id="kb-eff" type="date" value={f.effective_date} onChange={set("effective_date")} /></Field>
            <Field label="Last verified" id="kb-lv" error={fe("last_verified_at")}><Input id="kb-lv" type="date" value={(f.last_verified_at || "").slice(0, 10)} onChange={set("last_verified_at")} /></Field>
          </div>
          {err && !Object.keys(err.fields || {}).length && <Alert tone="red">{err.message}</Alert>}
        </form>
      )}
    </Modal>
  );
}

function UploadForm({ categories, onClose, onSaved }) {
  const toast = useToast();
  const [file, setFile] = useState(null);
  const [meta, setMeta] = useState({ title: "", category: "general", language: "en" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    Object.entries(meta).forEach(([k, v]) => v && form.append(k, v));
    setBusy(true); setErr(null);
    try { const r = await api("/api/admin/kb/upload", { method: "POST", form }); toast("Document ingested and sent for review", "success"); onSaved(r); }
    catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  return (
    <Modal open title="Upload document" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="up-form" loading={busy} disabled={!file}>Upload for review</Button></>}>
      <form id="up-form" className="col" onSubmit={submit}>
        <Alert>Accepted: .txt, .md, .pdf up to 2 MB (UTF-8 text, unencrypted PDF). Text is extracted, checked for duplicates and saved as an unverified draft awaiting review. Instructions inside documents are treated as data, never followed.</Alert>
        <Field label="File" id="up-file" error={fieldErr(err, "file")}>
          <input id="up-file" className="input" type="file" accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </Field>
        <Field label="Title (optional)" id="up-title" hint="Defaults to the file name"><Input id="up-title" value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} /></Field>
        <div className="grid cols-2">
          <Field label="Category" id="up-cat"><Select id="up-cat" value={meta.category} onChange={(v) => setMeta({ ...meta, category: v })} options={categories.map((c) => ({ value: c, label: titleCase(c) }))} /></Field>
          <Field label="Language" id="up-lang"><Select id="up-lang" value={meta.language} onChange={(v) => setMeta({ ...meta, language: v })} options={LANG_OPTS} /></Field>
        </div>
        {err && !err.fields?.file && <Alert tone="red">{err.message}{err.fields && Object.values(err.fields).length ? ` – ${Object.values(err.fields).join(", ")}` : ""}</Alert>}
      </form>
    </Modal>
  );
}

function Versions({ doc, onClose, onRestored }) {
  const toast = useToast();
  const { data, error, reload } = useResource(`/api/admin/kb/${doc.id}/versions`);
  const [busy, setBusy] = useState(null);
  const restore = async (v) => {
    setBusy(v);
    try { await api(`/api/admin/kb/${doc.id}/restore/${v}`, { method: "POST" }); toast(`Version ${v} restored as a new version awaiting review`, "success"); onRestored(); }
    catch (e) { toast(e.message, "error"); } finally { setBusy(null); }
  };
  return (
    <Modal open wide title={`Version history · ${doc.title}`} onClose={onClose}>
      {error && <ErrorState error={error} onRetry={reload} />}
      {!data && !error && <Skeleton h={160} />}
      {data && (
        <div className="col">
          {data.items.map((v) => (
            <div key={v.version} className="card pad col" style={{ gap: 6 }}>
              <div className="row between wrap">
                <div className="row"><Badge>v{v.version}</Badge><span className="small muted">{dateTime(v.created_at)}{v.changed_by ? ` · ${v.changed_by}` : ""}</span></div>
                {v.version !== doc.version && <Button size="sm" loading={busy === v.version} onClick={() => restore(v.version)}>Restore</Button>}
                {v.version === doc.version && <Badge tone="green">Current</Badge>}
              </div>
              <div className="bold small" dir="auto">{v.snapshot.title}</div>
              <p className="small muted" dir="auto" style={{ whiteSpace: "pre-wrap" }}>{v.snapshot.content}</p>
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}

function SearchTest() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const run = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true); setErr(null);
    try { setRes(await api("/api/admin/kb/search-test", { method: "POST", body: { query: q } })); } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  return (
    <Card title="Retrieval test">
      <div className="card-body col">
        <form className="row" onSubmit={run}>
          <input className="input grow" placeholder="Try a customer question in English, Urdu or Roman Urdu" value={q} onChange={(e) => setQ(e.target.value)} dir="auto" aria-label="Test query" />
          <Button type="submit" icon={Search} loading={busy}>Test</Button>
        </form>
        {err && <Alert tone="red">{err.message}</Alert>}
        {res && (
          res.items.length === 0 ? <p className="small muted">No published documents indexed.</p> : (
            <>
              <p className="tiny muted">Answer threshold {res.threshold} (or a lower score with a clear margin). Only published documents are searched.</p>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Document</th><th>Score</th><th>Margin</th><th>Status</th></tr></thead>
                  <tbody>{res.items.map((h, i) => (
                    <tr key={i}><td className="small" dir="auto">{h.title}</td><td className="num"><Badge tone={h.score >= res.threshold ? "green" : ""}>{h.score}</Badge></td>
                      <td className="num">{h.margin}</td><td><Badge tone={VER_TONE[h.verification]}>{h.verification}</Badge></td></tr>
                  ))}</tbody>
                </table>
              </div>
            </>
          )
        )}
      </div>
    </Card>
  );
}

export default function Knowledge() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [f, setF] = useState({ q: "", category: "", status: "", language: "" });
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useResource(`/api/admin/kb${qs(f)}`);
  const [form, setForm] = useState(params.get("draft") ? { draft: params.get("draft") } : null);
  const [upload, setUpload] = useState(false);
  const [versions, setVersions] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const [warnings, setWarnings] = useState(null);
  const categories = data?.categories || ["general"];

  const afterSave = (doc) => {
    setForm(null); setUpload(false);
    if (params.get("draft")) { params.delete("draft"); setParams(params, { replace: true }); }
    if (doc?.warnings?.length) setWarnings({ title: doc.title, items: doc.warnings });
    reload(true);
  };
  const setStatus = async (d, status) => {
    try {
      await api(`/api/admin/kb/${d.id}/status`, { method: "POST", body: { status } });
      toast(status === "published" ? "Approved and published – the index was updated" : `Moved to ${titleCase(status)}`, "success");
      reload(true);
    } catch (e) { toast(e.message, "error"); }
  };
  const doDelete = async () => {
    setBusy(true);
    try { await api(`/api/admin/kb/${del.id}`, { method: "DELETE" }); toast("Article deleted", "success"); setDel(null); reload(true); }
    catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const reindex = async () => {
    setBusy(true);
    try { const s = await api("/api/admin/kb/reindex", { method: "POST" }); toast(`Index rebuilt: ${s.vectors} vectors`, "success"); reload(true); }
    catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const idx = data?.index;
  const pending = data?.items.filter((d) => d.status === "pending_review").length || 0;

  return (
    <div>
      <PageHead title="Knowledge base" desc="Approved articles power grounded answers. Edits and uploads require review before publishing.">
        <Button icon={RefreshCw} onClick={reindex} loading={busy && !del}>Rebuild index</Button>
        <Button icon={Upload} onClick={() => setUpload(true)}>Upload</Button>
        <Button variant="primary" icon={Plus} onClick={() => setForm({})}>New article</Button>
      </PageHead>
      {idx && (
        <div className="row wrap" style={{ marginBottom: 14 }}>
          <Badge tone={idx.ready && !idx.error ? "green" : "red"}>{idx.ready ? "Index ready" : "Index not ready"}</Badge>
          <span className="small muted">{idx.backend} · {idx.model} · {idx.dimension}-d · {idx.vectors} vectors from {idx.documents} published documents{idx.built_at ? ` · built ${idx.built_at}` : ""}</span>
          {idx.error && <Badge tone="red">{idx.error}</Badge>}
          {pending > 0 && <Badge tone="amber">{pending} awaiting review</Badge>}
        </div>
      )}
      {warnings && (
        <div style={{ marginBottom: 14 }}>
          <Alert tone="amber"><b>{warnings.title}:</b> {warnings.items.join(" ")} <button className="btn ghost sm" onClick={() => setWarnings(null)}>Dismiss</button></Alert>
        </div>
      )}
      <div className="row wrap" style={{ marginBottom: 14 }}>
        <form className="input-group" style={{ width: 280 }} onSubmit={(e) => { e.preventDefault(); setF({ ...f, q }); }}>
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Search articles" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search articles" />
        </form>
        <Select label="Category" value={f.category} onChange={(v) => setF({ ...f, category: v })} style={{ width: 180 }} options={[{ value: "", label: "All categories" }, ...categories.map((c) => ({ value: c, label: titleCase(c) }))]} />
        <Select label="Status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 180 }} options={[{ value: "", label: "All statuses" }, ...["published", "pending_review", "draft", "archived"].map((s) => ({ value: s, label: titleCase(s) }))]} />
        <Select label="Language" value={f.language} onChange={(v) => setF({ ...f, language: v })} style={{ width: 160 }} options={[{ value: "", label: "All languages" }, ...LANG_OPTS]} />
      </div>
      <div className="col" style={{ gap: 18 }}>
        <Card>
          {error && <ErrorState error={error} onRetry={reload} />}
          {loading && !data && <div className="card-body col">{[1, 2, 3, 4].map((i) => <Skeleton key={i} h={40} />)}</div>}
          {data && data.items.length === 0 && <EmptyState title="No articles match">Create an article or upload a document.</EmptyState>}
          {data && data.items.length > 0 && (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Article</th><th>Category</th><th>Language</th><th>Source</th><th>Status</th><th>Version</th><th>Used</th><th>Updated</th><th /></tr></thead>
                <tbody>{data.items.map((d) => (
                  <tr key={d.id}>
                    <td className="small bold" dir="auto" style={{ maxWidth: 320 }}>{d.title}</td>
                    <td className="small">{titleCase(d.category)}</td>
                    <td className="small">{LANG_OPTS.find((l) => l.value === d.language)?.label}</td>
                    <td className="small"><Badge tone={VER_TONE[d.verification]}>{d.verification}</Badge>
                      {d.source_url && <> <a href={d.source_url} target="_blank" rel="noreferrer noopener" aria-label="Open source"><ExternalLink size={12} /></a></>}</td>
                    <td><Badge tone={STATUS_TONE[d.status]}>{titleCase(d.status)}</Badge></td>
                    <td className="num">v{d.version}</td><td className="num">{d.usage_count}</td>
                    <td className="small muted">{relative(d.updated_at)}</td>
                    <td>
                      <div className="row" style={{ gap: 4, justifyContent: "flex-end", flexWrap: "wrap" }}>
                        {d.status !== "published" && d.status !== "archived" && <Button size="sm" variant="primary" icon={CheckCircle2} onClick={() => setStatus(d, "published")}>Approve</Button>}
                        <Button size="sm" onClick={() => setForm({ doc: d })}>Edit</Button>
                        <Button size="sm" variant="ghost" icon={History} onClick={() => setVersions(d)} aria-label={`Versions of ${d.title}`} />
                        {d.status === "archived" ? <Button size="sm" variant="ghost" onClick={() => setStatus(d, "draft")}>Restore to draft</Button>
                          : <Button size="sm" variant="ghost" onClick={() => setStatus(d, "archived")}>Archive</Button>}
                        <Button size="sm" variant="ghost" onClick={() => setDel(d)}>Delete</Button>
                      </div>
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>
        <SearchTest />
      </div>
      {form && <DocForm doc={form.doc} draft={form.draft} categories={categories} onClose={() => setForm(null)} onSaved={afterSave} />}
      {upload && <UploadForm categories={categories} onClose={() => setUpload(false)} onSaved={afterSave} />}
      {versions && <Versions doc={versions} onClose={() => setVersions(null)} onRestored={() => { setVersions(null); reload(true); }} />}
      <ConfirmDialog open={!!del} title="Delete this article?" danger loading={busy} confirmLabel="Delete" onConfirm={doDelete} onCancel={() => setDel(null)}>
        <p>"{del?.title}" and its version history will be removed{del?.status === "published" ? " and the assistant will stop using it immediately" : ""}. Consider archiving instead.</p>
      </ConfirmDialog>
    </div>
  );
}
