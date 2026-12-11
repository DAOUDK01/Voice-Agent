import { Badge } from "./ui";
import { fmtMs, fmtTime, humanize } from "../format";

/** Annotated conversation transcript used in the admin Calls & Tickets views. */
export default function Transcript({ messages }) {
  if (!messages?.length) return <p className="muted small">No messages in this conversation.</p>;
  return (
    <div className="transcript">
      {messages.map((m) => (
        <div key={m.id} className={`bubble-row ${m.role}`}>
          <div style={{ maxWidth: "88%" }}>
            <div className="bubble" style={{ maxWidth: "100%" }}>{m.text}</div>
            <div className="bubble-meta">
              <span className="muted">{m.role === "user" ? "Customer" : "Assistant"} · {fmtTime(m.created_at)}</span>
              {m.role === "user" && m.intent && <span className="badge blue">{humanize(m.intent)}</span>}
              {m.role === "user" && m.sentiment_label && <Badge value={m.sentiment_label} dot={false} />}
              {m.role === "user" && m.input_mode && <span className="badge">{m.input_mode === "voice" ? "🎙 voice" : "⌨ text"}</span>}
              {m.role === "assistant" && m.source && <Badge value={m.source} dot={false} />}
              {m.role === "assistant" && m.confidence != null && m.source !== "smalltalk" && <span className="badge">conf {Number(m.confidence).toFixed(2)}</span>}
              {m.role === "assistant" && m.response_ms != null && m.response_ms > 0 && <span className="badge">{fmtMs(m.response_ms)}</span>}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
