/**
 * Voice-first support call engine (in-browser AI voice conversation, not a phone call).
 *
 * Explicit state machine:
 *   idle -> connecting -> listening -> processing -> speaking -> listening ...
 *   + paused (mic paused / text-only), interrupted, reconnecting, ended, error
 *
 * Guarantees
 *  - Microphone is only opened after an explicit user action (start / resume voice) and is
 *    released on text-only mode, end, logout, navigation and handover. Never reopened silently.
 *  - Half duplex: capture stops while the AI is processing or speaking (no self-recording).
 *  - Every turn has a unique turn id and client message id; turns are serialised through a
 *    queue; audio for stale turns is discarded; duplicate submits are rejected by the server.
 *  - Speaker mute is independent of the microphone: it stops playback immediately, cancels
 *    pending TTS, and prevents future automatic speech; unmuting never replays old audio.
 *  - Only female voices: server voices come from a female allow-list; the browser fallback is
 *    used only when a voice is positively identified as female, otherwise text only.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, uid } from "../lib/api";

const FEMALE_VOICE = /(female|zira|aria|jenny|ava|emma|michelle|sonia|libby|maisie|neerja|uzma|gul|heera|kalpana|samantha|susan|hazel|catherine|karen|moira|tessa|victoria|google uk english female)/i;
const MALE_VOICE = /(male\b|david|mark|guy|george|james|ryan|asad|salman|ravi|daniel|fred|alex)/i;
const SR = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;
const store = {
  get: (k, d) => { try { const v = sessionStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set: (k, v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* unavailable */ } },
};

export function pickFemaleVoice(lang) {
  if (!window.speechSynthesis) return null;
  const voices = window.speechSynthesis.getVoices();
  const want = lang === "en" ? /^en/i : /^ur/i;
  return voices.find((v) => want.test(v.lang) && FEMALE_VOICE.test(v.name) && !MALE_VOICE.test(v.name)) || null;
}

