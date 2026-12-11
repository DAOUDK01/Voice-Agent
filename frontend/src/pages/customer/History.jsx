import { useState } from "react";
import { History as HistoryIcon } from "lucide-react";
import { useResource } from "../../lib/hooks";
import { Badge, Card, EmptyState, ErrorState, Modal, Skeleton } from "../../components/ui";
import { dateTime, hasUrdu, time, titleCase } from "../../lib/format";

function Detail({ id, onClose }) {
  const { data, error, loading } = useResource(`/api/customer/conversations/${id}`);
  return (
    <Modal open wide title="Conversation" onClose={onClose}>
      {error ? <p>{error.message}</p> : loading ? <Skeleton h={200} /> : (
        <div className="col">
          {data.summary && <p className="small muted">{data.summary}</p>}
          <div className="transcript" style={{ maxHeight: 460 }}>
            {data.messages.map((m) => (
              <div key={m.id} className={`bubble ${m.sender} ${hasUrdu(m.text) ? "urdu-text" : ""}`} dir="auto">
                {m.sender !== "system" && <div className="bubble-meta">{m.sender === "customer" ? "You" : m.sender === "ai" ? "AI assistant" : "Support agent"} · {time(m.created_at)}</div>}
                {m.text}
              </div>
            ))}
          </div>
        </div>
      )}
    </Modal>
  );
}

export default function History() {
  const { data, error, loading, reload } = useResource("/api/customer/conversations");
  const [open, setOpen] = useState(null);
  return (
    <div>
      <div className="page-head"><div><h2>Conversation history</h2><p>Your past voice and text conversations with support.</p></div></div>
      <Card>
        {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <div className="card-body"><Skeleton h={200} /></div> :
          data.items.length === 0 ? <EmptyState icon={HistoryIcon} title="No conversations yet">Start a voice call to talk to the assistant.</EmptyState> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Started</th><th>Channel</th><th>First message</th><th>Topic</th><th>Status</th></tr></thead>
                <tbody>
                  {data.items.map((c) => (
                    <tr key={c.id} className="clickable" tabIndex={0} onClick={() => setOpen(c.id)} onKeyDown={(e) => e.key === "Enter" && setOpen(c.id)}>
                      <td className="small">{dateTime(c.started_at)}</td>
                      <td><Badge>{c.channel}</Badge></td>
                      <td className="ellipsis" style={{ maxWidth: 320 }} dir="auto">{c.first_message || <span className="muted">No messages</span>}</td>
                      <td className="small">{c.primary_intent ? titleCase(c.primary_intent) : "–"}</td>
                      <td>{c.escalated ? <Badge tone="amber">Escalated</Badge> : c.status === "ended" ? <Badge>Ended</Badge> : <Badge tone="green">Active</Badge>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
      {open && <Detail id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
