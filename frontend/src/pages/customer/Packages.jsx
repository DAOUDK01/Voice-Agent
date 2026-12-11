import { useMemo, useState } from "react";
import { CheckCircle2, ExternalLink, GitCompare, Info, Search, Sparkles, X } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { Alert, Badge, Button, Card, EmptyState, ErrorState, Modal, Segmented, Select, SkeletonCards, useToast } from "../../components/ui";
import { dateTime, mb, num, rupees } from "../../lib/format";

const PERIODS = [{ value: "", label: "All" }, { value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }, { value: "other", label: "Other" }];
const TYPES = [{ value: "", label: "All types" }, { value: "internet", label: "Internet" }, { value: "calls", label: "Calls" }, { value: "sms", label: "SMS" }, { value: "hybrid", label: "All-in-one" }];
const SORTS = [{ value: "price_asc", label: "Price: low to high" }, { value: "price_desc", label: "Price: high to low" }, { value: "data_desc", label: "Most data" }, { value: "validity_desc", label: "Longest validity" }];

function SourceBadge({ p }) {
  return p.is_sandbox
    ? <Badge tone="violet" title="Fictional values for this sandbox">Sandbox package</Badge>
    : <Badge tone="amber" title={`Published Jazz values collected ${p.effective_date || ""}; not live-verified`}>Published values · verify</Badge>;
}

function PackageCard({ p, selected, onCompare, onActivate, compareFull }) {
  return (
    <article className={`card pkg ${selected ? "selected" : ""}`} aria-label={p.name}>
      <div className="row between" style={{ alignItems: "flex-start" }}>
        <div>
          <div className="row wrap" style={{ gap: 6, marginBottom: 6 }}>
            <Badge>{p.period === "other" ? `${p.validity_days}-day` : p.period}</Badge>
            <Badge tone="blue">{p.type === "hybrid" ? "All-in-one" : p.type}</Badge>
            {p.active && <Badge tone="green">Active</Badge>}
          </div>
          <h3 style={{ fontSize: 16 }}>{p.name}</h3>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="price num">{p.price_display}</div>
          <div className="tiny muted">{p.validity_display}</div>
        </div>
      </div>
      <div className="allow">
        <div><b className="num">{p.data_mb ? mb(p.data_mb) : "–"}</b><span>Data</span></div>
        <div><b className="num">{p.onnet_minutes ? num(p.onnet_minutes) : "–"}</b><span>Jazz minutes</span></div>
        <div><b className="num">{p.offnet_minutes ? num(p.offnet_minutes) : "–"}</b><span>Other networks</span></div>
        <div><b className="num">{p.sms ? num(p.sms) : "–"}</b><span>SMS</span></div>
      </div>
      {p.description && <p className="small muted">{p.description}</p>}
      <div className="row wrap" style={{ gap: 6 }}>
        <SourceBadge p={p} />
        {p.regional && <Badge tone={p.eligible ? "green" : ""}>{p.eligible ? `Available in ${p.eligibility}` : `Only in ${p.eligibility}`}</Badge>}
      </div>
      <div className="row" style={{ marginTop: "auto" }}>
        <label className="row small" style={{ gap: 6, cursor: compareFull && !selected ? "not-allowed" : "pointer" }}>
          <input type="checkbox" checked={selected} disabled={compareFull && !selected} onChange={() => onCompare(p)} /> Compare
        </label>
        <span className="grow" />
        <Button variant="primary" size="sm" onClick={() => onActivate(p)} disabled={!p.eligible || p.active}
          title={!p.eligible ? p.eligibility_note : p.active ? "Already active" : undefined}>
          {p.active ? "Active" : "Activate"}
        </Button>
      </div>
    </article>
  );
}

