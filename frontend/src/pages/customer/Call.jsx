import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Bot, CheckCircle2, Headphones, Keyboard, Mic, MicOff, PhoneCall, PhoneOff, RefreshCw, Send, Star, Volume2, VolumeX, X } from "lucide-react";
import useVoiceCall from "../../voice/useVoiceCall";
import VoiceOrb from "../../voice/VoiceOrb";
import { Alert, Badge, Button, Card, Modal, Segmented, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { hasUrdu, rupees, time } from "../../lib/format";

const STATUS_TEXT = {
  idle: "Ready", connecting: "Connecting…", listening: "Listening…", processing: "Thinking…", speaking: "Speaking…",
  interrupted: "Interrupted", paused: "Microphone paused", reconnecting: "Reconnecting…", ended: "Call ended", error: "Something went wrong",
};

// Words fade in one by one: new words of a live caption animate as they arrive (stable keys keep
// earlier words still); a fresh reply is revealed with a short stagger.
function Words({ text, stagger = 0 }) {
  let n = 0;
  return text.split(/(\s+)/).filter(Boolean).map((w, i) => (/^\s+$/.test(w) ? w : (
    <span key={i} className="cap-word" style={stagger ? { animationDelay: `${Math.min(n++ * stagger, 2400)}ms` } : undefined}>{w}</span>
  )));
}

function LiveCaption({ call, lastAi, textOpen, started }) {
  const live = call.hearing || (!!call.interim && ["listening", "processing"].includes(call.status));
  if (live) {
    const transcribing = call.status === "processing";
    const urdu = hasUrdu(call.interim);
    return (
      <div className="caption-box" data-testid="live-caption">
        <span className={`caption-label ${transcribing ? "transcribing" : ""}`}>
          {transcribing ? "Transcribing your words…" : <><span className="eq" aria-hidden><i /><i /><i /><i /><i /></span> You're speaking</>}
        </span>
        <div className={`caption-text ${urdu ? "urdu" : ""}`} dir="auto" lang={urdu ? "ur" : undefined}>
          {call.interim ? <Words text={call.interim} /> : <span className="typing-dots muted" aria-label="Listening"><i /><i /><i /></span>}
          {call.hearing && <span className="cap-caret" aria-hidden />}
        </div>
      </div>
    );
  }
  if (!started) return <span className="muted">Your microphone turns on only after you start the call.</span>;
  if (call.status === "processing") return <span className="caption-label transcribing">Thinking…</span>;
  if (call.status === "listening" && !textOpen) return <span className="muted small">Listening — speak whenever you're ready.</span>;
  if (lastAi && !textOpen) {
    return <span key={lastAi.id} className={hasUrdu(lastAi.text) ? "urdu" : ""}>{lastAi.fresh ? <Words text={lastAi.text} stagger={45} /> : lastAi.text}</span>;
  }
  return null;
}

function Bubble({ m }) {
  const urdu = hasUrdu(m.text);
  const who = m.sender === "customer" ? "You" : m.sender === "ai" ? "AI assistant" : m.sender === "agent" ? `${m.sender_name || "Agent"} · Support agent` : "";
  return (
    <div className={`bubble ${m.sender} ${urdu ? "urdu-text" : ""}`} dir="auto" lang={urdu ? "ur" : undefined} style={m.pending ? { opacity: 0.6 } : undefined}>
      {who && (
        <div className="bubble-meta">
          {m.sender === "ai" && <Bot size={12} aria-hidden />}{m.sender === "agent" && <Headphones size={12} aria-hidden />}
          {who}{m.input_mode === "voice" && m.sender === "customer" ? " · voice" : ""}{m.created_at ? ` · ${time(m.created_at)}` : m.pending ? " · sending…" : ""}
        </div>
      )}
      {m.fresh ? <Words text={m.text} stagger={m.sender === "customer" ? 30 : 40} /> : m.text}
    </div>
  );
}

function Feedback({ conversationId }) {
  const [rating, setRating] = useState(0);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const submit = async (n) => {
    setRating(n);
    setBusy(true);
    try {
      await api("/api/customer/feedback", { method: "POST", body: { conversation_id: conversationId, rating: n } });
      setSent(true);
    } catch (e) {
      if (e.code === "feedback_exists") setSent(true); else toast(e.message, "error");
    } finally { setBusy(false); }
  };
  if (sent) return <Alert tone="green" icon={CheckCircle2}>Thanks for your feedback.</Alert>;
  return (
    <div className="col" style={{ alignItems: "center", gap: 8 }}>
      <span className="small bold">How was your support experience?</span>
      <div className="row" role="radiogroup" aria-label="Rate this conversation">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} className="btn ghost icon" role="radio" aria-checked={rating === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} disabled={busy} onClick={() => submit(n)}>
            <Star size={22} fill={n <= rating ? "var(--amber)" : "none"} color="var(--amber)" />
          </button>
        ))}
      </div>
    </div>
  );
}