export default function useVoiceCall() {
  const [status, setStatus] = useState("idle");
  const [messages, setMessages] = useState([]);
  const [conversation, setConversation] = useState(null);
  const [interim, setInterim] = useState("");
  const [hearing, setHearing] = useState(false); // customer is talking right now
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [caps, setCaps] = useState(null);
  const [language, setLanguageState] = useState(() => store.get("call.language", "en"));
  const [speakerMuted, setSpeakerMuted] = useState(() => store.get("call.speakerMuted", false));
  const [mode, setMode] = useState("voice"); // voice | text
  const [readAloudInText, setReadAloudInText] = useState(false);
  const [queued, setQueued] = useState(0);
  const [lastTurn, setLastTurn] = useState(null);

  const r = useRef({}).current; // mutable engine state
  const statusRef = useRef(status);
  const setS = useCallback((s) => { statusRef.current = s; setStatus(s); }, []);
  const mutedRef = useRef(speakerMuted);
  const modeRef = useRef(mode);
  const readAloudRef = useRef(readAloudInText);
  const langRef = useRef(language);
  useEffect(() => { mutedRef.current = speakerMuted; store.set("call.speakerMuted", speakerMuted); }, [speakerMuted]);
  useEffect(() => { modeRef.current = mode; }, [mode]);
  useEffect(() => { readAloudRef.current = readAloudInText; }, [readAloudInText]);
  useEffect(() => { langRef.current = language; store.set("call.language", language); }, [language]);

  // ------------------------------------------------------------------ messages
  const mergeMessages = useCallback((incoming) => {
    if (!incoming?.length) return;
    setMessages((prev) => {
      const byId = new Map(prev.filter((m) => !m.pending).map((m) => [m.id, m]));
      incoming.forEach((m) => byId.set(m.id, m));
      const pendings = prev.filter((m) => m.pending && !incoming.some((x) => x.client_msg_id && x.client_msg_id === m.client_msg_id));
      const list = [...byId.values()].sort((a, b) => a.id - b.id);
      r.lastId = Math.max(r.lastId || 0, ...list.map((m) => m.id));
      return [...list, ...pendings];
    });
  }, [r]);

  // ------------------------------------------------------------------ audio graph
  const ensureCtx = () => {
    if (!r.ctx || r.ctx.state === "closed") {
      const AC = window.AudioContext || window.webkitAudioContext;
      r.ctx = AC ? new AC() : null;
    }
    if (r.ctx?.state === "suspended") r.ctx.resume().catch(() => {});
    return r.ctx;
  };

  const stopPlayback = useCallback(() => {
    if (r.agentAudio) { try { r.agentAudio.pause(); } catch { /* ignore */ } r.agentAudio = null; }
    r.ttsAbort?.abort();
    r.ttsAbort = null;
    // Release the awaiting speak() call; otherwise the serialised turn queue would hang forever
    // after a mute / interrupt / barge-in during playback (handlers are removed below).
    const done = r.playDone;
    r.playDone = null;
    if (r.audio) {
      r.audio.onended = null;
      r.audio.onerror = null;
      r.audio.pause();
      try { r.audio.src = ""; } catch { /* ignore */ }
      r.audio = null;
    }
    if (r.audioUrl) { URL.revokeObjectURL(r.audioUrl); r.audioUrl = null; }
    r.playAnalyser = null;
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    r.speakingTurn = null;
    done?.();
  }, [r]);

  // ------------------------------------------------------------------ live captions
  // While the customer talks, show their words as they are spoken. Display only: the final
  // transcript always comes from the full utterance (Groq Whisper), never from these captions.
  // 1) the browser's own recogniser (Chrome/Edge) gives word-by-word captions for free;
  // 2) otherwise a snapshot of the audio so far is transcribed every ~2 s (capped, so the
  //    final transcription never runs into the provider's rate limit).
  const stopCaptions = useCallback(() => {
    const cap = r.captioner;
    r.captioner = null;
    if (!cap) return;
    cap.stopped = true;
    clearTimeout(cap.timer);
    if (cap.sr) {
      cap.sr.onresult = null; cap.sr.onerror = null; cap.sr.onend = null;
      try { cap.sr.abort(); } catch { /* ignore */ }
    }
  }, [r]);

  const startCaptions = () => {
    stopCaptions();
    setInterim("");
    const cap = { stopped: false, gotSr: false, busy: false, timer: null, sr: null, partials: 0 };
    r.captioner = cap;
    // A snapshot transcription can come back after the utterance ended; it is still shown while the
    // final transcript is being made, but never after the turn's real transcript has arrived.
    const gen = (r.capGen = (r.capGen || 0) + 1);
    r.capFinal = false;
    if (SR && !r.srCaptionBroken) {
      try {
        const sr = new SR();
        sr.lang = langRef.current === "en" ? "en-US" : "ur-PK";
        sr.interimResults = true;
        sr.continuous = true;
        let fin = "";
        sr.onresult = (e) => {
          if (cap.stopped) return;
          let live = "";
          for (let i = e.resultIndex; i < e.results.length; i++) {
            if (e.results[i].isFinal) fin += `${e.results[i][0].transcript} `;
            else live += e.results[i][0].transcript;
          }
          const s = `${fin}${live}`.replace(/\s+/g, " ").trim();
          if (s) { cap.gotSr = true; setInterim(s); }
        };
        sr.onerror = (e) => {
          if (["not-allowed", "service-not-allowed", "network", "language-not-supported", "audio-capture"].includes(e.error)) r.srCaptionBroken = true;
        };
        sr.onend = () => { if (!cap.stopped && r.captioner === cap) { try { sr.start(); } catch { /* ignore */ } } };
        sr.start();
        cap.sr = sr;
      } catch { r.srCaptionBroken = true; }
    }
    const tick = async () => {
      if (cap.stopped || r.captioner !== cap) return;
      const chunks = r.pcmUtt;
      const now = performance.now();
      r.partialTimes = (r.partialTimes || []).filter((t) => now - t < 60000);
      const seconds = chunks ? chunks.reduce((a, c) => a + c.length, 0) / (r.pcmRate || 48000) : 0;
      if (!cap.gotSr && !cap.busy && !r.partialDisabled && seconds >= 1.0 && cap.partials < 4 && r.partialTimes.length < 8 && r.convId) {
        cap.busy = true;
        cap.partials += 1;
        r.partialTimes.push(now);
        try {
          const form = new FormData();
          form.append("audio", encodeWav(chunks.slice()), "partial.wav");
          form.append("language", langRef.current === "en" ? "auto" : "ur");
          const out = await api(`/api/assistant/conversations/${r.convId}/partial-transcript`, { method: "POST", form });
          if (r.capGen === gen && !r.capFinal && !cap.gotSr && out.text) setInterim(out.text);
        } catch (e) {
          if (e.status === 429 || e.status === 501 || e.status === 404) r.partialDisabled = true;
        }
        cap.busy = false;
      }
      if (!cap.stopped) cap.timer = setTimeout(tick, 1800);
    };
    cap.timer = setTimeout(tick, 1100);
  };

  const stopCapture = useCallback((keepCaption = false) => {
    stopCaptions();
    setHearing(false);
    cancelAnimationFrame(r.vadRaf);
    r.vadRaf = null;
    r.pcmListen = null;
    r.pcmUtt = null; // discard a half-captured utterance (mode switch, end, processing)
    if (r.recorder && r.recorder.state !== "inactive") {
      r.recorder.onstop = null;
      try { r.recorder.stop(); } catch { /* ignore */ }
    }
    r.recorder = null;
    if (r.sr) {
      r.sr.onend = null; r.sr.onresult = null; r.sr.onerror = null;
      try { r.sr.abort(); } catch { /* ignore */ }
      r.sr = null;
    }
    if (keepCaption !== true) setInterim("");
  }, [r, stopCaptions]);

  const releaseMic = useCallback(() => {
    stopCapture();
    if (r.pcmNode) {
      r.pcmNode.onaudioprocess = null;
      try { r.pcmNode.disconnect(); r.pcmSink?.disconnect(); } catch { /* already disconnected */ }
    }
    r.pcmNode = null; r.pcmSink = null; r.pcmPre = []; r.pcmPreLen = 0; r.pcmUtt = null;
    r.stream?.getTracks().forEach((t) => t.stop());
    r.stream = null;
    r.micAnalyser = null;
  }, [r, stopCapture]);

  // ------------------------------------------------------------------ rolling PCM capture (server STT)
  // Always keeps the last ~1 s of microphone audio, so an utterance can start *before* the moment
  // speech was detected. Encoded as 16 kHz mono WAV for Whisper.
  const setupPcm = (ctx, src) => {
    if (!ctx?.createScriptProcessor) return;
    const node = ctx.createScriptProcessor(2048, 1, 1);
    const sink = ctx.createGain();
    sink.gain.value = 0; // processing graph must reach the destination to run; keep it silent
    src.connect(node); node.connect(sink); sink.connect(ctx.destination);
    r.pcmRate = ctx.sampleRate; r.pcmPre = []; r.pcmPreLen = 0; r.pcmUtt = null;
    node.onaudioprocess = (e) => {
      const data = new Float32Array(e.inputBuffer.getChannelData(0));
      if (r.pcmUtt) { r.pcmUtt.push(data); return; }
      r.pcmPre.push(data); r.pcmPreLen += data.length;
      const keep = r.pcmRate * 2.6;
      while (r.pcmPre.length > 1 && r.pcmPreLen - r.pcmPre[0].length > keep) r.pcmPreLen -= r.pcmPre.shift().length;
    };
    r.pcmNode = node; r.pcmSink = sink;
  };

  const beginUtterance = (prerollSec) => {
    const want = Math.floor((r.pcmRate || 48000) * prerollSec);
    const pre = [];
    let n = 0;
    for (let i = (r.pcmPre || []).length - 1; i >= 0 && n < want; i--) { pre.unshift(r.pcmPre[i]); n += r.pcmPre[i].length; }
    r.pcmUtt = pre;
    r.pcmPre = []; r.pcmPreLen = 0;
  };

  const endUtterance = () => {
    const chunks = r.pcmUtt;
    r.pcmUtt = null;
    if (!chunks?.length) return null;
    return encodeWav(chunks);
  };

  function encodeWav(chunks) {
    const total = chunks.reduce((a, c) => a + c.length, 0);
    const ratio = (r.pcmRate || 48000) / 16000;
    const outLen = Math.floor(total / ratio);
    const pcm = new Int16Array(outLen);
    const flat = new Float32Array(total);
    let o = 0;
    for (const c of chunks) { flat.set(c, o); o += c.length; }
    for (let i = 0; i < outLen; i++) { // average-downsample to 16 kHz
      const a = Math.floor(i * ratio), b = Math.min(total, Math.floor((i + 1) * ratio));
      let s = 0;
      for (let j = a; j < b; j++) s += flat[j];
      const v = s / Math.max(1, b - a);
      pcm[i] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
    }
    const buf = new ArrayBuffer(44 + pcm.length * 2);
    const dv = new DataView(buf);
    const str = (off, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(off + i, s.charCodeAt(i)); };
    str(0, "RIFF"); dv.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
    dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, 16000, true);
    dv.setUint32(28, 32000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); str(36, "data"); dv.setUint32(40, pcm.length * 2, true);
    new Int16Array(buf, 44).set(pcm);
    return new Blob([buf], { type: "audio/wav" });
  }

  const level = useCallback(() => {
    const an = statusRef.current === "speaking" ? r.playAnalyser : statusRef.current === "listening" ? r.micAnalyser : null;
    if (!an) return { level: 0, bins: null };
    const bins = new Uint8Array(an.frequencyBinCount);
    an.getByteFrequencyData(bins);
    let sum = 0;
    for (let i = 0; i < bins.length; i++) sum += bins[i];
    return { level: sum / bins.length / 255, bins };
  }, [r]);

  // ------------------------------------------------------------------ playback
  const canSpeak = () => !mutedRef.current && (modeRef.current === "voice" || readAloudRef.current) && !r.ended;

  const browserSpeak = (text, lang, turnId) => new Promise((resolve) => {
    const voice = pickFemaleVoice(lang);
    if (!voice || !window.speechSynthesis) { resolve(false); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice;
    u.lang = voice.lang;
    u.onend = () => resolve(true);
    u.onerror = () => resolve(false);
    if (r.speakingTurn !== turnId) { resolve(false); return; }
    setS("speaking");
    window.speechSynthesis.speak(u);
  });

  /**
   * Barge-in: while the assistant's voice is being generated or played, watch the (echo-cancelled)
   * microphone level. Sustained speech clearly above the background + playback echo stops the
   * assistant; the turn then ends normally and listening starts at once.
   */
  const watchForBargeIn = (turnId) => {
    const an = r.micAnalyser;
    if (!an || !r.stream || r.micPaused || modeRef.current !== "voice") return () => {};
    const buf = new Float32Array(an.fftSize);
    let pbuf = null;
    let last = performance.now();
    let floor = 0.008;
    let echoGain = 0; // learned mic-level / playback-level ratio (speaker echo that AEC did not remove)
    let speechMs = 0;
    let onsetAt = 0; // when the current run of customer voice began (for the carried pre-roll)
    let raf = 0;
    const micHist = [];
    const playHist = [];
    const rmsOf = (b) => { let s = 0; for (let i = 0; i < b.length; i++) s += b[i] * b[i]; return Math.sqrt(s / b.length); };
    const correlation = (a, b) => {
      const n = a.length;
      if (n < 10) return 0;
      let ma = 0, mb = 0;
      for (let i = 0; i < n; i++) { ma += a[i]; mb += b[i]; }
      ma /= n; mb /= n;
      let num = 0, da = 0, db = 0;
      for (let i = 0; i < n; i++) { const x = a[i] - ma, y = b[i] - mb; num += x * y; da += x * x; db += y * y; }
      return da > 1e-9 && db > 1e-9 ? num / Math.sqrt(da * db) : 0;
    };
    const loop = (now) => {
      if (r.speakingTurn !== turnId) return;
      const dt = Math.min(now - last, 100);
      last = now;
      an.getFloatTimeDomainData(buf);
      const rms = rmsOf(buf);
      let playRms = 0;
      const pa = statusRef.current === "speaking" ? r.playAnalyser : null;
      if (pa) {
        if (!pbuf || pbuf.length !== pa.fftSize) pbuf = new Float32Array(pa.fftSize);
        pa.getFloatTimeDomainData(pbuf);
        playRms = rmsOf(pbuf);
      }
      // The assistant's own voice leaking from the speakers rises and falls *with* playback; the
      // customer's voice does not. Keep ~0.5 s of both envelopes and measure their correlation.
      micHist.push(rms); playHist.push(playRms);
      if (micHist.length > 30) { micHist.shift(); playHist.shift(); }
      const corr = correlation(micHist, playHist);
      const echoLike = playRms > 0.02 && corr > 0.6; // mic is following the playback: that's echo
      if (echoLike) echoGain = Math.max(echoGain * 0.995, Math.min(rms / playRms, 1.5)); // learn only from real echo
      else echoGain *= 0.999;
      const settling = statusRef.current === "speaking" && now - (r.playStartedAt || 0) < 500;
      const thresh = Math.max(0.03, floor * 3);
      // Speech must be above background AND either not follow the playback, or be far louder than its echo.
      const customerVoice = rms > thresh && (!echoLike || rms > echoGain * playRms * 3);
      if (customerVoice && !onsetAt) onsetAt = now;
      if (settling) {
        floor = Math.max(floor * 0.9 + rms * 0.1, Math.min(rms, 0.05));
        speechMs = 0;
      } else if (customerVoice) {
        speechMs += dt;
      } else {
        if (rms <= thresh) floor = floor * 0.97 + rms * 0.03;
        speechMs = Math.max(0, speechMs - dt * 1.5);
        if (speechMs === 0 && rms <= thresh) onsetAt = 0;
      }
      if (speechMs > 280) {
        console.info("[voice] barge-in: customer started speaking, stopping the assistant");
        // the listener keeps the audio already heard (back to the voice onset), so the first words aren't lost
        r.bargeCarry = Math.min(2.5, Math.max(0.8, (now - (onsetAt || now)) / 1000 + 0.4));
        stopPlayback(); // resolves speak(); the turn finishes and listening starts immediately
        return;
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  };

  const speak = useCallback(async (text, lang, turnId) => {
    if (!text || !canSpeak()) return;
    stopPlayback();
    r.speakingTurn = turnId;
    const ctrl = new AbortController();
    r.ttsAbort = ctrl;
    setS("processing"); // still generating the voice: don't show "speaking" before audio actually plays
    const stopWatching = watchForBargeIn(turnId);
    try {
      const res = await api("/api/assistant/tts", { method: "POST", body: { text, language: lang }, raw: true, signal: ctrl.signal });
      const blob = await res.blob();
      if (r.speakingTurn !== turnId || !canSpeak()) return; // muted / interrupted / stale while generating
      const url = URL.createObjectURL(blob);
      r.audioUrl = url;
      const audio = new Audio(url);
      r.audio = audio;
      const ctx = ensureCtx();
      if (ctx) {
        try {
          const src = ctx.createMediaElementSource(audio);
          const an = ctx.createAnalyser();
          an.fftSize = 128;
          src.connect(an);
          an.connect(ctx.destination);
          r.playAnalyser = an;
        } catch { /* element already connected */ }
      }
      if (r.speakingTurn !== turnId) return;
      r.playStartedAt = performance.now();
      setS("speaking");
      await new Promise((resolve) => {
        r.playDone = resolve;
        audio.onended = resolve;
        audio.onerror = resolve;
        audio.play().catch(resolve);
      });
    } catch (e) {
      if (e.name === "AbortError" || r.speakingTurn !== turnId) return;
      // Server voice failed: only a positively identified female browser voice may be used.
      r.playStartedAt = performance.now();
      const ok = canSpeak() && (await browserSpeak(text, lang, turnId));
      if (!ok && r.speakingTurn === turnId) setNotice("Voice playback is unavailable right now. Replies are shown as text.");
    } finally {
      stopWatching();
      if (r.playDone && r.speakingTurn === turnId) r.playDone = null;
      if (r.speakingTurn === turnId) {
        if (r.audioUrl) { URL.revokeObjectURL(r.audioUrl); r.audioUrl = null; }
        r.audio = null;
        r.speakingTurn = null;
        r.playAnalyser = null;
      }
    }
  }, [r, setS, stopPlayback]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------------ turns (serialised)
  const afterTurn = useCallback(() => {
    if (r.ended) return;
    if (r.handover) { setS("paused"); return; }
    if (modeRef.current === "voice" && r.stream && !r.micPaused) startListeningRef.current?.();
    else setS(modeRef.current === "voice" ? "paused" : "idle");
  }, [r, setS]);

  const runTurn = useCallback(async (kind, payload) => {
    const turnId = uid();
    const clientMsgId = uid();
    r.activeTurn = turnId;
    setS("processing");
    stopCapture(kind === "audio"); // keep the live caption on screen while the final transcript is made
    const isText = kind !== "audio";
    const isConfirm = kind === "confirm"; // on-screen Confirm button: the only way to authorise a payment
    const inputMode = kind === "text" || isConfirm ? "text" : "voice";
    const shownText = isConfirm ? "Confirmed on screen" : payload;
    if (isText) {
      setMessages((m) => [...m, { id: Infinity, pending: true, client_msg_id: clientMsgId, sender: "customer", text: shownText, input_mode: inputMode }]);
    }
    let out;
    try {
      if (isText) {
        const body = { text: shownText, input_mode: inputMode, client_msg_id: clientMsgId, turn_id: turnId };
        if (isConfirm) body.confirm_token = payload;
        out = await api(`/api/assistant/conversations/${r.convId}/turns`, { method: "POST", body });
      } else {
        const form = new FormData();
        form.append("audio", payload, payload.type === "audio/wav" ? "speech.wav" : "speech.webm");
        form.append("client_msg_id", clientMsgId);
        form.append("turn_id", turnId);
        // Urdu call: force Urdu script. English call: let Whisper auto-detect, so switching to Urdu mid-call works.
        form.append("language", langRef.current === "en" ? "auto" : "ur");
        out = await api(`/api/assistant/conversations/${r.convId}/voice`, { method: "POST", form });
      }
    } catch (e) {
      r.capFinal = true;
      setInterim("");
      setMessages((m) => m.filter((x) => x.client_msg_id !== clientMsgId || !x.pending));
      if (e.status === 0) {
        setNotice("Connection lost. Your message was not sent; please try again.");
        if (isText) r.retryText = payload;
      } else if (e.status === 409 && e.code === "conversation_ended") {
        r.ended = true; setS("ended");
      } else if (e.code === "empty_audio") {
        setNotice("I didn't hear anything. Please speak again or type your message.");
      } else {
        setNotice(e.message);
      }
      return { failed: true };
    }
    r.capFinal = true;
    setInterim("");
    mergeMessages([out.customer_message && { ...out.customer_message, fresh: true }, out.reply && { ...out.reply, fresh: true }].filter(Boolean));
    setConversation(out.conversation);
    setLastTurn(out);
    if (out.conversation?.mode && out.conversation.mode !== "ai") {
      r.handover = true;
      return out;
    }
    // Speak only the reply of the latest turn; anything older is stale.
    if (out.reply && r.activeTurn === turnId && !out.duplicate) {
      await speak(out.reply.speech_text || out.reply.text, out.reply.speech_language || "en", turnId);
    }
    return out;
  }, [r, setS, stopCapture, mergeMessages, speak]);

  const enqueue = useCallback((kind, payload) => {
    if (!r.convId || r.ended) return Promise.resolve();
    setQueued((q) => q + 1);
    const p = (r.chain || Promise.resolve()).then(() => runTurn(kind, payload)).finally(() => {
      setQueued((q) => Math.max(0, q - 1));
      if (r.chainTail === p) afterTurn();
    });
    r.chain = p.catch(() => {});
    r.chainTail = p;
    return p;
  }, [r, runTurn, afterTurn]);

  // ------------------------------------------------------------------ capture
  const startListeningRef = useRef(null);
  const startListening = useCallback(() => {
    if (r.ended || r.handover || !r.stream || modeRef.current !== "voice" || r.micPaused) return;
    stopCapture();
    setS("listening");
    const carry = r.bargeCarry;
    r.bargeCarry = false;
    if (r.serverStt && r.pcmNode) {
      // Server STT with the rolling PCM buffer: the utterance starts ~0.8 s before speech was
      // detected (or before the barge-in), so the first words are never cut off.
      const token = {};
      r.pcmListen = token;
      let heard = false;
      let speechMs = 0;
      let voicedMs = 0;
      let silenceMs = 0;
      let noise = 0.01;
      let uttStart = 0;
      const begin = (now, preroll) => { heard = true; uttStart = now; beginUtterance(preroll); setHearing(true); startCaptions(); };
      if (carry) begin(performance.now(), typeof carry === "number" ? carry : 1.0);
      let last = performance.now();
      const buf = new Float32Array(r.micAnalyser.fftSize);
      const loop = (now) => {
        if (r.pcmListen !== token) return;
        const dt = Math.min(now - last, 100);
        last = now;
        r.micAnalyser.getFloatTimeDomainData(buf);
        let s = 0;
        for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i];
        const rms = Math.sqrt(s / buf.length);
        const thresh = Math.max(0.012, noise * 3);
        if (rms > thresh) {
          speechMs += dt; silenceMs = 0;
          if (heard) voicedMs += dt; else if (speechMs > 150) { begin(now, 0.8); voicedMs = speechMs; }
        } else {
          silenceMs += dt;
          if (!heard) { speechMs = Math.max(0, speechMs - dt); noise = noise * 0.95 + rms * 0.05; }
        }
        if (heard && (silenceMs > 1200 || now - uttStart > 20000)) {
          r.pcmListen = null;
          const blob = endUtterance();
          stopCaptions();
          setHearing(false);
          if (voicedMs >= 250 && blob) enqueue("audio", blob);
          else { setInterim(""); startListeningRef.current?.(); } // a click or cough: keep listening
          return;
        }
        r.vadRaf = requestAnimationFrame(loop);
      };
      r.vadRaf = requestAnimationFrame(loop);
    } else if (r.serverStt) {
      let rec;
      try { rec = new MediaRecorder(r.stream); } catch {
        setError("Recording is not supported in this browser. Please type your message.");
        setMode("text");
        return;
      }
      const chunks = [];
      let speechMs = 0;
      let silenceMs = 0;
      let heard = false;
      let noise = 0.01;
      const started = performance.now();
      let last = started;
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        if (!heard) return;
        const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        enqueue("audio", blob);
      };
      rec.start();
      r.recorder = rec;
      const buf = new Float32Array(r.micAnalyser.fftSize);
      const loop = (now) => {
        if (r.recorder !== rec) return;
        const dt = now - last;
        last = now;
        r.micAnalyser.getFloatTimeDomainData(buf);
        let s = 0;
        for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i];
        const rms = Math.sqrt(s / buf.length);
        const thresh = Math.max(0.012, noise * 3);
        if (rms > thresh) { speechMs += dt; silenceMs = 0; if (speechMs > 180) heard = true; }
        else { silenceMs += dt; if (!heard) noise = noise * 0.95 + rms * 0.05; }
        const elapsed = now - started;
        if ((heard && silenceMs > 1100) || elapsed > 15000) { try { rec.stop(); } catch { /* ignore */ } r.recorder = null; if (!heard) startListeningRef.current?.(); return; }
        if (!heard && elapsed > 9000) { rec.onstop = null; try { rec.stop(); } catch { /* ignore */ } r.recorder = null; startListeningRef.current?.(); return; }
        r.vadRaf = requestAnimationFrame(loop);
      };
      r.vadRaf = requestAnimationFrame(loop);
    } else if (SR) {
      const sr = new SR();
      const langName = langRef.current === "en" ? "English" : "Urdu";
      sr.lang = langRef.current === "en" ? "en-US" : "ur-PK";
      sr.interimResults = true;
      // Continuous: Chrome would otherwise end recognition at the first short pause and submit a
      // half sentence. End of utterance is decided below (~1.6 s without new words).
      sr.continuous = true;
      sr.maxAlternatives = 1;
      let finalText = "";
      let interimText = "";
      let endTimer = null;
      let lastError = null;
      const startedAt = performance.now();
      const finish = () => { clearTimeout(endTimer); try { sr.stop(); } catch { /* already stopped */ } };
      sr.onresult = (e) => {
        let txt = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          if (e.results[i].isFinal) finalText += `${e.results[i][0].transcript} `;
          else txt += e.results[i][0].transcript;
        }
        interimText = txt;
        const heardSoFar = `${finalText}${txt}`.trim();
        setInterim(heardSoFar);
        setHearing(!!heardSoFar);
        r.srFailures = 0;
        clearTimeout(endTimer);
        if (heardSoFar) endTimer = setTimeout(finish, 1600);
      };
      sr.onerror = (e) => {
        lastError = e.error;
        console.warn("[voice] speech recognition error:", e.error, e.message || "");
        if (e.error === "no-speech" || e.error === "aborted") return; // normal: restarted in onend
        if (e.error === "not-allowed" || e.error === "service-not-allowed") {
          setError("Speech recognition was blocked by the browser. Allow the microphone for this site, or keep going by typing.");
          releaseMic(); setMode("text"); setS("idle");
        } else if (e.error === "audio-capture") {
          setNotice("No audio is reaching speech recognition. Check that the right microphone is selected and not muted, or type instead.");
        } else if (e.error === "network") {
          setNotice("Speech recognition couldn't reach its online service (it needs internet, and Chrome or Edge). You can type instead.");
        } else if (e.error === "language-not-supported") {
          setNotice(`This browser can't recognise ${langName} speech. Switch the call language or type your message.`);
        } else {
          setNotice(`Speech recognition stopped (${e.error}). Tap the microphone to try again, or type instead.`);
        }
      };
      sr.onend = () => {
        clearTimeout(endTimer);
        if (r.sr !== sr) return;
        r.sr = null;
        const text = finalText.trim() || interimText.trim();
        setInterim("");
        if (text) { r.srFailures = 0; enqueue("text-voice", text); return; }
        if (statusRef.current !== "listening") return;
        // Nothing recognised. Restart, but never loop silently on a persistent failure.
        const benign = !lastError || lastError === "no-speech" || lastError === "aborted";
        const instant = performance.now() - startedAt < 1000;
        r.srFailures = benign && !instant ? 0 : (r.srFailures || 0) + 1;
        if (r.srFailures >= 3 || ["network", "language-not-supported", "audio-capture"].includes(lastError)) {
          r.srFailures = 0;
          r.micPaused = true;
          setS("paused");
          if (benign) setNotice("Speech recognition keeps stopping in this browser. Tap the microphone to try again, or type your message.");
          return;
        }
        setTimeout(() => { if (statusRef.current === "listening" && !r.sr) startListeningRef.current?.(); }, 200);
      };
      r.sr = sr;
      try { sr.start(); } catch (err) { console.warn("[voice] speech recognition could not start:", err); }
      // keep level meter running for the orb
    }
  }, [r, setS, stopCapture, enqueue, releaseMic]);
  startListeningRef.current = startListening;

  // voice transcripts from browser STT go through the same text endpoint with input_mode=voice
  const runTurnRef = useRef(runTurn);
  runTurnRef.current = runTurn;

  const openMic = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) throw Object.assign(new Error("unsupported"), { name: "NotSupportedError" });
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    r.stream = stream;
    stream.getAudioTracks().forEach((t) => {
      t.onended = () => { // device unplugged / permission revoked
        if (r.stream === stream) {
          releaseMic();
          setNotice("The microphone was disconnected. You can reconnect it or continue by typing.");
          setS("paused");
        }
      };
    });
    const ctx = ensureCtx();
    if (ctx) {
      const src = ctx.createMediaStreamSource(stream);
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      an.smoothingTimeConstant = 0.7;
      src.connect(an);
      r.micAnalyser = an;
      if (r.serverStt) setupPcm(ctx, src);
    }
  }, [r, releaseMic, setS]); // eslint-disable-line react-hooks/exhaustive-deps

  const micError = (e) => {
    if (e.name === "NotAllowedError" || e.name === "SecurityError") return "Microphone permission was denied. You can continue by typing below, or allow the microphone in your browser settings.";
    if (e.name === "NotFoundError" || e.name === "OverconstrainedError") return "No microphone was found. You can continue by typing.";
    if (e.name === "NotReadableError") return "The microphone is being used by another app. You can continue by typing.";
    if (e.name === "NotSupportedError") return "Voice input isn't supported in this browser. You can continue by typing.";
    return "We couldn't start the microphone. You can continue by typing.";
  };

  // ------------------------------------------------------------------ public actions
  const start = useCallback(async ({ textOnly = false } = {}) => {
    if (r.convId && !r.ended) return;
    setError(null); setNotice(null); setMessages([]); setConversation(null); setLastTurn(null);
    r.ended = false; r.handover = false; r.micPaused = false; r.lastId = 0; r.chain = null; r.chainTail = null;
    setS("connecting");
    ensureCtx();
    let capabilities = caps;
    try {
      capabilities = await api("/api/assistant/capabilities");
      setCaps(capabilities);
    } catch { capabilities = { stt: "browser", tts: "browser" }; }
    r.serverStt = capabilities.stt === "server";
    let voiceOk = !textOnly;
    if (voiceOk && !r.serverStt && !SR) {
      voiceOk = false;
      setError("Voice input needs Chrome or Edge when server speech recognition is not configured. You can continue by typing.");
    }
    if (voiceOk) {
      try { await openMic(); } catch (e) { voiceOk = false; setError(micError(e)); }
    }
    const lang = langRef.current === "en" ? "en" : langRef.current;
    let started;
    try {
      started = await api("/api/assistant/conversations", { method: "POST", body: { channel: voiceOk ? "voice" : "text", language: lang } });
    } catch (e) {
      releaseMic();
      setS("error");
      setError(e.message);
      return;
    }
    r.convId = started.conversation.id;
    setConversation(started.conversation);
    mergeMessages(started.messages);
    setMode(voiceOk ? "voice" : "text");
    modeRef.current = voiceOk ? "voice" : "text";
    if (!voiceOk) setReadAloudInText(false);
    const welcome = started.welcome;
    const t = uid();
    r.activeTurn = t;
    if (welcome && voiceOk) await speak(welcome.speech_text, welcome.speech_language, t);
    if (r.ended) return;
    if (voiceOk) startListening(); else setS("idle");
  }, [r, caps, setS, openMic, releaseMic, mergeMessages, speak, startListening]);

  const end = useCallback(async () => {
    if (!r.convId || r.ended) return;
    r.ended = true;
    stopPlayback();
    releaseMic();
    setS("ended");
    try {
      const out = await api(`/api/assistant/conversations/${r.convId}/end`, { method: "POST" });
      setConversation(out.conversation);
    } catch { /* transcript stays; server keeps committed work */ }
  }, [r, stopPlayback, releaseMic, setS]);

  const confirmQuote = useCallback((token) => {
    if (!token || !r.convId || r.ended || r.handover) return false;
    enqueue("confirm", token);
    return true;
  }, [r, enqueue]);

  const sendText = useCallback((text) => {
    const t = (text || "").trim();
    if (!t || !r.convId || r.ended) return false;
    if (r.handover) {
      // live agent chat: goes to the same endpoint (AI paused server-side)
      enqueue("text", t);
      return true;
    }
    enqueue("text", t);
    return true;
  }, [r, enqueue]);

  const toggleMute = useCallback(() => {
    setSpeakerMuted((m) => {
      const next = !m;
      mutedRef.current = next;
      if (next) {
        const wasSpeaking = statusRef.current === "speaking";
        stopPlayback();
        if (wasSpeaking) afterTurn();
      }
      return next;
    });
  }, [stopPlayback, afterTurn]);

  const switchToText = useCallback(() => {
    releaseMic();
    stopPlayback();
    setMode("text");
    modeRef.current = "text";
    setReadAloudInText(false);
    if (!["processing", "ended", "error"].includes(statusRef.current)) setS("idle");
  }, [releaseMic, stopPlayback, setS]);

  const resumeVoice = useCallback(async () => {
    if (r.ended || r.handover) return;
    setError(null);
    if (!r.serverStt && !SR) { setError("Voice input isn't supported in this browser."); return; }
    try {
      if (!r.stream) await openMic();
    } catch (e) { setError(micError(e)); return; }
    r.micPaused = false;
    setMode("voice");
    modeRef.current = "voice";
    if (statusRef.current !== "processing" && statusRef.current !== "speaking") startListening();
  }, [r, openMic, startListening]);

  const pauseMic = useCallback(() => {
    r.micPaused = true;
    stopCapture();
    if (statusRef.current === "listening") setS("paused");
  }, [r, stopCapture, setS]);

  const unpauseMic = useCallback(() => {
    r.micPaused = false;
    if (statusRef.current === "paused" && r.stream) startListening();
    else if (!r.stream) resumeVoice();
  }, [r, startListening, resumeVoice]);

  const interrupt = useCallback(() => {
    if (statusRef.current !== "speaking") return;
    stopPlayback();
    setS("interrupted");
    setTimeout(() => { if (statusRef.current === "interrupted") afterTurn(); }, 350);
  }, [stopPlayback, setS, afterTurn]);

  const setLanguage = useCallback((l) => {
    setLanguageState(l);
    langRef.current = l;
    if (statusRef.current === "listening" && !r.serverStt) startListening(); // restart browser recogniser in the new language
  }, [r, startListening]);

  const retryLast = useCallback(() => {
    if (r.retryText) { const t = r.retryText; r.retryText = null; sendText(t); }
  }, [r, sendText]);

  // Agent replies during a handover: queued, one after another, through the same female server voice.
  const readAgentMessage = (m) => {
    r.agentVoice = (r.agentVoice || Promise.resolve()).then(async () => {
      if (mutedRef.current || r.ended || !r.handover) return;
      try {
        const lang = /[؀-ۿ]/.test(m.text) ? "ur" : "en";
        const res = await api("/api/assistant/tts", { method: "POST", body: { text: m.text.slice(0, 600), language: lang }, raw: true });
        const url = URL.createObjectURL(await res.blob());
        const audio = new Audio(url);
        r.agentAudio = audio;
        await new Promise((done) => { audio.onended = done; audio.onerror = done; audio.play().catch(done); });
        URL.revokeObjectURL(url);
      } catch { /* voice unavailable: the message is still shown on screen */ }
    });
  };

  // ------------------------------------------------------------------ polling (agent messages, handover state)
  useEffect(() => {
    let stop = false;
    let timer;
    const tick = async () => {
      if (stop) return;
      if (r.convId && document.visibilityState === "visible" && statusRef.current !== "processing") {
        try {
          const out = await api(`/api/assistant/conversations/${r.convId}?after=${r.lastId || 0}`);
          if (out.messages?.length) {
            const fromAgent = out.messages.filter((m) => m.sender === "agent");
            mergeMessages(out.messages.map((m) => (m.sender === "agent" || m.sender === "system" ? { ...m, fresh: true } : m)));
            // A support agent's reply is also read aloud (female voice) unless the speaker is muted.
            if (fromAgent.length && r.handover && !mutedRef.current) fromAgent.forEach((m) => readAgentMessage(m));
          }
          setConversation(out.conversation);
          const ho = out.conversation.mode !== "ai";
          if (ho && !r.handover) {
            r.handover = true;
            stopPlayback();
            releaseMic();
            setMode("text");
            if (!["ended"].includes(statusRef.current)) setS("paused");
          } else if (!ho && r.handover && out.conversation.status === "active") {
            r.handover = false;
            setNotice("You're back with the AI assistant. Tap the microphone to talk, or keep typing.");
            setS("idle");
          }
          if (out.conversation.status === "ended" && !r.ended) { r.ended = true; releaseMic(); stopPlayback(); setS("ended"); }
          if (statusRef.current === "reconnecting") { setS("paused"); setNotice("Reconnected. Tap the microphone to continue talking."); }
        } catch (e) {
          if (e.status === 0 && !r.ended && r.convId) {
            if (statusRef.current !== "reconnecting") { stopCapture(); stopPlayback(); setS("reconnecting"); }
          }
        }
      }
      timer = setTimeout(tick, r.handover ? 2000 : 3500);
    };
    timer = setTimeout(tick, 2000);
    const offline = () => { if (r.convId && !r.ended) { stopCapture(); stopPlayback(); setS("reconnecting"); } };
    window.addEventListener("offline", offline);
    return () => { stop = true; clearTimeout(timer); window.removeEventListener("offline", offline); };
  }, [r, mergeMessages, stopPlayback, releaseMic, stopCapture, setS]);

  // ------------------------------------------------------------------ cleanup on unmount / logout
  useEffect(() => {
    const kill = () => { r.ended = true; stopPlayback(); releaseMic(); };
    window.addEventListener("app:logout", kill);
    window.addEventListener("pagehide", kill);
    return () => {
      window.removeEventListener("app:logout", kill);
      window.removeEventListener("pagehide", kill);
      kill();
      if (r.convId && !r.endedSent) {
        r.endedSent = true;
        api(`/api/assistant/conversations/${r.convId}/end`, { method: "POST" }).catch(() => {});
      }
      r.ctx?.close?.().catch(() => {});
    };
  }, [r, stopPlayback, releaseMic]);

  return {
    status, messages, conversation, interim, hearing, error, notice, caps, language, speakerMuted, mode, readAloudInText, queued, lastTurn,
    micActive: () => !!r.stream && !r.micPaused, micPaused: () => !!r.micPaused, handover: () => !!r.handover,
    level, start, end, sendText, confirmQuote, toggleMute, switchToText, resumeVoice, pauseMic, unpauseMic, interrupt, setLanguage,
    setReadAloudInText, clearNotice: () => setNotice(null), clearError: () => setError(null), retryLast,
    hasRetry: () => !!r.retryText,
  };
}