function Recommender({ onPick }) {
  const [budget, setBudget] = useState("");
  const [focus, setFocus] = useState("");
  const [period, setPeriod] = useState("");
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const run = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const b = budget ? Math.round(parseFloat(budget) * 100) : null;
      if (budget && (!b || b <= 0)) throw new Error("Enter a valid budget");
      setRes(await api("/api/customer/packages/recommend", { method: "POST", body: { budget_paisa: b, focus, period } }));
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };
  const items = res ? (res.matches.length ? res.matches : res.alternatives) : [];
  return (
    <Card title={<span className="row"><Sparkles size={16} color="var(--red)" /> Find the right package</span>}>
      <form className="card-body col" onSubmit={run}>
        <div className="grid cols-3">
          <div className="field"><label htmlFor="rb">Budget (Rs)</label><input id="rb" className="input" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value.replace(/[^\d.]/g, ""))} placeholder="Any" /></div>
          <div className="field"><label htmlFor="rf">I mostly use</label><Select id="rf" value={focus} onChange={setFocus} options={[{ value: "", label: "A bit of everything" }, { value: "data", label: "Internet" }, { value: "calls", label: "Calls" }, { value: "sms", label: "SMS" }]} /></div>
          <div className="field"><label htmlFor="rp">Duration</label><Select id="rp" value={period} onChange={setPeriod} options={[{ value: "", label: "Any" }, { value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }]} /></div>
        </div>
        <div className="row"><Button variant="dark" type="submit" loading={busy}>Recommend</Button>{err && <span className="small" style={{ color: "var(--red)" }}>{err}</span>}</div>
        {res && (
          <div className="col" aria-live="polite">
            {res.matches.length === 0 && <Alert tone="amber">No package matches all your criteria. These are the closest alternatives.</Alert>}
            {items.length === 0 && <p className="muted small">No available packages fit these needs right now.</p>}
            {items.map((p, i) => (
              <div key={p.id} className="row between wrap" style={{ padding: "10px 12px", border: "1px solid var(--line)", borderRadius: 10 }}>
                <div className="grow">
                  <div className="bold">{i + 1}. {p.name} <span className="muted num">· {p.price_display}</span></div>
                  <div className="small muted">{p.reason}</div>
                </div>
                <Button size="sm" onClick={() => onPick(p)}>Activate</Button>
              </div>
            ))}
            <p className="tiny muted">Ranked by fixed rules from the live catalog (budget, usage type, duration, eligibility and your active packages).</p>
          </div>
        )}
      </form>
    </Card>
  );
}

function ActivationFlow({ pkg, onClose, onDone }) {
  const [quote, setQuote] = useState(null);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useState(() => {
    (async () => {
      try { setQuote(await api("/api/customer/activation/quote", { method: "POST", body: { package_id: pkg.id } })); }
      catch (e) { setError(e); }
    })();
  });

  const confirm = async () => {
    if (busy || !quote) return;
    setBusy(true);
    try {
      const r = await api("/api/customer/activation/confirm", { method: "POST", body: { token: quote.token } });
      setResult(r);
      onDone();
    } catch (e) {
      if (e.status === 0) {
        // Lost response: retrying with the same token is safe and returns the original result.
        try { const r = await api("/api/customer/activation/confirm", { method: "POST", body: { token: quote.token } }); setResult(r); onDone(); }
        catch (e2) { setError(e2); }
      } else setError(e);
    } finally { setBusy(false); }
  };
  const cancel = async () => {
    if (quote && !result) api("/api/customer/activation/cancel", { method: "POST", body: { token: quote.token } }).catch(() => {});
    onClose();
  };

  let body;
  if (result) {
    body = (
      <div className="col">
        <Alert tone="green" icon={CheckCircle2}><b>{result.subscription.package_name}</b> is active.</Alert>
        <dl className="kv">
          <dt>Charged</dt><dd className="num">{result.transaction.amount_display}</dd>
          <dt>New balance</dt><dd className="num">{result.balance_display}</dd>
          <dt>Benefits</dt><dd>{result.subscription.benefits}</dd>
          <dt>Valid until</dt><dd>{dateTime(result.subscription.expires_at)}</dd>
          <dt>Reference</dt><dd className="num">{result.transaction.reference}</dd>
        </dl>
      </div>
    );
  } else if (error) {
    const insufficient = error.code === "insufficient_balance";
    body = (
      <div className="col">
        <Alert tone="red">{error.message}</Alert>
        {insufficient && error.extra?.shortfall_paisa != null && (
          <p className="small">You need <b>{rupees(error.extra.shortfall_paisa)}</b> more. Nothing has been charged. Try a cheaper package or ask the assistant for options within your balance.</p>
        )}
        {error.code === "price_changed" && <p className="small">Close this window and start again to see the current price.</p>}
      </div>
    );
  } else if (!quote) {
    body = <SkeletonCards n={1} h={140} />;
  } else {
    body = (
      <div className="col">
        <p>Please review the details. Your balance is charged only after you confirm.</p>
        <dl className="kv">
          <dt>Package</dt><dd className="bold">{quote.package.name}</dd>
          <dt>Benefits</dt><dd>{quote.package.benefits}</dd>
          <dt>Validity</dt><dd>{quote.package.validity_display}</dd>
          <dt>Total price</dt><dd className="bold num" style={{ fontSize: 18 }}>{quote.price_display}</dd>
          <dt>Current balance</dt><dd className="num">{quote.balance_display}</dd>
          <dt>Balance after</dt><dd className="num">{quote.balance_after_display}</dd>
        </dl>
        <Alert tone="blue" icon={Info}>
          {quote.package.is_sandbox ? "Sandbox package with fictional values. " : "Values are from published Jazz material and may have changed. "}
          This confirmation expires at {dateTime(quote.expires_at)}.
        </Alert>
      </div>
    );
  }
  return (
    <Modal open title={result ? "Activation complete" : `Activate ${pkg.name}`} onClose={cancel}
      footer={result || error ? <Button variant="primary" onClick={onClose}>Done</Button> : (
        <><Button onClick={cancel} disabled={busy}>Cancel</Button>
          <Button variant="primary" onClick={confirm} loading={busy} disabled={!quote}>Confirm & pay {quote ? quote.price_display : ""}</Button></>
      )}>
      {body}
    </Modal>
  );
}

