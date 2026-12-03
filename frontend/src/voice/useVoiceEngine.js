/**
 * Client-side voice engine.
 *
 * Module 1 (Voice Input): getUserMedia with noise suppression / echo cancellation / AGC,
 *   Web Audio AnalyserNode for a live input level (DSP), and energy-based voice-activity
 *   detection (VAD) to end an utterance after silence.
 * Module 2 (STT): Whisper on the server (audio upload) when configured, otherwise the
 *   browser's built-in SpeechRecognition API.
 * Module 5 (TTS): server voice (ElevenLabs / OpenAI) when configured, otherwise browser
 *   speechSynthesis; if both fail the caller keeps showing the text response (FR-TTS-04).
 */
import { useCallback, useEffect, useRef, useState } from "react";

const SpeechRecognitionImpl = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export const voiceSupport = {
  mic: typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia,
  browserStt: !!SpeechRecognitionImpl,
  browserTts: typeof window !== "undefined" && "speechSynthesis" in window,
  recorder: typeof window !== "undefined" && "MediaRecorder" in window,
};

const VAD = { speechLevel: 0.06, silenceMs: 1300, maxMs: 15000, noSpeechMs: 8000 };

export function micErrorMessage(err) {
  const name = err?.name || err?.error || "";
  if (name === "NotAllowedError" || name === "not-allowed" || name === "SecurityError" || name === "service-not-allowed")
    return "Microphone access was blocked. Click the lock icon in your browser's address bar, allow the microphone, and start the call again — or continue by typing below.";
  if (name === "NotFoundError" || name === "audio-capture")
    return "No microphone was found. Plug in a microphone or headset, or continue by typing below.";
  if (name === "NotReadableError") return "Your microphone is being used by another application. Close it and try again, or continue by typing.";
  if (name === "network") return "Speech recognition needs an internet connection. Check your connection or continue by typing.";
  return "We couldn't access your microphone. You can continue the conversation by typing below.";
}

