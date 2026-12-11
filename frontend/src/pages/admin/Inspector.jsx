import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowRight, ExternalLink, Pause, Play, ShieldCheck } from "lucide-react";
import { api, qs } from "../../lib/api";
import { useInterval } from "../../lib/hooks";
import { dateTime, relative, titleCase, time } from "../../lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorState, PriorityBadge, Select, Skeleton } from "../../components/ui";
import { ACTION_TONE, JsonBlock, LANGS, PageHead } from "./common";

const ACTIONS = ["ANSWER", "CLARIFY", "RECOMMEND", "TROUBLESHOOT", "EXECUTE_AUTHORIZED_OPERATION", "CREATE_TICKET", "ESCALATE", "REJECT_OUT_OF_SCOPE"];
const LANG_LABEL = { en: "English", ur: "Urdu", roman_ur: "Roman Urdu" };

const SHORT = { EXECUTE_AUTHORIZED_OPERATION: "EXECUTE (AUTHORIZED)", REJECT_OUT_OF_SCOPE: "REJECT (OUT OF SCOPE)" };
const ActionBadge = ({ a }) => (a ? <Badge tone={ACTION_TONE[a]} title={a.replace(/_/g, " ")} style={{ whiteSpace: "normal", textAlign: "center" }}>{(SHORT[a] || a).replace(/_/g, " ")}</Badge> : <span className="muted">–</span>);

