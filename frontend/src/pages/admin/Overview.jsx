import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Activity, AlertTriangle, Bot, Clock, MessageSquare, Smile, Ticket, Users } from "lucide-react";
import { qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { num, pct, rupees, titleCase } from "../../lib/format";
import { Badge, Card, EmptyState, ErrorState, Field, Input, Segmented, Select, SkeletonCards } from "../../components/ui";
import { DEPARTMENTS, Donut, HBar, LANGS, PageHead, StackedBars, TICKET_STATUSES, TrendLines } from "./common";

const isoDay = (d) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Karachi" });

function RateKpi({ label, metric, icon: Icon }) {
  const empty = metric?.value == null;
  return (
    <div className="card kpi" title={metric?.definition}>
      <span className="kpi-label"><Icon size={15} aria-hidden /> {label}</span>
      <span className="kpi-value num">{empty ? "–" : pct(metric.value)}</span>
      <span className="kpi-foot">
        {empty ? "No data in this window (denominator is 0)" : `${num(metric.numerator)} of ${num(metric.denominator)}`}
        <span className="sr-only">. Definition: {metric?.definition}</span>
      </span>
    </div>
  );
}

function CountKpi({ label, value, foot, icon: Icon, title }) {
  return (
    <div className="card kpi" title={title}>
      <span className="kpi-label"><Icon size={15} aria-hidden /> {label}</span>
      <span className="kpi-value num">{value == null ? "–" : value}</span>
      {foot && <span className="kpi-foot">{foot}</span>}
    </div>
  );
}

function Empty({ children = "No records in this window yet." }) {
  return <EmptyState title="No data">{children}</EmptyState>;
}

export default function Overview() {
  const nav = useNavigate();
  const [preset, setPreset] = useState("30");
  const [custom, setCustom] = useState({ from: "", to: "" });
  const [f, setF] = useState({ language: "", department: "", category: "", status: "" });

  const range = useMemo(() => {
    if (preset === "custom") return custom;
    const to = new Date();
    const from = new Date(Date.now() - (Number(preset) - 1) * 86400000);
    return { from: isoDay(from), to: isoDay(to) };
  }, [preset, custom]);

  const path = `/api/admin/analytics${qs({ ...range, ...f })}`;
  const { data, error, loading, reload } = useResource(path);
  const k = data?.kpis;

  const complaintRows = useMemo(() => {
    const m = {};
    (data?.complaints || []).forEach((c) => {
      m[c.category] = m[c.category] || { category: c.category };
      m[c.category][c.priority] = (m[c.category][c.priority] || 0) + c.count;
    });
    return Object.values(m);
  }, [data]);
  const categories = useMemo(() => [...new Set((data?.complaints || []).map((c) => c.category))], [data]);
  const resolutionRows = data ? [
    { label: "AI resolved", count: data.resolution.ai }, { label: "Human resolved", count: data.resolution.human },
    { label: "Unresolved (no ticket)", count: data.resolution.unresolved },
  ].filter((r) => r.count > 0) : [];

  return (
    <div>
      <PageHead title="Analytics" desc="Live operational metrics computed from recorded conversations, decisions and tickets." />

      <Card pad className="col" style={{ marginBottom: 18 }}>
        <div className="row wrap" style={{ gap: 14, alignItems: "flex-end" }}>
          <div className="field">
            <label>Period</label>
            <Segmented label="Date range" value={preset} onChange={setPreset}
              options={[{ value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }, { value: "custom", label: "Custom" }]} />
          </div>
          {preset === "custom" && (
            <>
              <Field label="From" id="from"><Input id="from" type="date" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} /></Field>
              <Field label="To" id="to"><Input id="to" type="date" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} /></Field>
            </>
          )}
          <Field label="Language" id="lang"><Select id="lang" value={f.language} onChange={(v) => setF({ ...f, language: v })} options={LANGS} /></Field>
          <Field label="Department" id="dept"><Select id="dept" value={f.department} onChange={(v) => setF({ ...f, department: v })} options={DEPARTMENTS} /></Field>
          <Field label="Complaint category" id="cat">
            <Select id="cat" value={f.category} onChange={(v) => setF({ ...f, category: v })}
              options={[{ value: "", label: "All categories" }, ...["Billing & deductions", "Network & connectivity", "SIM & security", "SIM & ownership", "Agent request", "General enquiry"].map((c) => ({ value: c, label: c }))]} />
          </Field>
          <Field label="Ticket status" id="st">
            <Select id="st" value={f.status} onChange={(v) => setF({ ...f, status: v })} options={[{ value: "", label: "All statuses" }, ...TICKET_STATUSES.map((s) => ({ value: s, label: titleCase(s) }))]} />
          </Field>
        </div>
        <p className="tiny muted">Language filters conversations and AI decisions; department, category and status filter complaint metrics. Daily buckets use Pakistan time.</p>
      </Card>

      {error && <Card><ErrorState error={error} onRetry={reload} /></Card>}
      {loading && !data && <SkeletonCards n={4} h={110} />}
      {data && (
        <div className="col" style={{ gap: 18, opacity: loading ? 0.6 : 1, transition: "opacity .2s" }}>
          <div className="grid cols-4">
            <CountKpi label="Customers" value={num(k.customers.value)} icon={Users} title={k.customers.definition} foot="All registered accounts" />
            <CountKpi label="Conversations" value={num(k.conversations.value)} icon={MessageSquare} title={k.conversations.definition} foot={`${num(k.customer_turns.value)} customer turns processed`} />
            <RateKpi label="AI resolution rate" metric={k.ai_resolution_rate} icon={Bot} />
            <RateKpi label="Escalation rate" metric={k.escalation_rate} icon={AlertTriangle} />
            <CountKpi label="Complaints" value={num(k.tickets.value)} icon={Ticket} title={k.tickets.definition} foot={`${num(k.tickets.open)} open · ${num(k.tickets.resolved)} resolved`} />
            <RateKpi label="Out-of-scope / unsafe turns" metric={k.out_of_scope_rate} icon={Activity} />
            <CountKpi label="Decision latency" value={k.latency_ms.avg == null ? "–" : `${num(k.latency_ms.avg)} ms`} icon={Clock} title={k.latency_ms.definition}
              foot={k.latency_ms.count ? `p95 ${num(k.latency_ms.p95)} ms · ${num(k.latency_ms.count)} turns` : "No turns in this window"} />
            <CountKpi label="Customer rating" value={k.feedback.value == null ? "–" : `${k.feedback.value} / 5`} icon={Smile}
              foot={k.feedback.count ? `${num(k.feedback.count)} ratings` : "No ratings yet"} />
          </div>
          <div className="row wrap">
            <RateKpiInline label="Provider error rate" metric={k.provider_error_rate} />
            <span className="tiny muted">Hover a KPI for its definition. Values are operational rates, not measured model accuracy (see AI evaluation).</span>
          </div>

          <div className="grid cols-2">
            <Card title="Conversation volume">
              <div className="card-body">
                {data.volume.length ? <TrendLines rows={data.volume} xKey="day" label="Conversations per day"
                  lines={[{ key: "conversations", name: "Conversations" }, { key: "escalated", name: "Escalated" }]} /> : <Empty />}
              </div>
            </Card>
            <Card title="AI vs human resolution">
              <div className="card-body">{resolutionRows.length ? <Donut rows={resolutionRows} labelKey="label" label="Resolution split" /> : <Empty>No ended conversations or resolved complaints yet.</Empty>}</div>
            </Card>
            <Card title="Estimated sentiment" action={<Badge>Estimate</Badge>}>
              <div className="card-body">
                {data.sentiment.length ? <Donut rows={data.sentiment} labelKey="label" label="Estimated sentiment distribution" /> : <Empty />}
                <p className="tiny muted">Lexicon-based estimate per customer turn. Not a fact and never a standalone escalation trigger.</p>
              </div>
            </Card>
            <Card title="Frequent intents" action={<span className="tiny muted">Click a bar to inspect</span>}>
              <div className="card-body">
                {data.intents.length ? <HBar rows={data.intents} labelKey="intent" label="Turns per intent" onSelect={(v) => nav(`/admin/inspector?intent=${encodeURIComponent(v)}`)} /> : <Empty />}
              </div>
            </Card>
            <Card title="Decision actions" action={<span className="tiny muted">Click a bar to inspect</span>}>
              <div className="card-body">
                {data.actions.length ? <HBar rows={data.actions} labelKey="action" label="Turns per final action" onSelect={(v) => nav(`/admin/inspector?final_action=${encodeURIComponent(v)}`)} /> : <Empty />}
              </div>
            </Card>
            <Card title="Languages">
              <div className="card-body">{data.languages.length ? <Donut rows={data.languages.map((l) => ({ ...l, language: { en: "English", ur: "Urdu", roman_ur: "Roman Urdu" }[l.language] || l.language }))} labelKey="language" label="Turns per language" /> : <Empty />}</div>
            </Card>
            <Card title="Complaints by category and priority">
              <div className="card-body">{complaintRows.length ? <StackedBars rows={complaintRows} xKey="category" keys={["critical", "high", "medium", "standard"].filter((p) => complaintRows.some((r) => r[p]))} label="Complaints by category and priority" /> : <Empty />}</div>
            </Card>
            <Card title="Ticket status">
              <div className="card-body">{data.ticket_status.length ? <HBar rows={data.ticket_status} labelKey="status" label="Tickets per status" /> : <Empty />}</div>
            </Card>
            <Card title="Response latency trend">
              <div className="card-body">
                {data.latency_trend.length ? <TrendLines rows={data.latency_trend} xKey="day" label="Average decision latency per day in milliseconds" lines={[{ key: "avg_ms", name: "Avg ms" }]} /> : <Empty />}
                <p className="tiny muted">Server-side decision time per turn; browser speech recognition and playback are excluded.</p>
              </div>
            </Card>
            <Card title="Popular packages (assistant & portal activations)">
              {data.popular_packages.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>Package</th><th>Activations</th><th>Sandbox value</th></tr></thead>
                    <tbody>{data.popular_packages.map((p) => <tr key={p.name}><td>{p.name}</td><td className="num">{num(p.activations)}</td><td className="num">{rupees(p.revenue_paisa)}</td></tr>)}</tbody>
                  </table>
                </div>
              ) : <Empty>No confirmed activations in this window.</Empty>}
            </Card>
          </div>

          <Card title="Agent availability and workload">
            {data.agent_workload.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Agent</th><th>Department</th><th>Availability</th><th>Active tickets</th><th>Resolved in window</th></tr></thead>
                  <tbody>{data.agent_workload.map((a) => (
                    <tr key={a.agent}><td>{a.agent}</td><td>{a.department || "–"}</td>
                      <td><span className="row" style={{ gap: 6 }}><span className={`dot ${a.availability === "online" ? "green" : a.availability === "busy" ? "amber" : ""}`} />{titleCase(a.availability)}</span></td>
                      <td className="num">{a.active}</td><td className="num">{a.resolved}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <Empty>No active agents.</Empty>}
          </Card>

          <Card title="AI service calls and failures">
            {data.providers.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Component</th><th>Provider</th><th>Calls</th><th>Failures</th><th>Failure rate</th><th>Avg latency</th></tr></thead>
                  <tbody>{data.providers.map((p) => (
                    <tr key={p.component + p.provider}><td>{p.component.toUpperCase()}</td><td>{p.provider}</td><td className="num">{p.calls}</td><td className="num">{p.failures}</td>
                      <td>{p.calls ? <Badge tone={p.failures ? "red" : "green"}>{pct(p.failures / p.calls)}</Badge> : "–"}</td><td className="num">{num(p.avg_ms)} ms</td></tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <Empty>No server-side AI provider calls recorded in this window (browser speech and local templates are not counted).</Empty>}
          </Card>
        </div>
      )}
    </div>
  );
}

function RateKpiInline({ label, metric }) {
  return (
    <Badge tone={metric.value ? "amber" : ""} title={metric.definition}>
      {label}: {metric.value == null ? "no calls" : `${pct(metric.value)} (${metric.numerator}/${metric.denominator})`}
    </Badge>
  );
}
