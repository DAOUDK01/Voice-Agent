import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PhoneCall, Search, Ticket } from "lucide-react";
import { api, qs } from "../../api";
import Transcript from "../../components/Transcript";
import { Badge, Drawer, Empty, ErrorState, Loading, useAsync } from "../../components/ui";
import { callDuration, fmtDateTime, fmtDuration, fmtMs, humanize } from "../../format";

const outcome = (s) => (s.status === "active" ? "active" : s.escalated ? "escalated" : s.resolved ? "resolved" : "ended");

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

export default function Calls() {
  const [filters, setFilters] = useState({ search: "", status: "", date_from: "", date_to: "" });
  const search = useDebounced(filters.search);
  const { data, loading, error, reload } = useAsync(
    () => api(`/api/admin/conversations${qs({ ...filters, search })}`),
    [search, filters.status, filters.date_from, filters.date_to]
  );
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);

  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    api(`/api/admin/conversations/${selected}`).then(setDetail).catch(() => setDetail({ error: true }));
  }, [selected]);

  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const hasFilters = filters.search || filters.status || filters.date_from || filters.date_to;

  return (
    <div className="page">
      <div className="page-h">
        <div><h1>Voice Calls</h1><p>Review every support conversation, its transcript and how the AI handled it.</p></div>
      </div>
      <div className="card">
        <div className="toolbar">
          <div className="input-icon"><Search size={16} /><input className="input" placeholder="Search transcripts or session ID…" value={filters.search} onChange={set("search")} aria-label="Search calls" /></div>
          <select className="select" value={filters.status} onChange={set("status")} aria-label="Filter by outcome">
            <option value="">All outcomes</option>
            <option value="resolved">AI resolved</option>
            <option value="escalated">Escalated</option>
            <option value="ended">Ended</option>
            <option value="active">Active</option>
          </select>
          <input type="date" className="input" style={{ width: 150 }} value={filters.date_from} onChange={set("date_from")} aria-label="From date" />
          <span className="muted small">to</span>
          <input type="date" className="input" style={{ width: 150 }} value={filters.date_to} onChange={set("date_to")} aria-label="To date" />
          {hasFilters && <button className="btn ghost sm" onClick={() => setFilters({ search: "", status: "", date_from: "", date_to: "" })}>Clear</button>}
          <span className="spacer" />
          {data && <span className="muted small">{data.sessions.length} call{data.sessions.length === 1 ? "" : "s"}</span>}
        </div>
        {error ? <div style={{ padding: 16 }}><ErrorState error={error} onRetry={reload} /></div> : loading && !data ? <Loading /> : data.sessions.length === 0 ? (
          <Empty icon={PhoneCall} title={hasFilters ? "No calls match your filters" : "No calls yet"}>
            {hasFilters ? "Try a different search or date range." : <>Calls appear here after customers use the <a href="/" target="_blank" rel="noreferrer">voice assistant</a>.</>}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Started</th><th>First query</th><th>Topic</th><th>Channel</th><th>Messages</th><th>Avg response</th><th>Outcome</th></tr></thead>
              <tbody>
                {data.sessions.map((s) => (
                  <tr key={s.id} className={`clickable ${selected === s.id ? "selected" : ""}`} onClick={() => setSelected(s.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSelected(s.id)}>
                    <td style={{ whiteSpace: "nowrap" }}>{fmtDateTime(s.started_at)}</td>
                    <td style={{ maxWidth: 300 }} className="truncate">{s.first_query || <span className="muted">—</span>}</td>
                    <td>{humanize(s.primary_intent)}</td>
                    <td>{s.channel === "voice" ? "🎙 Voice" : "⌨ Text"}</td>
                    <td>{s.user_messages}</td>
                    <td>{fmtMs(s.avg_response_ms)}</td>
                    <td><Badge value={outcome(s)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selected && (
        <Drawer title="Call details" subtitle={<span className="mono">{selected}</span>} onClose={() => setSelected(null)}>
          {!detail ? <Loading /> : detail.error ? <ErrorState error="Could not load this conversation." /> : (
            <>
              <dl className="kv">
                <dt>Outcome</dt><dd><Badge value={outcome(detail.session)} /></dd>
                <dt>Started</dt><dd>{fmtDateTime(detail.session.started_at)}</dd>
                <dt>Duration</dt><dd>{fmtDuration(callDuration(detail.session.started_at, detail.session.ended_at))}</dd>
                <dt>Channel</dt><dd>{humanize(detail.session.channel)}</dd>
                <dt>Main topic</dt><dd>{humanize(detail.session.primary_intent)}</dd>
                <dt>Customer feedback</dt><dd>{detail.session.feedback ? humanize(detail.session.feedback) : <span className="muted">Not given</span>}</dd>
                <dt>Summary</dt><dd>{detail.session.summary || <span className="muted">Available when the call ends</span>}</dd>
                {detail.ticket && (<><dt>Ticket</dt><dd><Link to={`/admin/tickets?open=${detail.ticket.id}`} className="row" style={{ gap: 6 }}><Ticket size={14} />{detail.ticket.reference}</Link></dd></>)}
              </dl>
              <div className="section-title">Transcript</div>
              <Transcript messages={detail.messages} />
            </>
          )}
        </Drawer>
      )}
    </div>
  );
}