function Verification({ v }) {
  if (!v) return <span className="muted">Not applicable</span>;
  if (v.result) {
    return (
      <div className="col" style={{ gap: 8 }}>
        <div className="row wrap">
          <Badge tone={v.result === "matching_transaction" ? "green" : v.result === "unavailable" ? "red" : "amber"}>{titleCase(v.result)}</Badge>
          {v.window && <span className="small muted">Checked {v.window}</span>}
          {v.claimed_amount_paisa != null && <span className="small muted">Claimed Rs {(v.claimed_amount_paisa / 100).toLocaleString()}</span>}
        </div>
        {v.candidates?.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Reference</th><th>Amount</th><th>Description</th><th>When</th></tr></thead>
              <tbody>{v.candidates.map((c) => <tr key={c.reference}><td className="small">{c.reference}</td><td className="num">{c.amount}</td><td className="small">{c.description}</td><td className="small">{dateTime(c.created_at)}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </div>
    );
  }
  if (v.diagnostics) {
    const d = v.diagnostics;
    return (
      <dl className="kv">
        <dt>Area</dt><dd>{d.city}</dd>
        <dt>Simulated outage</dt><dd>{d.outage ? `${titleCase(d.outage.service)} – ${d.outage.description}` : "None recorded"}</dd>
        <dt>Active packages</dt><dd>{d.active_packages}</dd>
        <dt>Data remaining</dt><dd>{d.data_remaining_mb} MB</dd>
        <dt>Account</dt><dd>{d.account_status}</dd>
      </dl>
    );
  }
  return <JsonBlock value={v} />;
}

function Detail({ id, version }) {
  const [state, setState] = useState({ data: null, error: null });
  useEffect(() => {
    let live = true;
    api(`/api/admin/inspector/events/${id}`).then((data) => live && setState({ data, error: null })).catch((error) => live && setState({ data: null, error }));
    return () => { live = false; };
  }, [id, version]);
  const e = state.data;
  if (state.error) return <ErrorState error={state.error} />;
  if (!e) return <div className="card-body col"><Skeleton h={20} /><Skeleton h={120} /><Skeleton h={80} /></div>;
  const lat = e.latency || {};
  return (
    <div className="card-body col" style={{ gap: 18 }}>
      <div className="row wrap between">
        <div className="row wrap">
          <Badge tone={e.status === "completed" ? "green" : e.status === "failed" ? "red" : "amber"}>{titleCase(e.status)}</Badge>
          <span className="small muted">{dateTime(e.created_at)} (PKT)</span>
        </div>
        <span className="tiny muted" title="Correlation / turn ID">Turn {e.turn_id}</span>
      </div>
      <div>
        <div className="section-title" style={{ marginBottom: 6 }}>Redacted customer query</div>
        <div className="card pad" dir="auto" style={{ background: "var(--surface-2)" }}>{e.redacted_query || <span className="muted">(empty)</span>}</div>
      </div>

      <div>
        <div className="section-title" style={{ marginBottom: 8 }}>Decision path</div>
        <div className="row wrap" style={{ gap: 8 }}>
          <div className="card pad" style={{ padding: 12 }}><div className="tiny muted">Proposed action</div><ActionBadge a={e.proposed_action} /></div>
          <ArrowRight size={16} className="muted" aria-hidden />
          <div className="card pad" style={{ padding: 12 }}><div className="tiny muted">Final backend decision</div><ActionBadge a={e.final_action} /></div>
          <ArrowRight size={16} className="muted" aria-hidden />
          <div className="card pad" style={{ padding: 12 }}><div className="tiny muted">Committed outcome</div><Badge tone={e.outcome === "committed" || e.outcome === "ticket_created" ? "green" : ""}>{e.outcome ? titleCase(e.outcome) : "Pending"}</Badge></div>
        </div>
        {e.policy_reason && <p className="small" style={{ marginTop: 10 }}><b>Policy reason:</b> {e.policy_reason}</p>}
      </div>

      <dl className="kv">
        <dt>Customer</dt><dd>{e.customer || "–"}</dd>
        <dt>Language</dt><dd>{LANG_LABEL[e.language] || e.language || "–"}</dd>
        <dt>Input mode</dt><dd>{titleCase(e.input_mode || "–")}</dd>
        <dt>Intent</dt><dd>{titleCase(e.intent || "–")} <span className="tiny muted">via {e.intent_source || "rules"}</span></dd>
        <dt>Sentiment (est.)</dt><dd>{titleCase(e.sentiment_label || "–")} {e.sentiment_score != null && <span className="tiny muted">score {e.sentiment_score}</span>}</dd>
        <dt>Risk</dt><dd><Badge tone={{ critical: "red", high: "amber", medium: "blue" }[e.risk]}>{titleCase(e.risk || "low")}</Badge></dd>
        <dt>Domain check</dt><dd>{titleCase(e.domain || "–")}</dd>
        <dt>Department</dt><dd>{e.department ? titleCase(e.department) : "–"}</dd>
        <dt>Priority</dt><dd>{e.priority ? <PriorityBadge p={e.priority} /> : "–"}</dd>
        <dt>Ticket</dt><dd>{e.ticket_reference || "–"}</dd>
        <dt>LLM provider</dt><dd>{e.llm_provider || "None (deterministic rules and templates)"}</dd>
      </dl>

      <div>
        <div className="section-title" style={{ marginBottom: 8 }}>Retrieved sources</div>
        {e.retrieval?.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Source</th><th>Score</th><th>Margin</th><th>Status</th></tr></thead>
              <tbody>{e.retrieval.map((r, i) => (
                <tr key={i}>
                  <td className="small">{r.title || titleCase(r.source || "")}{r.source_url && <> <a href={r.source_url} target="_blank" rel="noreferrer noopener" aria-label="Open source"><ExternalLink size={12} /></a></>}</td>
                  <td className="num">{r.score ?? "–"}</td><td className="num">{r.margin ?? "–"}</td>
                  <td>{r.verification ? <Badge tone={r.verification === "verified" ? "green" : r.verification === "sandbox" ? "violet" : "amber"}>{r.verification}</Badge> : "–"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <p className="small muted">No knowledge retrieval for this turn.</p>}
      </div>

      <div>
        <div className="section-title" style={{ marginBottom: 8 }}>Verification</div>
        <Verification v={e.verification} />
      </div>

      <div>
        <div className="section-title" style={{ marginBottom: 8 }}>Latency</div>
        <div className="row wrap">
          {Object.keys(lat).length ? Object.entries(lat).map(([k, v]) => <Badge key={k}>{titleCase(k.replace(/_ms$/, ""))}: {v ?? "–"} ms</Badge>) : <span className="small muted">Not recorded</span>}
        </div>
      </div>

      <div>
        <div className="section-title" style={{ marginBottom: 8 }}>Chronological pipeline steps</div>
        {e.steps?.length ? (
          <div className="steps">
            {e.steps.map((s, i) => {
              const { stage, at_ms: at, ...rest } = s;
              return (
                <div className="step" key={i}>
                  <span className="num muted">+{at} ms</span>
                  <span><b>{titleCase(stage)}</b>{Object.keys(rest).length > 0 && <span className="muted"> · {Object.entries(rest).map(([k, v]) => `${titleCase(k)}: ${v ?? "–"}`).join(" · ")}</span>}</span>
                </div>
              );
            })}
          </div>
        ) : <p className="small muted">No steps recorded.</p>}
      </div>
    </div>
  );
}

export default function Inspector() {
  const [params, setParams] = useSearchParams();
  const filters = { final_action: params.get("final_action") || "", intent: params.get("intent") || "", language: params.get("language") || "" };
  const [items, setItems] = useState(null);
  const [error, setError] = useState(null);
  const [live, setLive] = useState(true);
  const [selected, setSelected] = useState(null);
  const [fresh, setFresh] = useState(new Set());
  const known = useRef(new Set());
  const first = useRef(true);
  const key = JSON.stringify(filters);

  const load = async () => {
    try {
      const r = await api(`/api/admin/inspector/events${qs(filters)}`);
      const newIds = r.items.filter((e) => !known.current.has(e.id)).map((e) => e.id);
      r.items.forEach((e) => known.current.add(e.id));
      if (!first.current && newIds.length) {
        setFresh(new Set(newIds));
        setTimeout(() => setFresh(new Set()), 1800);
      }
      first.current = false;
      setItems(r.items);
      setError(null);
    } catch (e) { setError(e); }
  };
  useEffect(() => { known.current = new Set(); first.current = true; setItems(null); load(); /* eslint-disable-next-line */ }, [key]);
  useInterval(load, 2500, live);

  const setFilter = (k, v) => {
    const p = new URLSearchParams(params);
    if (v) p.set(k, v); else p.delete(k);
    setParams(p, { replace: true });
  };
  const sel = items?.find((e) => e.id === selected);

  return (
    <div>
      <PageHead title="AI Decision Inspector" desc="Structured decision events recorded for each customer turn, updating live.">
        <Button icon={live ? Pause : Play} onClick={() => setLive((x) => !x)} aria-pressed={!live}>{live ? "Pause live updates" : "Resume live updates"}</Button>
      </PageHead>
      <div style={{ marginBottom: 14 }}>
        <Alert icon={ShieldCheck}>Shows recorded values only. Queries are redacted (phone numbers, CNICs, card numbers and secrets removed). System prompts, raw provider payloads and private model reasoning are never stored or shown. Each view is audited.</Alert>
      </div>
      <div className="row wrap" style={{ marginBottom: 14 }}>
        <Select label="Filter by action" value={filters.final_action} onChange={(v) => setFilter("final_action", v)} options={[{ value: "", label: "All actions" }, ...ACTIONS.map((a) => ({ value: a, label: a.replace(/_/g, " ") }))]} style={{ width: 260 }} />
        <Select label="Filter by language" value={filters.language} onChange={(v) => setFilter("language", v)} options={LANGS} style={{ width: 180 }} />
        {filters.intent && <Badge tone="blue">Intent: {titleCase(filters.intent)} <button className="btn ghost sm" style={{ minHeight: 20, padding: "0 4px" }} onClick={() => setFilter("intent", "")} aria-label="Clear intent filter">×</button></Badge>}
        <span className="row small muted" style={{ marginLeft: "auto", gap: 6 }}><span className={`dot ${live ? "green" : ""}`} />{live ? "Live · refreshing every 2.5 s" : "Paused"}</span>
      </div>
      <div className="split" style={{ gridTemplateColumns: "minmax(0, 1.1fr) minmax(0, 1fr)" }}>
        <Card title={`Events${items ? ` (${items.length} latest)` : ""}`}>
          {error && !items && <ErrorState error={error} onRetry={load} />}
          {!items && !error && <div className="card-body col">{[1, 2, 3, 4].map((i) => <Skeleton key={i} h={44} />)}</div>}
          {items && items.length === 0 && <EmptyState title="No decision events yet">Events appear here as soon as customers speak or type in a support call.</EmptyState>}
          {items && items.length > 0 && (
            <div role="list" aria-live="polite">
              {items.map((e) => (
                <div key={e.id} role="listitem" tabIndex={0} className={`event-row ${selected === e.id ? "selected" : ""} ${fresh.has(e.id) ? "new" : ""}`}
                  onClick={() => setSelected(e.id)} onKeyDown={(ev) => (ev.key === "Enter" || ev.key === " ") && (ev.preventDefault(), setSelected(e.id))}>
                  <div className="col" style={{ gap: 2 }}>
                    <span className="small bold num">{time(e.created_at)}</span>
                    <span className="tiny muted">{relative(e.created_at)}</span>
                  </div>
                  <div className="col" style={{ gap: 2, minWidth: 0 }}>
                    <span className="small ellipsis" dir="auto">{e.redacted_query || "…"}</span>
                    <span className="tiny muted ellipsis">{titleCase(e.intent || "pending")} · {LANG_LABEL[e.language] || "–"}{e.ticket_reference ? ` · ${e.ticket_reference}` : ""}</span>
                  </div>
                  <div className="hide-sm">{e.status === "processing" ? <Badge tone="amber">Processing</Badge> : <ActionBadge a={e.final_action} />}</div>
                  <div className="hide-sm tiny muted">{e.outcome ? titleCase(e.outcome) : "–"}</div>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Card title="Event detail" style={{ position: "sticky", top: 80 }}>
          {sel ? <Detail id={sel.id} version={`${sel.status}-${sel.updated_at}`} /> : <EmptyState title="Select an event">Choose an event to see its redacted query, retrieval evidence, verification, decision and timing.</EmptyState>}
        </Card>
      </div>
    </div>
  );
}
