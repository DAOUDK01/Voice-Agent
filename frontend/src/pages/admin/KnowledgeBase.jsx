import { useEffect, useState } from "react";
import { BookOpen, Database, FlaskConical, Pencil, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { api, qs } from "../../api";
import { Badge, ConfirmDialog, Empty, ErrorState, Loading, Modal, useAsync, useToast } from "../../components/ui";
import { fmtDate, relTime } from "../../format";

const BLANK = { question: "", answer: "", category: "", keywords: "", status: "active", quality: "good" };

function EntryForm({ initial, categories, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState(initial || BLANK);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const isEdit = !!initial?.id;
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })); };

  const validate = () => {
    const er = {};
    if (!form.question.trim()) er.question = "This field is required";
    else if (form.question.trim().length < 5) er.question = "Must be at least 5 characters";
    if (!form.answer.trim()) er.answer = "This field is required";
    else if (form.answer.trim().length < 10) er.answer = "Must be at least 10 characters";
    if (!form.category.trim()) er.category = "This field is required";
    return er;
  };

  const save = async () => {
    const er = validate();
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    try {
      const saved = await api(isEdit ? `/api/admin/kb/${initial.id}` : "/api/admin/kb", { method: isEdit ? "PUT" : "POST", body: form });
      toast(isEdit ? "Entry updated — retrieval index refreshed" : "Entry added — now available to the assistant");
      onSaved(saved);
    } catch (e) {
      if (e.data?.errors) setErrors(e.data.errors);
      else toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  const Field = ({ k, label, hint, children }) => (
    <div className="field">
      <label htmlFor={`kb-${k}`}>{label}</label>
      {children}
      {errors[k] ? <span className="error" role="alert">{errors[k]}</span> : hint && <span className="hint">{hint}</span>}
    </div>
  );

  return (
    <Modal title={isEdit ? "Edit knowledge entry" : "Add knowledge entry"} onClose={onClose} footer={
      <>
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn primary" onClick={save} disabled={busy}>{busy ? "Saving…" : isEdit ? "Save changes" : "Add entry"}</button>
      </>
    }>
      <div className="stack">
        {Field({ k: "question", label: "Question *", hint: "How a customer would typically ask it.", children: <input id="kb-question" className={`input ${errors.question ? "invalid" : ""}`} value={form.question} onChange={set("question")} placeholder="e.g. How can I track my order?" /> })}
        {Field({ k: "answer", label: "Answer *", hint: "Write it as you'd say it out loud — it will be spoken to customers.", children: <textarea id="kb-answer" className={`textarea ${errors.answer ? "invalid" : ""}`} rows={5} value={form.answer} onChange={set("answer")} /> })}
        <div className="g-1-1">
          {Field({ k: "category", label: "Category *", children: (
            <>
              <input id="kb-category" list="kb-categories" className={`input ${errors.category ? "invalid" : ""}`} value={form.category} onChange={set("category")} placeholder="Choose or type a category" />
              <datalist id="kb-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
            </>
          ) })}
          {Field({ k: "keywords", label: "Alternative phrasings", hint: "Comma-separated; improves matching.", children: <input id="kb-keywords" className="input" value={form.keywords} onChange={set("keywords")} placeholder="where is my package, parcel status" /> })}
        </div>
        <div className="g-1-1">
          {Field({ k: "status", label: "Status", hint: "Only active entries are used by the assistant.", children: (
            <select id="kb-status" className="select" value={form.status} onChange={set("status")}><option value="active">Active</option><option value="draft">Draft</option><option value="archived">Archived</option></select>
          ) })}
          {Field({ k: "quality", label: "Answer quality", children: (
            <select id="kb-quality" className="select" value={form.quality} onChange={set("quality")}><option value="good">Good</option><option value="needs_review">Needs review</option><option value="poor">Poor</option></select>
          ) })}
        </div>
      </div>
    </Modal>
  );
}

function RetrievalTester() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    try { setRes(await api("/api/admin/kb/search-test", { method: "POST", body: { query: q } })); } finally { setBusy(false); }
  };
  return (
    <div className="card">
      <div className="card-h"><div><h3><FlaskConical size={15} style={{ verticalAlign: -2 }} /> Test retrieval</h3><div className="sub">See which entries the assistant would use for a question.</div></div></div>
      <div className="card-b stack">
        <form className="row" onSubmit={run}>
          <input className="input" placeholder="e.g. where is my parcel?" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Test question" />
          <button className="btn primary" disabled={busy || !q.trim()}>{busy ? "…" : "Test"}</button>
        </form>
        {res && (res.results.length === 0 ? <p className="small muted" style={{ margin: 0 }}>No matching entries — the assistant would use its safe fallback.</p> : (
          <div className="stack" style={{ gap: 10 }}>
            {res.results.map((r, i) => (
              <div key={r.id}>
                <div className="row small" style={{ justifyContent: "space-between" }}>
                  <span className="truncate" style={{ fontWeight: i === 0 ? 600 : 400 }}>{r.question}</span>
                  {i === 0 && r.score >= res.threshold && <span className="badge green">Used</span>}
                </div>
                <div className="score-bar small" style={{ marginTop: 4 }}>
                  <div className="track"><div className="fill" style={{ width: `${Math.min(100, r.score * 150)}%`, background: r.score >= res.threshold ? "#00b894" : "#94a3b8" }} /></div>
                  <span className="mono">{r.score.toFixed(3)}</span>
                </div>
              </div>
            ))}
            <p className="small muted" style={{ margin: 0 }}>Confidence threshold: <span className="mono">{res.threshold}</span> (set in Settings). Below it, the assistant offers escalation.</p>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function KnowledgeBase() {
  const toast = useToast();
  const [filters, setFilters] = useState({ search: "", category: "", status: "", quality: "" });
  const [debounced, setDebounced] = useState(filters);
  useEffect(() => { const t = setTimeout(() => setDebounced(filters), 250); return () => clearTimeout(t); }, [filters]);
  const { data, loading, error, reload } = useAsync(() => api(`/api/admin/kb${qs(debounced)}`), [debounced]);
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const hasFilters = Object.values(filters).some(Boolean);

  const doDelete = async () => {
    setBusy(true);
    try {
      await api(`/api/admin/kb/${deleting.id}`, { method: "DELETE" });
      toast("Entry deleted");
      setDeleting(null);
      reload();
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const reindex = async () => {
    const r = await api("/api/admin/kb/reindex", { method: "POST" });
    toast(`Index rebuilt — ${r.entries_indexed} entries`);
    reload();
  };

  return (
    <div className="page">
      <div className="page-h">
        <div><h1>Knowledge Base</h1><p>FAQs and policies the assistant uses to answer customers.</p></div>
        <div className="row">
          <button className="btn" onClick={reindex} title="Rebuild vector index"><RefreshCw size={15} /> Re-index</button>
          <button className="btn primary" onClick={() => setEditing({})}><Plus size={16} /> Add entry</button>
        </div>
      </div>

      <div className="g-2-1" style={{ alignItems: "start", marginBottom: 16 }}>
        <RetrievalTester />
        {data && (
          <div className="card">
            <div className="card-h"><h3><Database size={15} style={{ verticalAlign: -2 }} /> Vector index</h3></div>
            <div className="card-b">
              <dl className="kv">
                <dt>Entries indexed</dt><dd>{data.index.entries_indexed}</dd>
                <dt>Embeddings</dt><dd>{data.index.backend === "openai" ? "OpenAI embeddings" : "Local TF-IDF (word + character n-grams)"}</dd>
                <dt>Last rebuilt</dt><dd>{relTime(data.index.built_at)}</dd>
              </dl>
              <p className="small muted" style={{ margin: "12px 0 0" }}>The index is rebuilt automatically every time an entry is saved or deleted.</p>
            </div>
          </div>
        )}
      </div>

      <div>
        <div className="card">
          <div className="toolbar">
            <div className="input-icon"><Search size={16} /><input className="input" placeholder="Search questions, answers, keywords…" value={filters.search} onChange={set("search")} aria-label="Search knowledge base" /></div>
            <select className="select" value={filters.category} onChange={set("category")} aria-label="Category"><option value="">All categories</option>{data?.categories.map((c) => <option key={c}>{c}</option>)}</select>
            <select className="select" value={filters.status} onChange={set("status")} aria-label="Status"><option value="">Any status</option><option value="active">Active</option><option value="draft">Draft</option><option value="archived">Archived</option></select>
            <select className="select" value={filters.quality} onChange={set("quality")} aria-label="Quality"><option value="">Any quality</option><option value="good">Good</option><option value="needs_review">Needs review</option><option value="poor">Poor</option></select>
            {hasFilters && <button className="btn ghost sm" onClick={() => setFilters({ search: "", category: "", status: "", quality: "" })}>Clear</button>}
          </div>
          {error ? <div style={{ padding: 16 }}><ErrorState error={error} onRetry={reload} /></div> : loading && !data ? <Loading /> : data.entries.length === 0 ? (
            <Empty icon={BookOpen} title={hasFilters ? "No entries match" : "Your knowledge base is empty"}>
              {hasFilters ? "Try different filters." : <button className="btn primary sm" style={{ marginTop: 10 }} onClick={() => setEditing({})}><Plus size={14} /> Add your first entry</button>}
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Question</th><th>Category</th><th>Status</th><th>Quality</th><th>Used</th><th>Updated</th><th /></tr></thead>
                <tbody>
                  {data.entries.map((e) => (
                    <tr key={e.id}>
                      <td style={{ maxWidth: 340 }}>
                        <div style={{ fontWeight: 500 }} className="truncate">{e.question}</div>
                        <div className="small muted truncate">{e.answer}</div>
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>{e.category}</td>
                      <td><Badge value={e.status} /></td>
                      <td><Badge value={e.quality} /></td>
                      <td>{e.usage_count}</td>
                      <td className="muted" style={{ whiteSpace: "nowrap" }} title={fmtDate(e.updated_at)}>{relTime(e.updated_at)}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        <button className="btn ghost sm icon" onClick={() => setEditing(e)} aria-label={`Edit ${e.question}`}><Pencil size={15} /></button>
                        <button className="btn ghost sm icon" onClick={() => setDeleting(e)} aria-label={`Delete ${e.question}`} style={{ color: "var(--red)" }}><Trash2 size={15} /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

      </div>

      {editing && <EntryForm initial={editing.id ? editing : null} categories={data?.categories || []} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
      {deleting && <ConfirmDialog title="Delete entry?" message={`“${deleting.question}” will be permanently removed and the assistant will stop using it.`} busy={busy} onConfirm={doDelete} onCancel={() => setDeleting(null)} />}
    </div>
  );
}