export default function Call() {
  const call = useVoiceCall();
  const [panel, setPanel] = useState(false);
  const [draft, setDraft] = useState("");
  const scroller = useRef(null);
  const inputRef = useRef(null);
  const started = !!call.conversation;
  const ended = call.status === "ended";
  const handover = call.conversation && call.conversation.mode !== "ai";
  const textOpen = panel || call.mode === "text" || handover;

  useEffect(() => { if (scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight; }, [call.messages.length, textOpen, call.interim, call.hearing]);
  useEffect(() => { if (textOpen && started) inputRef.current?.focus(); }, [textOpen, started]);

  const lastAi = useMemo(() => [...call.messages].reverse().find((m) => m.sender === "ai" || m.sender === "agent"), [call.messages]);
  const lastAgent = useMemo(() => [...call.messages].reverse().find((m) => m.sender === "agent"), [call.messages]);
  const quote = call.lastTurn?.quote && call.conversation?.pending_confirmation ? call.lastTurn.quote : null;
  // Hide the popup once answered; a new quote (new token) shows it again.
  const [quoteDismissed, setQuoteDismissed] = useState(false);
  useEffect(() => { setQuoteDismissed(false); }, [quote?.token]);
  const ticket = call.conversation?.ticket;
  // A complaint was just created or updated in this call: show its tracking-ID popup right away.
  useEffect(() => { if (ticket?.id) window.dispatchEvent(new Event("ticket-alerts:check")); }, [ticket?.id, ticket?.status]);

  const submit = (e) => {
    e?.preventDefault();
    if (call.sendText(draft)) setDraft("");
  };

  const statusLine = handover
    ? (call.conversation.mode === "human" ? "Connected to a support agent" : "Waiting for a support agent")
    : STATUS_TEXT[call.status] + (call.status === "listening" && call.caps?.stt !== "server" ? "" : "");

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>Voice support</h2>
          <p>Talk to the AI assistant in English or Urdu. You can switch to typing at any time.</p>
        </div>
        {!started && (
          <Segmented label="Call language" value={call.language} onChange={call.setLanguage}
            options={[{ value: "en", label: "English" }, { value: "ur", label: "اردو" }, { value: "roman_ur", label: "Roman Urdu" }]} />
        )}
      </div>

      {call.error && <div style={{ marginBottom: 14 }}><Alert tone="amber">{call.error}</Alert></div>}
      {call.notice && (
        <div style={{ marginBottom: 14 }}>
          <Alert tone="blue">
            <div className="row between wrap">
              <span>{call.notice}</span>
              <span className="row">
                {call.hasRetry() && <Button size="sm" icon={RefreshCw} onClick={() => { call.clearNotice(); call.retryLast(); }}>Retry</Button>}
                <button className="btn ghost icon sm" aria-label="Dismiss message" onClick={call.clearNotice}><X size={14} /></button>
              </span>
            </div>
          </Alert>
        </div>
      )}

      <div className={`call ${textOpen && started ? "" : "text-hidden"}`}>
        <section className="card call-stage" aria-label="Voice call">
          <div className="row between" style={{ width: "100%" }}>
            <span className="row small muted">
              {started && !ended && <span className="dot green" aria-hidden />}
              {started ? (ended ? "Call ended" : "In call") : "Not connected"}
              {ticket && <Link to={`/app/complaints/${ticket.id}`}><Badge tone="red">Ticket {ticket.reference}</Badge></Link>}
            </span>
            {started && !ended && !handover && (
              <Segmented label="Speaking language" value={call.language} onChange={call.setLanguage}
                options={[{ value: "en", label: "EN" }, { value: "ur", label: "اردو" }]} />
            )}
          </div>

          <div className="call-status" aria-live="polite">{started ? statusLine : "Start a call to talk with our AI assistant"}</div>

          <VoiceOrb
            status={started ? call.status : "idle"}
            level={call.level}
            onClick={!started ? () => call.start() : call.status === "speaking" ? call.interrupt : undefined}
            label={!started ? "Start voice call" : call.status === "speaking" ? "Interrupt the assistant" : STATUS_TEXT[call.status]}
          />

          <div className="live-caption" aria-live="polite" dir="auto" lang={hasUrdu(call.interim || lastAi?.text) ? "ur" : undefined}>
            <LiveCaption call={call} lastAi={lastAi} textOpen={textOpen} started={started} />
          </div>

          {/* Payments are authorised ONLY here: the popup sends the exact quote's token. A spoken or typed
              "yes" is never accepted as payment confirmation. */}
          <Modal open={!!quote && !ended && !handover && !quoteDismissed} title="Confirm package activation"
            labelledBy="quote-title" onClose={() => { setQuoteDismissed(true); call.sendText("no"); }}
            footer={<>
              <Button onClick={() => { setQuoteDismissed(true); call.sendText("no"); }}>Cancel</Button>
              <Button variant="primary" onClick={() => { setQuoteDismissed(true); call.confirmQuote(quote.token); }}>
                Confirm & pay {quote && rupees(quote.price_paisa)}
              </Button>
            </>}>
            {quote && (
              <div role="region" aria-label="Confirmation required">
                <div className="row between wrap" style={{ gap: 12 }}>
                  <div>
                    <div className="bold" style={{ fontSize: 17 }}>{quote.package?.name}</div>
                    <div className="small muted">{quote.package?.benefits} · {quote.package?.validity_display}</div>
                  </div>
                  <div className="bold num" style={{ fontSize: 24 }}>{rupees(quote.price_paisa)}</div>
                </div>
                {quote.balance_after_display && (
                  <p className="small" style={{ marginTop: 12 }}>Balance after activation: <span className="bold num">{quote.balance_after_display}</span></p>
                )}
                <p className="tiny muted" style={{ marginTop: 8 }}>
                  Nothing is charged unless you press Confirm. Saying “yes” does not activate a package. Sandbox service; synthetic balance.
                </p>
              </div>
            )}
          </Modal>

          {handover && !ended && (
            <Alert tone={call.conversation.mode === "human" ? "green" : "amber"} icon={Headphones}>
              {call.conversation.mode === "human"
                ? "A support agent is now handling your conversation. The AI assistant is paused. Chat with the agent in the panel."
                : "Your conversation has been handed to our support team. The AI assistant is paused while you wait. Keep this page open or follow up from Complaints."}
            </Alert>
          )}

          {handover && lastAgent && (
            <div key={lastAgent.id} className="support-msg" role="status" aria-live="polite" data-testid="support-message">
              <div className="support-msg-head">
                <span className="support-avatar" aria-hidden><Headphones size={16} /></span>
                <span className="grow"><span className="bold">{lastAgent.sender_name || "Agent"}</span> <span className="muted">· Customer support</span></span>
                <span className="tiny muted">{lastAgent.created_at ? time(lastAgent.created_at) : ""}</span>
              </div>
              <div className={`support-msg-text ${hasUrdu(lastAgent.text) ? "urdu-text" : ""}`} dir="auto" lang={hasUrdu(lastAgent.text) ? "ur" : undefined}>
                {lastAgent.fresh ? <Words text={lastAgent.text} stagger={35} /> : lastAgent.text}
              </div>
              <div className="tiny muted">Reply in the chat panel{call.speakerMuted ? "" : " · read aloud"}.</div>
            </div>
          )}

          {!started ? (
            <div className="col" style={{ alignItems: "center" }}>
              <Button variant="primary" size="lg" icon={PhoneCall} onClick={() => call.start()} loading={call.status === "connecting"}>Start voice call</Button>
              <button className="btn ghost sm" onClick={() => call.start({ textOnly: true })}><Keyboard size={15} /> Start with typing instead</button>
            </div>
          ) : ended ? (
            <div className="col" style={{ alignItems: "center" }}>
              <Feedback conversationId={call.conversation.id} />
              <Button variant="primary" icon={PhoneCall} onClick={() => call.start()}>Start a new call</Button>
            </div>
          ) : (
            <div className="call-controls">
              <div className="ctrl-col">
                {call.mode === "voice" && !handover ? (
                  <button className="ctrl" aria-pressed={call.status === "paused"} onClick={call.status === "paused" ? call.unpauseMic : call.pauseMic}
                    aria-label={call.status === "paused" ? "Resume microphone" : "Pause microphone"}>
                    {call.status === "paused" ? <MicOff size={22} /> : <Mic size={22} />}
                  </button>
                ) : (
                  <button className="ctrl" onClick={call.resumeVoice} disabled={handover} aria-label="Turn on voice input">
                    <MicOff size={22} />
                  </button>
                )}
                <span className="ctrl-label">{call.mode === "voice" && !handover ? (call.status === "paused" ? "Mic off" : "Mic on") : "Use voice"}</span>
              </div>
              <div className="ctrl-col">
                <button className="ctrl" aria-pressed={textOpen} onClick={() => (textOpen && call.mode === "voice" ? setPanel(false) : setPanel(true))}
                  aria-label={textOpen ? "Hide text chat" : "Show text chat"} disabled={handover}>
                  <Keyboard size={22} />
                </button>
                <span className="ctrl-label">Text</span>
              </div>
              <div className="ctrl-col">
                <button className="ctrl end" onClick={call.end} aria-label="End call"><PhoneOff size={24} /></button>
                <span className="ctrl-label">End</span>
              </div>
              <div className="ctrl-col">
                <button className="ctrl" aria-pressed={call.speakerMuted} onClick={call.toggleMute}
                  aria-label={call.speakerMuted ? "Unmute assistant voice" : "Mute assistant voice"}>
                  {call.speakerMuted ? <VolumeX size={22} /> : <Volume2 size={22} />}
                </button>
                <span className="ctrl-label">{call.speakerMuted ? "Voice muted" : "Speaker"}</span>
              </div>
            </div>
          )}
          {started && !ended && call.mode === "voice" && !handover && (
            <p className="tiny muted" style={{ textAlign: "center", maxWidth: 520 }}>
              Speak naturally and pause when you're done. Tap the orb while the assistant is speaking to interrupt.
              {call.caps && ` Speech recognition: ${call.caps.stt === "server" ? "server (Whisper)" : "your browser"}.`}
            </p>
          )}
        </section>

        {textOpen && started && (
          <section className="card" aria-label="Conversation transcript" style={{ display: "flex", flexDirection: "column" }}>
            <div className="card-head">
              <h3>{handover ? "Live chat with support" : "Conversation"}</h3>
              <div className="row">
                {call.mode === "text" && !handover && (
                  <label className="row small" style={{ gap: 6, cursor: "pointer" }}>
                    <input type="checkbox" checked={call.readAloudInText} onChange={(e) => call.setReadAloudInText(e.target.checked)} />
                    Read replies aloud
                  </label>
                )}
                {call.mode === "voice" && !handover && <button className="btn ghost icon sm" aria-label="Close text chat" onClick={() => setPanel(false)}><X size={16} /></button>}
              </div>
            </div>
            <div className="transcript" ref={scroller} aria-live="polite">
              {call.messages.map((m) => <Bubble key={m.pending ? m.client_msg_id : m.id} m={m} />)}
              {(call.hearing || (call.interim && ["listening", "processing"].includes(call.status))) && (
                <div className={`bubble live ${hasUrdu(call.interim) ? "urdu-text" : ""}`} dir="auto" aria-label="Live transcription of what you are saying">
                  <div className="bubble-meta"><span className="eq" aria-hidden style={{ height: 10 }}><i /><i /><i /><i /><i /></span> {call.status === "processing" ? "Transcribing…" : "You · live"}</div>
                  {call.interim ? <Words text={call.interim} /> : <span className="typing-dots muted"><i /><i /><i /></span>}
                  {call.hearing && <span className="cap-caret" aria-hidden />}
                </div>
              )}
              {call.status === "processing" && !call.interim && <div className="bubble ai" aria-label="Assistant is typing"><span className="typing-dots muted"><i /><i /><i /></span></div>}
            </div>
            {!ended && (
              <form className="composer" onSubmit={submit}>
                <label htmlFor="call-input" className="sr-only">Type a message</label>
                <input id="call-input" ref={inputRef} className="input" dir="auto" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={1000}
                  placeholder={handover ? "Message the support agent…" : "Type your message…"} autoComplete="off" />
                <Button variant="primary" type="submit" icon={Send} disabled={!draft.trim()} aria-label="Send message">{call.queued > 0 ? "Queued" : ""}</Button>
              </form>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
