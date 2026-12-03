import { Link } from "react-router-dom";
import { AlertOctagon, ArrowRight, Bot, CheckCircle2, Cpu, Database, Mic, PhoneCall, Timer, Volume2 } from "lucide-react";
import { api } from "../../api";
import { BarList, VolumeTrend } from "../../components/charts";
import { Badge, Empty, ErrorState, Loading, useAsync } from "../../components/ui";
import { fmtMs, humanize, relTime } from "../../format";

export function Kpi({ icon: Icon, label, value, foot, tint }) {
  return (
    <div className="card kpi">
      <div className="label"><span className="ico" style={{ background: tint[0], color: tint[1] }}><Icon size={16} /></span>{label}</div>
      <div className="value">{value}</div>
      <div className="foot">{foot}</div>
    </div>
  );
}

export default function Dashboard() {
  const { data, loading, error, reload } = useAsync(() => api("/api/admin/dashboard"), []);
  if (loading && !data) return <div className="page"><Loading /></div>;
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>;
  const t = data.totals;

  return (
    <div className="page">
      <div className="page-h">
        <div>
          <h1>Dashboard</h1>
          <p>Support performance for the last 7 days.</p>
        </div>
        <button className="btn" onClick={reload}>Refresh</button>
      </div>

      <div className="kpis">
        <Kpi icon={PhoneCall} label="Total calls" value={t.total_calls} foot={`${t.active_calls} active right now`} tint={["#eef0ff", "#4338ca"]} />
        <Kpi icon={CheckCircle2} label="AI-resolved" value={`${t.resolution_rate}%`} foot={`${t.ai_resolved} calls resolved without a human`} tint={["#e8f7ee", "#15803d"]} />
        <Kpi icon={Timer} label="Avg response time" value={fmtMs(t.avg_response_ms)} foot="Query received → answer ready" tint={["#e3f6fa", "#0e7490"]} />
        <Kpi icon={AlertOctagon} label="Open tickets" value={t.open_tickets} foot={`${t.high_priority_tickets} high / urgent priority`} tint={["#fff5e0", "#b45309"]} />
      </div>

      <div className="g-2-1">
        <div className="card">
          <div className="card-h"><div><h3>Weekly call volume</h3><div className="sub">Calls handled per day, with outcome</div></div></div>
          <div className="card-b">{data.has_data ? <VolumeTrend data={data.trend} /> : <Empty title="No calls yet">Calls will appear here once customers start using the voice assistant.</Empty>}</div>
        </div>
        <div className="card">
          <div className="card-h"><div><h3>Query categories</h3><div className="sub">What customers ask about</div></div></div>
          <div className="card-b">
            {data.categories.length ? <BarList items={data.categories.slice(0, 6).map((c) => ({ label: c.name, value: c.count }))} /> : <Empty title="No queries yet">Categories appear after the first conversations.</Empty>}
          </div>
        </div>
      </div>

      <div className="g-2-1 mt">
        <div className="card">
          <div className="card-h"><h3>Recent calls</h3><Link to="/admin/calls" className="small row" style={{ gap: 4 }}>View all <ArrowRight size={14} /></Link></div>
          <div className="card-b" style={{ padding: 0, marginTop: 12 }}>
            {data.recent_calls.length === 0 ? <Empty title="No calls yet" /> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>First query</th><th>Topic</th><th>Outcome</th><th>When</th></tr></thead>
                  <tbody>
                    {data.recent_calls.map((s) => (
                      <tr key={s.id}>
                        <td style={{ maxWidth: 280 }} className="truncate">{s.first_query || <span className="muted">No query</span>}</td>
                        <td>{humanize(s.primary_intent)}</td>
                        <td><Badge value={s.status === "active" ? "active" : s.escalated ? "escalated" : s.resolved ? "resolved" : "ended"} /></td>
                        <td className="muted">{relTime(s.started_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-h"><h3>Latest escalations</h3><Link to="/admin/tickets" className="small row" style={{ gap: 4 }}>Tickets <ArrowRight size={14} /></Link></div>
            <div className="card-b stack" style={{ gap: 10 }}>
              {data.recent_tickets.length === 0 ? <p className="muted small" style={{ margin: 0 }}>No escalated tickets. 🎉</p> : data.recent_tickets.map((tk) => (
                <div key={tk.id} className="row" style={{ alignItems: "flex-start" }}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="truncate" style={{ fontWeight: 500 }}>{tk.subject}</div>
                    <div className="small muted">{tk.reference} · {relTime(tk.created_at)}</div>
                  </div>
                  <Badge value={tk.priority} />
                </div>
              ))}
            </div>
          </div>
          <div className="card">
            <div className="card-h"><h3>System status</h3></div>
            <div className="card-b stack" style={{ gap: 10 }}>
              {[
                [Mic, "Speech-to-text", data.system.stt === "browser" ? "Browser recognition" : "OpenAI Whisper"],
                [Bot, "Response engine", data.system.llm === "openai" ? "GPT + knowledge base (RAG)" : "Knowledge base composer"],
                [Volume2, "Text-to-speech", { browser: "Browser voice", elevenlabs: "ElevenLabs", openai: "OpenAI TTS" }[data.system.tts]],
                [Database, "Vector index", `${data.system.vector_index.entries_indexed} entries · ${data.system.vector_index.backend === "openai" ? "OpenAI embeddings" : "local TF-IDF"}`],
              ].map(([Icon, k, v]) => (
                <div key={k} className="row small">
                  <Icon size={15} className="muted" /><span className="muted" style={{ width: 120 }}>{k}</span>
                  <span style={{ fontWeight: 500 }}>{v}</span>
                  <span className="spacer" /><span className="badge green" title="Operational"><span className="dot" />OK</span>
                </div>
              ))}
              <p className="small muted" style={{ margin: 0 }}><Cpu size={12} style={{ verticalAlign: -2 }} /> Add API keys in <span className="mono">backend/.env</span> to enable cloud AI providers.</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
