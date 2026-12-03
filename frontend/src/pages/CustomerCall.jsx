import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, Bot, CheckCircle2, Clock, Headphones, Info, Keyboard, LifeBuoy, Mic, MicOff, MessageSquareText,
  Phone, PhoneOff, RotateCcw, Send, ShieldCheck, Sparkles, ThumbsDown, ThumbsUp, Ticket, Volume2, VolumeX, Zap,
} from "lucide-react";
import { api } from "../api";
import { fmtTime } from "../format";
import { micErrorMessage, useVoiceEngine, voiceSupport } from "../voice/useVoiceEngine";

const STATUS = {
  idle: "Ready",
  connecting: "Connecting…",
  listening: "Listening…",
  processing: "Processing…",
  responding: "Speaking…",
  muted: "Microphone muted",
  text: "Text mode",
  ended: "Call ended",
};

function useTimer(running, startedAt) {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(id);
  }, [running]);
  if (!startedAt) return "00:00";
  const s = Math.max(0, Math.floor(((startedAt.end || Date.now()) - startedAt.start) / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

export default function CustomerCall() {
  const [config, setConfig] = useState(null);
  const [phase, setPhase] = useState("idle");
  const [session, setSession] = useState(null);
  const [messages, setMessages] = useState([]);
  const [ticket, setTicket] = useState(null);
  const [notice, setNotice] = useState(null); // {kind, text}
  const [voiceMode, setVoiceMode] = useState(true);
  const [micMuted, setMicMuted] = useState(false);
  const [speakerOn, setSpeakerOn] = useState(true);
  const [showTranscript, setShowTranscript] = useState(true);
  const [draft, setDraft] = useState("");
  const [ended, setEnded] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [times, setTimes] = useState(null);

  const activeRef = useRef(false);
  const genRef = useRef(0);
  const sessionRef = useRef(null);
  const speakerRef = useRef(true);
  const micMutedRef = useRef(false);
  const voiceModeRef = useRef(true);
  const scrollRef = useRef(null);
  const handleInputRef = useRef(() => {});

  useEffect(() => {
    api("/api/public/config").then(setConfig).catch(() => setNotice({ kind: "error", text: "The support service is unreachable right now. Please try again in a moment." }));
  }, []);

  const voice = useVoiceEngine({
    serverStt: !!config?.server_stt,
    serverTts: !!config?.voice?.server_tts,
    speakingRate: config?.voice?.speaking_rate || 1,
    voiceGender: config?.voice?.voice_gender || "female",
  });
  const { listenOnce, stopListening, speak, stopSpeaking, startMic, stopMic, setMicEnabled } = voice;

  useEffect(() => { speakerRef.current = speakerOn; }, [speakerOn]);
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, phase]);

  const timer = useTimer(phase !== "idle" && phase !== "ended" && !!times, times);

  const addMessage = (m) => setMessages((prev) => [...prev, { id: `${Date.now()}-${Math.random()}`, at: new Date().toISOString(), ...m }]);

  /* ---------------------------------------------------------------- core loop */
  const idlePhase = () => (!voiceModeRef.current ? "text" : micMutedRef.current ? "muted" : "listening");

  const sayOutLoud = useCallback(async (text) => {
    if (!speakerRef.current) return;
    setPhase("responding");
    const { ok } = await speak(text);
    if (!ok) setNotice({ kind: "warn", text: "Voice output is unavailable on this device, so responses are shown as text in the transcript." });
  }, [speak]);

  const startListening = useCallback(() => {
    if (!activeRef.current) return;
    if (!voiceModeRef.current || micMutedRef.current) { setPhase(idlePhase()); return; }
    const gen = ++genRef.current;
    setPhase("listening");
    listenOnce()
      .then((res) => {
        if (gen !== genRef.current || !activeRef.current) return;
        if (res.type === "silence") return startListening();
        if (res.type === "text") handleInputRef.current({ text: res.text, mode: "voice" });
        if (res.type === "audio") handleInputRef.current({ blob: res.blob, mode: "voice" });
      })
      .catch((err) => {
        if (gen !== genRef.current || !activeRef.current) return;
        voiceModeRef.current = false;
        setVoiceMode(false);
        setPhase("text");
        setNotice({ kind: "error", text: micErrorMessage(err) });
      });
  }, [listenOnce]);

  const finishCall = useCallback(async (reason) => {
    if (!activeRef.current && reason !== "force") return;
    activeRef.current = false;
    genRef.current++;
    stopListening();
    stopSpeaking();
    stopMic();
    setPhase("ended");
    setTimes((t) => (t ? { ...t, end: Date.now() } : t));
    const sid = sessionRef.current?.id;
    if (!sid) return;
    try {
      const res = await api(`/api/sessions/${sid}/end`, { method: "POST" });
      setEnded(res.session);
      if (res.ticket) setTicket(res.ticket);
    } catch (e) {
      setNotice({ kind: "error", text: e.message });
    }
  }, [stopListening, stopSpeaking, stopMic]);

  const handleInput = useCallback(async ({ text, blob, mode }) => {
    const sid = sessionRef.current?.id;
    if (!sid || !activeRef.current) return;
    genRef.current++; // invalidate any pending listen
    stopListening();
    stopSpeaking();
    setPhase("processing");
    if (text) addMessage({ role: "user", text, mode });
    let res;
    try {
      if (blob) {
        const form = new FormData();
        form.append("audio", blob, `utterance.${blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm"}`);
        res = await api(`/api/sessions/${sid}/voice`, { method: "POST", form });
        if (res.transcript) addMessage({ role: "user", text: res.transcript, mode });
      } else {
        res = await api(`/api/sessions/${sid}/message`, { method: "POST", body: { text, input_mode: mode } });
      }
    } catch (e) {
      if (e.status === 409) { setNotice({ kind: "info", text: e.message }); return finishCall("force"); }
      addMessage({ role: "assistant", text: "Sorry, I'm having trouble connecting right now. Please try again.", source: "error" });
      setNotice({ kind: "error", text: e.status === 502 ? "We couldn't recognise that audio. Please try speaking again." : e.message });
      return startListening();
    }
    if (!activeRef.current) return;
    addMessage({ role: "assistant", text: res.reply, source: res.source, intent: res.intent, confidence: res.confidence, sentiment: res.sentiment_label, ms: res.response_ms });
    if (res.ticket) {
      setTicket(res.ticket);
      setNotice({ kind: "success", text: `Your issue has been escalated to our support team. Ticket ${res.ticket.reference} has been created.` });
    }
    await sayOutLoud(res.reply);
    if (!activeRef.current) return;
    if (res.action === "end") return finishCall();
    startListening();
  }, [stopListening, stopSpeaking, sayOutLoud, startListening, finishCall]);
  handleInputRef.current = handleInput;

  const startCall = async (opts = {}) => {
    setNotice(null);
    setMessages([]);
    setTicket(null);
    setEnded(null);
    setFeedback(null);
    setPhase("connecting");
    let useVoice = opts.textOnly ? false : true;
    let micError = null;
    if (useVoice) {
      if (voice.sttMode === "none") {
        useVoice = false;
        micError = "Voice recognition isn't supported in this browser (try Chrome or Edge). You can continue by typing.";
      } else {
        try {
          await startMic();
        } catch (err) {
          useVoice = false;
          micError = micErrorMessage(err);
        }
      }
    }
    voiceModeRef.current = useVoice;
    setVoiceMode(useVoice);
    micMutedRef.current = false;
    setMicMuted(false);
    try {
      const res = await api("/api/sessions", { method: "POST", body: { channel: useVoice ? "voice" : "text" } });
      sessionRef.current = res.session;
      setSession(res.session);
      activeRef.current = true;
      setTimes({ start: Date.now() });
      if (micError) setNotice({ kind: "error", text: micError });
      addMessage({ role: "assistant", text: res.greeting, source: "smalltalk" });
      await sayOutLoud(res.greeting);
      startListening();
    } catch (e) {
      stopMic();
      setPhase("idle");
      setNotice({ kind: "error", text: e.message });
    }
  };

  const toggleMic = () => {
    if (!voiceModeRef.current) return;
    const muted = !micMutedRef.current;
    micMutedRef.current = muted;
    setMicMuted(muted);
    setMicEnabled(!muted);
    if (muted) { genRef.current++; stopListening(); if (phase === "listening") setPhase("muted"); }
    else if (phase === "muted") startListening();
  };

  const toggleSpeaker = () => {
    const on = !speakerOn;
    setSpeakerOn(on);
    speakerRef.current = on;
    if (!on) stopSpeaking();
  };

  const submitDraft = (e) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || !activeRef.current || phase === "processing") return;
    setDraft("");
    handleInput({ text, mode: "text" });
  };

  const sendFeedback = async (resolved) => {
    setFeedback(resolved ? "yes" : "no");
    try { await api(`/api/sessions/${session.id}/feedback`, { method: "POST", body: { resolved } }); } catch { /* non-critical */ }
  };

  const inCall = !["idle", "ended", "connecting"].includes(phase);
  const name = config?.assistant_name || "Ava";
  const company = config?.company_name || "Support";
  const orbScale = phase === "listening" ? 1 + voice.level * 0.35 : 1;
  const bars = useMemo(() => Array.from({ length: 13 }, (_, i) => i), []);

  return (
    <div className="call-page">
      <header className="call-top">
        <div className="brand">
          <div className="brand-mark"><Headphones size={18} /></div>
          <div><b>{company} Support</b><span>AI voice assistant · 24/7</span></div>
        </div>
        <Link to="/admin"><ShieldCheck size={15} /> Admin portal</Link>
      </header>

      <main className="call-body">
        <section className="call-stage" aria-live="polite">
          {phase === "idle" || phase === "connecting" ? (
            <>
              <h1>Talk to {name}, our support assistant</h1>
              <p className="lead">Ask about orders, delivery, returns, billing or your account — and get an instant spoken answer. Complex issues are handed to a human agent.</p>
              <div className="orb-wrap">
                <div className="orb-ring pulse" /><div className="orb-ring pulse d2" />
                <div className="orb idle"><Bot size={54} strokeWidth={1.6} /></div>
              </div>
              <button className="start-btn" onClick={() => startCall()} disabled={phase === "connecting" || !config}>
                {phase === "connecting" ? <><span className="spinner" style={{ borderTopColor: "#fff" }} /> Connecting…</> : <><Phone size={20} /> Start Call</>}
              </button>
              <button className="btn ghost sm" style={{ color: "#94a3b8", marginTop: 12 }} onClick={() => startCall({ textOnly: true })} disabled={phase === "connecting" || !config}>
                <Keyboard size={15} /> Prefer typing? Start a text chat
              </button>
              <div className="feature-row">
                <span><Zap size={13} /> Instant answers</span>
                <span><Sparkles size={13} /> Natural voice</span>
                <span><LifeBuoy size={13} /> Human escalation</span>
              </div>
              <p className="small" style={{ color: "#64748b", marginTop: 18 }}>Your microphone is only used after you start the call.</p>
            </>
          ) : (
            <>
              <div className={`status-pill ${phase}`} role="status"><span className="dot" />{STATUS[phase]}</div>
              <div className="call-timer"><Clock size={12} style={{ verticalAlign: -1 }} /> {timer}</div>
              <div className="orb-wrap">
                {(phase === "listening" || phase === "responding") && <><div className="orb-ring pulse" /><div className="orb-ring pulse d2" /></>}
                <div className={`orb ${phase}`} style={{ transform: `scale(${orbScale})` }}>
                  {phase === "ended" ? <PhoneOff size={46} /> : phase === "muted" ? <MicOff size={46} /> : phase === "text" ? <Keyboard size={46} /> : phase === "listening" ? <Mic size={46} /> : <Bot size={50} strokeWidth={1.6} />}
                </div>
              </div>
              {phase === "listening" && (
                <div className="wave" aria-hidden>
                  {bars.map((i) => <span key={i} style={{ height: `${6 + voice.level * 30 * (0.5 + Math.abs(Math.sin(i * 1.7)) * 0.8)}px` }} />)}
                </div>
              )}
              <div className="interim">
                {phase === "listening" && (voice.interim ? `“${voice.interim}”` : "Go ahead, I'm listening…")}
                {phase === "processing" && "Finding the best answer…"}
                {phase === "responding" && `${name} is speaking`}
                {phase === "muted" && "Unmute to speak, or type your question."}
                {phase === "text" && "Type your question in the chat panel."}
              </div>

              {phase !== "ended" ? (
                <div className="call-controls">
                  <div className="ctrl-wrap">
                    <button className={`ctrl ${micMuted ? "off" : ""}`} onClick={toggleMic} disabled={!voiceMode} aria-label={micMuted ? "Unmute microphone" : "Mute microphone"} title={voiceMode ? "" : "Microphone unavailable"}>
                      {micMuted || !voiceMode ? <MicOff size={22} /> : <Mic size={22} />}
                    </button>
                    <span className="ctrl-label">{micMuted ? "Unmute" : "Mute"}</span>
                  </div>
                  <div className="ctrl-wrap">
                    <button className="ctrl end" onClick={() => finishCall()} aria-label="End call"><PhoneOff size={26} /></button>
                    <span className="ctrl-label">End call</span>
                  </div>
                  <div className="ctrl-wrap">
                    <button className={`ctrl ${speakerOn ? "" : "off"}`} onClick={toggleSpeaker} aria-label={speakerOn ? "Turn speaker off" : "Turn speaker on"}>
                      {speakerOn ? <Volume2 size={22} /> : <VolumeX size={22} />}
                    </button>
                    <span className="ctrl-label">{speakerOn ? "Speaker" : "Muted"}</span>
                  </div>
                </div>
              ) : null}
              {phase === "responding" && (
                <button className="btn ghost sm" style={{ color: "#c7d2fe", marginTop: 14 }} onClick={() => { stopSpeaking(); }}>Tap to interrupt</button>
              )}

              {phase === "ended" && (
                <div className="summary-card">
                  <h3>Thanks for calling {company}</h3>
                  <p className="small" style={{ color: "#94a3b8", margin: "0 0 12px" }}>{ended?.summary || "Your call has ended."}</p>
                  {ticket && <p className="small" style={{ color: "#fde68a" }}><Ticket size={13} style={{ verticalAlign: -2 }} /> Ticket <b>{ticket.reference}</b> — a human agent will follow up.</p>}
                  {!feedback ? (
                    <>
                      <p className="small" style={{ color: "#cbd5e1", margin: "12px 0 8px" }}>Was your issue resolved?</p>
                      <div className="row">
                        <button className="btn sm" onClick={() => sendFeedback(true)}><ThumbsUp size={14} /> Yes</button>
                        <button className="btn sm" onClick={() => sendFeedback(false)}><ThumbsDown size={14} /> No</button>
                      </div>
                    </>
                  ) : (
                    <p className="small" style={{ color: "#bbf7d0" }}><CheckCircle2 size={13} style={{ verticalAlign: -2 }} /> Thanks for your feedback!</p>
                  )}
                  <button className="start-btn" style={{ marginTop: 18, height: 46, fontSize: 14 }} onClick={() => startCall()}><RotateCcw size={16} /> Start a new call</button>
                </div>
              )}
            </>
          )}
          {notice && (
            <div className={`alert call-alert ${notice.kind}`} role={notice.kind === "error" ? "alert" : "status"}>
              {notice.kind === "error" ? <AlertTriangle size={16} /> : notice.kind === "success" ? <CheckCircle2 size={16} /> : <Info size={16} />}
              <span>{notice.text}</span>
            </div>
          )}
        </section>

        <aside className="call-panel" aria-label="Conversation transcript">
          <div className="call-panel-h">
            <div className="row"><MessageSquareText size={16} /><h3>Conversation</h3></div>
            <button className="btn sm ghost" onClick={() => setShowTranscript((s) => !s)} aria-pressed={showTranscript}>
              {showTranscript ? "Hide transcript" : "Show transcript"}
            </button>
          </div>
          <div className="call-panel-b" ref={scrollRef}>
            {!showTranscript ? (
              <div className="empty"><div className="ico"><MessageSquareText size={20} /></div><h4>Transcript hidden</h4><p className="small">The conversation continues by voice.</p></div>
            ) : messages.length === 0 ? (
              <div className="empty">
                <div className="ico"><MessageSquareText size={20} /></div>
                <h4>No messages yet</h4>
                <p className="small">Start a call and your conversation will appear here as text.</p>
                <div className="stack" style={{ marginTop: 16, gap: 8, textAlign: "left" }}>
                  <span className="small muted">Try asking:</span>
                  {["Where is my order?", "How long does a refund take?", "I forgot my password"].map((q) => <span key={q} className="badge blue" style={{ width: "fit-content" }}>{q}</span>)}
                </div>
              </div>
            ) : (
              <div className="transcript">
                {messages.map((m) => (
                  <div key={m.id} className={`bubble-row ${m.role}`}>
                    <div>
                      <div className="bubble">{m.text}</div>
                      <div className="bubble-time" style={{ textAlign: m.role === "user" ? "right" : "left" }}>
                        {m.role === "user" ? (m.mode === "voice" ? "🎙 You" : "⌨ You") : name} · {fmtTime(m.at)}
                      </div>
                    </div>
                  </div>
                ))}
                {phase === "processing" && <div className="bubble-row assistant"><div className="typing"><span /><span /><span /></div></div>}
                {ticket && (
                  <div className="ticket-card">
                    <b><Ticket size={14} style={{ verticalAlign: -2 }} /> Escalated to human support</b>
                    <div style={{ marginTop: 4 }}>Ticket <b>{ticket.reference}</b> · Priority {ticket.priority}. An agent will contact you soon.</div>
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="call-panel-f">
            <form className="compose" onSubmit={submitDraft}>
              <label htmlFor="compose" className="sr-only">Type a message</label>
              <input id="compose" className="input" placeholder={inCall ? "Type a message…" : "Start a call to chat"} value={draft} onChange={(e) => setDraft(e.target.value)} disabled={!inCall} maxLength={2000} autoComplete="off" />
              <button className="btn primary" type="submit" disabled={!inCall || !draft.trim() || phase === "processing"} aria-label="Send"><Send size={17} /></button>
            </form>
            {!voiceSupport.browserStt && !config?.server_stt && (
              <p className="small muted" style={{ margin: "8px 4px 0" }}>Voice input isn't supported in this browser — use Chrome or Edge for voice, or type here.</p>
            )}
          </div>
        </aside>
      </main>
    </div>
  );
}
