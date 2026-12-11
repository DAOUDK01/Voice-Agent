import { useEffect, useRef } from "react";
import { Loader2, Mic, MicOff, Volume2, WifiOff } from "lucide-react";

/** Central orb: radial bars from the real microphone level while listening and from the
 *  playback analyser while speaking. Static under prefers-reduced-motion. */
export default function VoiceOrb({ status, level, onClick, label }) {
  const canvas = useRef(null);
  const orb = useRef(null);
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const c = canvas.current;
    const ctx = c.getContext("2d");
    let raf;
    const dpr = window.devicePixelRatio || 1;
    const resize = () => { c.width = c.clientWidth * dpr; c.height = c.clientHeight * dpr; };
    resize();
    const color = () => getComputedStyle(document.documentElement).getPropertyValue("--red").trim() || "#d6001c";
    const draw = () => {
      const { level: lv, bins } = level();
      const w = c.width; const h = c.height; const cx = w / 2; const cy = h / 2;
      ctx.clearRect(0, 0, w, h);
      const active = status === "listening" || status === "speaking";
      const n = 64;
      const base = 82 * dpr;
      ctx.strokeStyle = color();
      ctx.lineCap = "round";
      for (let i = 0; i < n; i++) {
        const v = bins && active && !reduce ? bins[Math.floor((i / n) * bins.length * 0.7)] / 255 : 0;
        const len = 6 * dpr + v * 38 * dpr;
        const a = (i / n) * Math.PI * 2 - Math.PI / 2;
        ctx.globalAlpha = active ? 0.35 + v * 0.65 : 0.18;
        ctx.lineWidth = 3 * dpr;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * base, cy + Math.sin(a) * base);
        ctx.lineTo(cx + Math.cos(a) * (base + len), cy + Math.sin(a) * (base + len));
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      if (orb.current) orb.current.style.transform = active && !reduce ? `scale(${1 + Math.min(lv * 0.9, 0.12)})` : "";
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    window.addEventListener("resize", resize);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); };
  }, [status, level]);

  const Icon = status === "processing" || status === "connecting" ? Loader2
    : status === "speaking" ? Volume2 : status === "reconnecting" ? WifiOff
      : status === "paused" || status === "ended" || status === "error" ? MicOff : Mic;
  return (
    <div className="orb-wrap">
      <canvas ref={canvas} className="orb-canvas" aria-hidden />
      <button ref={orb} type="button" className={`orb ${status}`} onClick={onClick} aria-label={label}
        style={{ border: 0, cursor: onClick ? "pointer" : "default" }}>
        <Icon size={46} strokeWidth={2} className={Icon === Loader2 ? "spin" : ""} aria-hidden />
      </button>
    </div>
  );
}