export function useVoiceEngine({ serverStt = false, serverTts = false, speakingRate = 1, voiceGender = "female" } = {}) {
  const [level, setLevel] = useState(0);
  const [interim, setInterim] = useState("");
  const streamRef = useRef(null);
  const ctxRef = useRef(null);
  const analyserRef = useRef(null);
  const rafRef = useRef(0);
  const levelRef = useRef(0);
  const recognitionRef = useRef(null);
  const recorderRef = useRef(null);
  const listenTokenRef = useRef(0);
  const audioRef = useRef(null);
  const speakResolveRef = useRef(null);

  const sttMode = serverStt && voiceSupport.recorder ? "server" : voiceSupport.browserStt ? "browser" : "none";

  /* ---------------- microphone + level meter ---------------- */
  const startMic = useCallback(async () => {
    if (!voiceSupport.mic) throw Object.assign(new Error("unsupported"), { name: "NotFoundError" });
    if (streamRef.current) return;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true, channelCount: 1 },
    });
    streamRef.current = stream;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    const src = ctx.createMediaStreamSource(stream);
    const hp = ctx.createBiquadFilter(); // high-pass filter removes low-frequency rumble/hum
    hp.type = "highpass";
    hp.frequency.value = 85;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    src.connect(hp).connect(analyser);
    ctxRef.current = ctx;
    analyserRef.current = analyser;
    const buf = new Float32Array(analyser.fftSize);
    let last = 0;
    const tick = (t) => {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length);
      const lvl = Math.min(1, rms * 6);
      levelRef.current = lvl;
      if (t - last > 60) { setLevel(lvl); last = t; }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, []);

  const stopMic = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    ctxRef.current?.close().catch(() => {});
    ctxRef.current = null;
    levelRef.current = 0;
    setLevel(0);
  }, []);

  const setMicEnabled = useCallback((enabled) => {
    streamRef.current?.getAudioTracks().forEach((t) => (t.enabled = enabled));
  }, []);

  /* ---------------- listening (STT) ---------------- */
  const stopListening = useCallback(() => {
    listenTokenRef.current++;
    setInterim("");
    try { recognitionRef.current?.abort(); } catch { /* ignore */ }
    recognitionRef.current = null;
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.onstop = null;
      recorderRef.current.stop();
    }
    recorderRef.current = null;
  }, []);

  /**
   * Listen for one utterance. Resolves with {type:'text', text} or {type:'audio', blob}
   * or {type:'silence'}. Rejects on permission / device errors.
   */
  const listenOnce = useCallback(() => {
    stopListening();
    const token = ++listenTokenRef.current;
    const alive = () => token === listenTokenRef.current;

    if (sttMode === "browser") {
      return new Promise((resolve, reject) => {
        const rec = new SpeechRecognitionImpl();
        rec.lang = "en-US";
        rec.interimResults = true;
        rec.continuous = false;
        rec.maxAlternatives = 1;
        let finalText = "";
        let settled = false;
        rec.onresult = (e) => {
          let interimText = "";
          for (let i = e.resultIndex; i < e.results.length; i++) {
            const r = e.results[i];
            if (r.isFinal) finalText += r[0].transcript;
            else interimText += r[0].transcript;
          }
          if (alive()) setInterim(finalText || interimText);
        };
        rec.onerror = (e) => {
          if (settled) return;
          if (e.error === "no-speech" || e.error === "aborted") return; // handled in onend
          settled = true;
          reject(e);
        };
        rec.onend = () => {
          if (settled) return;
          settled = true;
          if (alive()) setInterim("");
          resolve(finalText.trim() ? { type: "text", text: finalText.trim() } : { type: "silence" });
        };
        recognitionRef.current = rec;
        try { rec.start(); } catch (err) { settled = true; reject(err); }
      });
    }

    if (sttMode === "server") {
      return new Promise((resolve, reject) => {
        const stream = streamRef.current;
        if (!stream) return reject(Object.assign(new Error("no mic"), { name: "NotFoundError" }));
        const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported?.(m)) || "";
        const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
        const chunks = [];
        let heardSpeech = false;
        const started = performance.now();
        let lastLoud = started;
        recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        recorder.onstop = () => {
          if (!alive()) return;
          if (!heardSpeech) return resolve({ type: "silence" });
          resolve({ type: "audio", blob: new Blob(chunks, { type: recorder.mimeType || "audio/webm" }) });
        };
        recorderRef.current = recorder;
        recorder.start(250);
        setInterim("");
        const vad = () => {
          if (!alive() || recorder.state === "inactive") return;
          const now = performance.now();
          if (levelRef.current > VAD.speechLevel) { heardSpeech = true; lastLoud = now; setInterim("Listening…"); }
          const done = (heardSpeech && now - lastLoud > VAD.silenceMs) || now - started > VAD.maxMs || (!heardSpeech && now - started > VAD.noSpeechMs);
          if (done) { setInterim(""); recorder.stop(); } else setTimeout(vad, 100);
        };
        setTimeout(vad, 100);
      });
    }

    return Promise.reject(Object.assign(new Error("Voice input is not supported in this browser"), { name: "unsupported" }));
  }, [sttMode, stopListening]);

  /* ---------------- speaking (TTS) ---------------- */
  const stopSpeaking = useCallback(() => {
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    if (voiceSupport.browserTts) window.speechSynthesis.cancel();
    speakResolveRef.current?.(true);
    speakResolveRef.current = null;
  }, []);

  const speakBrowser = useCallback((text) => new Promise((resolve) => {
    if (!voiceSupport.browserTts) return resolve(false);
    const synth = window.speechSynthesis;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-US";
    u.rate = speakingRate;
    const voices = synth.getVoices().filter((v) => v.lang?.startsWith("en"));
    const femaleHints = /female|samantha|zira|aria|jenny|google us english|susan|hazel|libby/i;
    const maleHints = /male|david|guy|mark|daniel|george|ryan/i;
    const preferred = voices.find((v) => (voiceGender === "male" ? maleHints : femaleHints).test(v.name)) || voices[0];
    if (preferred) u.voice = preferred;
    let done = false;
    const finish = (ok) => { if (!done) { done = true; clearTimeout(guard); speakResolveRef.current = null; resolve(ok); } };
    // Safety net: some browsers never fire onend.
    const guard = setTimeout(() => finish(true), Math.max(4000, text.length * 95 / speakingRate));
    u.onend = () => finish(true);
    u.onerror = (e) => finish(e.error === "interrupted" || e.error === "canceled");
    speakResolveRef.current = finish;
    synth.speak(u);
  }), [speakingRate, voiceGender]);

  /** Speak text. Resolves {ok, provider}. ok=false means voice output failed (show text). */
  const speak = useCallback(async (text) => {
    stopSpeaking();
    if (serverTts) {
      try {
        const res = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
        if (res.ok) {
          const url = URL.createObjectURL(await res.blob());
          const audio = new Audio(url);
          audioRef.current = audio;
          const ok = await new Promise((resolve) => {
            speakResolveRef.current = resolve;
            audio.onended = () => resolve(true);
            audio.onerror = () => resolve(false);
            audio.play().catch(() => resolve(false));
          });
          speakResolveRef.current = null;
          URL.revokeObjectURL(url);
          if (ok) return { ok: true, provider: res.headers.get("X-TTS-Provider") || "server" };
        }
      } catch { /* fall through to browser voice */ }
    }
    const ok = await speakBrowser(text);
    return { ok, provider: ok ? "browser" : null };
  }, [serverTts, speakBrowser, stopSpeaking]);

  // Warm up voice list (Chrome loads voices asynchronously)
  useEffect(() => {
    if (voiceSupport.browserTts) window.speechSynthesis.getVoices();
    return () => { stopListening(); stopSpeaking(); stopMic(); };
  }, [stopListening, stopSpeaking, stopMic]);

  return { level, interim, sttMode, startMic, stopMic, setMicEnabled, listenOnce, stopListening, speak, stopSpeaking };
}