function Compare({ items, onClose }) {
  const rows = [
    ["Price", (p) => p.price_display], ["Validity", (p) => p.validity_display], ["Data", (p) => (p.data_mb ? mb(p.data_mb) : "–")],
    ["Jazz minutes", (p) => num(p.onnet_minutes)], ["Other-network minutes", (p) => num(p.offnet_minutes)], ["SMS", (p) => num(p.sms)],
    ["Price per GB", (p) => (p.data_mb ? rupees(Math.round(p.price_paisa / (p.data_mb / 1024))) : "–")],
    ["Price per day", (p) => rupees(Math.round(p.price_paisa / p.validity_days))], ["Availability", (p) => (p.regional ? `Only ${p.eligibility}` : "Nationwide")],
    ["Source", (p) => (p.is_sandbox ? "Sandbox" : <a href={p.source_url} target="_blank" rel="noreferrer">Published page <ExternalLink size={11} /></a>)],
  ];
  return (
    <Modal open wide title="Compare packages" onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th scope="col">Feature</th>{items.map((p) => <th key={p.id} scope="col">{p.name}</th>)}</tr></thead>
          <tbody>{rows.map(([label, f]) => <tr key={label}><th scope="row" className="small">{label}</th>{items.map((p) => <td key={p.id} className="num">{f(p)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </Modal>
  );
}

export default function Packages() {
  const [q, setQ] = useState("");
  const [period, setPeriod] = useState("");
  const [type, setType] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [sort, setSort] = useState("price_asc");
  const [compare, setCompare] = useState([]);
  const [showCompare, setShowCompare] = useState(false);
  const [activating, setActivating] = useState(null);
  const path = `/api/customer/packages${qs({ q, period, type, sort, max_price: maxPrice ? Math.round(parseFloat(maxPrice) * 100) : "" })}`;
  const { data, error, loading, reload } = useResource(path);
  const toggleCompare = (p) => setCompare((c) => (c.some((x) => x.id === p.id) ? c.filter((x) => x.id !== p.id) : c.length < 3 ? [...c, p] : c));
  const items = data?.items || [];
  const compareItems = useMemo(() => compare.map((c) => items.find((p) => p.id === c.id) || c), [compare, items]);

  return (
    <div className="col" style={{ gap: 18 }}>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>Packages</h2>
          <p>Search, compare and activate bundles. Your balance: <b className="num">{data ? rupees(data.balance_paisa) : "…"}</b></p>
        </div>
      </div>
      <Recommender onPick={setActivating} />
      <Card>
        <div className="card-body col">
          <div className="row wrap">
            <div className="input-group grow" style={{ minWidth: 200 }}>
              <Search size={16} aria-hidden />
              <input className="input" placeholder="Search packages" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search packages" />
            </div>
            <input className="input" style={{ width: 150 }} inputMode="decimal" placeholder="Max price (Rs)" value={maxPrice} aria-label="Maximum price in rupees"
              onChange={(e) => setMaxPrice(e.target.value.replace(/[^\d.]/g, ""))} />
            <Select value={type} onChange={setType} options={TYPES} label="Package type" style={{ width: 150 }} />
            <Select value={sort} onChange={setSort} options={SORTS} label="Sort packages" style={{ width: 190 }} />
          </div>
          <Segmented label="Validity" value={period} onChange={setPeriod} options={PERIODS} />
        </div>
      </Card>

      {compare.length > 0 && (
        <div className="card pad row between wrap" style={{ position: "sticky", top: 72, zIndex: 10 }}>
          <span className="row wrap"><GitCompare size={16} /> <b>{compare.length}</b> selected:{compare.map((p) => (
            <Badge key={p.id}>{p.name} <button className="btn ghost icon sm" style={{ minHeight: 18, width: 18 }} aria-label={`Remove ${p.name}`} onClick={() => toggleCompare(p)}><X size={12} /></button></Badge>
          ))}</span>
          <Button variant="dark" size="sm" disabled={compare.length < 2} onClick={() => setShowCompare(true)}>Compare {compare.length < 2 ? "(pick 2-3)" : ""}</Button>
        </div>
      )}

      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <SkeletonCards n={3} h={260} /> : items.length === 0 ? (
        <EmptyState title="No packages match your filters">Try a different search, price or validity.</EmptyState>
      ) : (
        <div className="grid cols-3">
          {items.map((p) => (
            <PackageCard key={p.id} p={p} selected={compare.some((c) => c.id === p.id)} compareFull={compare.length >= 3}
              onCompare={toggleCompare} onActivate={setActivating} />
          ))}
        </div>
      )}
      {showCompare && <Compare items={compareItems} onClose={() => setShowCompare(false)} />}
      {activating && <ActivationFlow pkg={activating} onClose={() => setActivating(null)} onDone={() => reload(true)} />}
    </div>
  );
}
