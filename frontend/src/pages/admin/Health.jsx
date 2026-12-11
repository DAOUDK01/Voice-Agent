import { useState } from "react";
import { CheckCircle2, Database, Mic, RefreshCw, Search, Sparkles, Volume2, XCircle } from "lucide-react";
import { useInterval, useResource } from "../../lib/hooks";
import { dateTime, num, pct, relative, titleCase } from "../../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, SkeletonCards } from "../../components/ui";
import { JsonBlock, PageHead } from "./common";

const SEC = [
  ["login_failed", "Failed sign-ins"], ["login_locked", "Locked-account attempts"], ["rate_limited", "Rate-limited requests"],
  ["forbidden", "Blocked unauthorised access"], ["csrf_failed", "CSRF rejections"], ["prompt_injection", "Prompt-injection attempts"],
  ["blocked_operation", "Blocked operations"],
];

function ServiceCard({ icon: Icon, name, ok, detail, note }) {
  return (
    <div className="card kpi">
      <span className="kpi-label"><Icon size={15} aria-hidden /> {name}</span>
      <span className="row" style={{ gap: 8 }}>
        {ok ? <CheckCircle2 size={20} style={{ color: "var(--green)" }} aria-hidden /> : <XCircle size={20} style={{ color: "var(--amber)" }} aria-hidden />}
        <b>{ok ? "Ready" : "Fallback / degraded"}</b>
      </span>
      <span className="kpi-foot">{detail}</span>
      {note && <span className="kpi-foot">{note}</span>}
    </div>
  );
}

export default function Health() {
  const { data, error, loading, reload } = useResource("/api/admin/health");
  const [open, setOpen] = useState(null);
  useInterval(() => reload(true), 15000);
  const s = data?.services;
  return (
    <div>
      <PageHead title="Security & system health" desc="Restricted view. Counters are recorded at the point where each check is enforced.">
        <Button icon={RefreshCw} onClick={() => reload()} loading={loading && !!data}>Refresh</Button>
      </PageHead>
      {error && <Card><ErrorState error={error} onRetry={reload} /></Card>}
      {!data && !error && <SkeletonCards n={4} />}
      {data && (
        <div className="col" style={{ gap: 18 }}>
          <p className="tiny muted">Generated {dateTime(data.generated_at)} · auto-refreshes every 15 s</p>
          <div className="grid cols-4">
            <ServiceCard icon={Database} name="Database" ok={s.database.ready} detail={s.database.ready ? "Responding to queries" : "Not responding"} />
            <ServiceCard icon={Search} name="Knowledge vector index" ok={s.vector_index.ready && !s.vector_index.error}
              detail={`${s.vector_index.backend || "–"} · ${num(s.vector_index.vectors)} vectors · ${num(s.vector_index.documents)} documents`}
              note={s.vector_index.error || (s.vector_index.built_at ? `Built ${s.vector_index.built_at}` : null)} />
            <ServiceCard icon={Sparkles} name="Language model" ok={s.llm.configured} detail={s.llm.provider} note={!s.llm.configured ? "Grounded templates answer all requests" : null} />
            <ServiceCard icon={Mic} name="Speech recognition" ok={s.stt.server} detail={s.stt.provider} note={!s.stt.server ? "Browser recognition is used; text input always available" : null} />
            <ServiceCard icon={Volume2} name="Speech synthesis (female voices)" ok={!!s.tts.provider && s.tts.provider !== "browser"} detail={s.tts.provider}
              note={`EN ${s.tts.voices?.en} · UR ${s.tts.voices?.ur}`} />
            <div className="card kpi">
              <span className="kpi-label">Failed turns (24 h)</span>
              <span className="kpi-value num">{num(data.failed_turns_24h)}</span>
              <span className="kpi-foot">Decision pipeline errors handled safely</span>
            </div>
          </div>

          <Card title="Security events">
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Event</th><th>Last 24 h</th><th>Last 7 days</th></tr></thead>
                <tbody>{SEC.map(([k, label]) => {
                  const v = data.security[k];
                  return <tr key={k}><td>{label}</td><td className="num">{v ? <Badge tone={v.last_24h ? "amber" : ""}>{v.last_24h}</Badge> : 0}</td><td className="num">{v ? v.last_7d : 0}</td></tr>;
                })}</tbody>
              </table>
            </div>
          </Card>

          <Card title="AI provider calls (24 h)">
            {data.providers_24h.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Component</th><th>Provider</th><th>Calls</th><th>Failures</th><th>Failure rate</th><th>Avg latency</th><th>Last failure</th></tr></thead>
                  <tbody>{data.providers_24h.map((p) => (
                    <tr key={p.component + p.provider}><td>{p.component.toUpperCase()}</td><td>{p.provider}</td><td className="num">{p.calls}</td><td className="num">{p.failures}</td>
                      <td>{p.calls ? <Badge tone={p.failures ? "red" : "green"}>{pct(p.failures / p.calls)}</Badge> : "–"}</td>
                      <td className="num">{num(p.avg_ms)} ms</td><td className="small">{p.last_failure ? relative(p.last_failure) : "–"}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <EmptyState title="No provider calls in the last 24 hours">Server-side speech and language-model calls appear here when used.</EmptyState>}
          </Card>

          <Card title="Recent audit events (redacted)">
            {data.recent_audit.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Target</th><th /></tr></thead>
                  <tbody>{data.recent_audit.map((a) => [
                    <tr key={a.id}>
                      <td className="small">{dateTime(a.created_at)}</td><td className="small">{a.actor || titleCase(a.actor_role || "system")}</td>
                      <td><Badge>{a.action}</Badge></td><td className="small">{a.target_type ? `${a.target_type} #${a.target_id ?? ""}` : "–"}</td>
                      <td>{Object.keys(a.details || {}).length > 0 && <Button size="sm" variant="ghost" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>Details</Button>}</td>
                    </tr>,
                    open === a.id && <tr key={`${a.id}-d`}><td colSpan={5}><JsonBlock value={a.details} /></td></tr>,
                  ])}</tbody>
                </table>
              </div>
            ) : <EmptyState title="No audit events yet" />}
          </Card>
        </div>
      )}
    </div>
  );
}
