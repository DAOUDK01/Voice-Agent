import { useState } from "react";
import { AlertOctagon, BarChart3, CheckCircle2, Clock, PhoneCall, Smile, Timer } from "lucide-react";
import { api } from "../../api";
import { BarList, ResponseTimeTrend, VolumeTrend } from "../../components/charts";
import { Empty, ErrorState, Loading, useAsync } from "../../components/ui";
import { fmtDuration, fmtMs } from "../../format";
import { Kpi } from "./Dashboard";

const SOURCE_LABEL = { kb: "Knowledge base", ai: "AI generated (RAG)", smalltalk: "Small talk", fallback: "Safe fallback", escalation: "Escalation", clarify: "Asked to repeat" };
const SENT_LABEL = { positive: "Positive", neutral: "Neutral", negative: "Negative", angry: "Angry" };

export default function Analytics() {
  const [days, setDays] = useState(7);
  const { data, loading, error, reload } = useAsync(() => api(`/api/admin/analytics?days=${days}`), [days]);

  return (
    <div className="page">
      <div className="page-h">
        <div><h1>Analytics</h1><p>How well the assistant is resolving customer queries.</p></div>
        <div className="tabs" role="tablist" aria-label="Date range">
          {[7, 30, 90].map((d) => <button key={d} role="tab" aria-selected={days === d} className={days === d ? "active" : ""} onClick={() => setDays(d)}>Last {d} days</button>)}
        </div>
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <Loading /> : !data.has_data ? (
        <div className="card"><Empty icon={BarChart3} title="No records found for this period">Analytics appear once customers have used the voice assistant. Try a longer date range.</Empty></div>
      ) : (
        <div style={{ opacity: loading ? 0.6 : 1, transition: "opacity .2s" }}>
          <div className="kpis">
            <Kpi icon={PhoneCall} label="Total calls" value={data.totals.total_calls} foot={`Avg duration ${fmtDuration(data.totals.avg_call_duration_s)}`} tint={["#eef0ff", "#4338ca"]} />
            <Kpi icon={CheckCircle2} label="AI resolution rate" value={`${data.totals.resolution_rate}%`} foot={`${data.totals.ai_resolved} resolved by AI`} tint={["#e8f7ee", "#15803d"]} />
            <Kpi icon={AlertOctagon} label="Escalation rate" value={`${data.totals.escalation_rate}%`} foot={`${data.totals.escalated} sent to human agents`} tint={["#fff5e0", "#b45309"]} />
            <Kpi icon={Smile} label="Customer satisfaction" value={data.totals.satisfaction_rate == null ? "—" : `${data.totals.satisfaction_rate}%`} foot="Said their issue was resolved" tint={["#f3efff", "#6d28d9"]} />
          </div>

          <div className="card">
            <div className="card-h"><div><h3>Call volume & outcomes</h3><div className="sub">Daily calls, AI-resolved and escalated</div></div></div>
            <div className="card-b"><VolumeTrend data={data.trend} height={280} /></div>
          </div>

          <div className="g-1-1 mt">
            <div className="card">
              <div className="card-h"><div><h3><Timer size={15} style={{ verticalAlign: -2 }} /> Average response time</h3><div className="sub">Overall {fmtMs(data.totals.avg_response_ms)} · target under 5 s</div></div></div>
              <div className="card-b"><ResponseTimeTrend data={data.trend} /></div>
            </div>
            <div className="card">
              <div className="card-h"><div><h3>Query categories</h3><div className="sub">Customer messages by topic</div></div></div>
              <div className="card-b">{data.categories.length ? <BarList items={data.categories.map((c) => ({ label: c.name, value: c.count }))} /> : <p className="muted small">No categorised queries.</p>}</div>
            </div>
          </div>

          <div className="g-3 mt">
            <div className="card">
              <div className="card-h"><div><h3>How answers were produced</h3><div className="sub">Assistant replies by decision path</div></div></div>
              <div className="card-b"><BarList items={data.sources.sort((a, b) => b.count - a.count).map((s) => ({ label: SOURCE_LABEL[s.source] || s.source, value: s.count }))} /></div>
            </div>
            <div className="card">
              <div className="card-h"><div><h3>Customer sentiment</h3><div className="sub">Detected per customer message</div></div></div>
              <div className="card-b"><BarList items={["positive", "neutral", "negative", "angry"].map((l) => ({ label: SENT_LABEL[l], value: data.sentiment.find((s) => s.label === l)?.count || 0 }))} /></div>
            </div>
            <div className="card">
              <div className="card-h"><div><h3>Escalation reasons</h3><div className="sub">Why calls went to humans</div></div></div>
              <div className="card-b">{data.escalation_reasons.length ? <BarList color="#f47230" items={data.escalation_reasons.map((r) => ({ label: r.reason, value: r.count }))} /> : <p className="muted small">No escalations in this period.</p>}</div>
            </div>
          </div>

          <div className="g-1-1 mt">
            <div className="card">
              <div className="card-h"><div><h3>Top unanswered questions</h3><div className="sub">Add these to the knowledge base to raise the resolution rate</div></div></div>
              <div className="card-b">
                {data.top_unanswered.length === 0 ? <p className="muted small" style={{ margin: 0 }}>Every question was matched. 🎉</p> : (
                  <table className="table"><thead><tr><th>Question (PII redacted)</th><th style={{ width: 80 }}>Times</th></tr></thead>
                    <tbody>{data.top_unanswered.map((u) => <tr key={u.query}><td>{u.query}</td><td>{u.count}</td></tr>)}</tbody></table>
                )}
              </div>
            </div>
            <div className="card">
              <div className="card-h"><div><h3>Most used answers</h3><div className="sub">Knowledge entries served most often (all time)</div></div></div>
              <div className="card-b">
                {data.top_kb_entries.length === 0 ? <p className="muted small" style={{ margin: 0 }}>No entries used yet.</p> : (
                  <table className="table"><thead><tr><th>Entry</th><th style={{ width: 80 }}>Uses</th></tr></thead>
                    <tbody>{data.top_kb_entries.map((e) => <tr key={e.id}><td><div>{e.question}</div><div className="small muted">{e.category}</div></td><td>{e.usage_count}</td></tr>)}</tbody></table>
                )}
              </div>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: 14 }}><Clock size={12} style={{ verticalAlign: -2 }} /> Analytics show aggregated data only; personal details are redacted.</p>
        </div>
      )}
    </div>
  );
}
