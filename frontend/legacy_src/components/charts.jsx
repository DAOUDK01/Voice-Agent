import { Area, AreaChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

/* Validated reference palette (first three categorical slots pass all-pairs CVD checks). */
export const SERIES = { blue: "#257de0", orange: "#f47230", aqua: "#00b894" };
const AXIS = { fontSize: 11, fill: "#64748b" };
const GRID = "#eef1f6";

const shortDate = (d) => new Date(d + "T00:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });

function TooltipBox({ active, payload, label, formatter }) {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "#fff", border: "1px solid #e4e7ef", borderRadius: 8, padding: "8px 10px", boxShadow: "0 6px 20px rgba(15,23,42,.12)", fontSize: 12 }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{shortDate(label)}</div>
      {payload.map((p) => (
        <div key={p.dataKey} style={{ display: "flex", alignItems: "center", gap: 6, color: "#334155" }}>
          <i style={{ width: 8, height: 8, borderRadius: 2, background: p.color, display: "inline-block" }} />
          {p.name}: <b>{formatter ? formatter(p.value) : p.value ?? "—"}</b>
        </div>
      ))}
    </div>
  );
}

export function Legend({ items }) {
  return (
    <div className="legend">
      {items.map((i) => <span key={i.label}><i style={{ background: i.color }} />{i.label}</span>)}
    </div>
  );
}

/** Calls / resolved / escalated per day — one axis, 2px lines, crosshair tooltip. */
export function VolumeTrend({ data, height = 260 }) {
  return (
    <>
      <Legend items={[{ label: "Total calls", color: SERIES.blue }, { label: "AI resolved", color: SERIES.aqua }, { label: "Escalated", color: SERIES.orange }]} />
      <div style={{ height, marginTop: 10 }}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="date" tickFormatter={shortDate} tick={AXIS} axisLine={false} tickLine={false} minTickGap={18} />
            <YAxis allowDecimals={false} tick={AXIS} axisLine={false} tickLine={false} />
            <Tooltip content={<TooltipBox />} cursor={{ stroke: "#cbd5e1" }} />
            <Line type="linear" animationDuration={400} dataKey="calls" name="Total calls" stroke={SERIES.blue} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "#fff" }} />
            <Line type="linear" animationDuration={400} dataKey="resolved" name="AI resolved" stroke={SERIES.aqua} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "#fff" }} />
            <Line type="linear" animationDuration={400} dataKey="escalated" name="Escalated" stroke={SERIES.orange} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "#fff" }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

/** Single-series average response time (ms) per day. */
export function ResponseTimeTrend({ data, height = 220 }) {
  return (
    <div style={{ height }}>
      <ResponsiveContainer>
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -10, bottom: 0 }}>
          <defs>
            <linearGradient id="rtFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={SERIES.blue} stopOpacity={0.18} />
              <stop offset="100%" stopColor={SERIES.blue} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="date" tickFormatter={shortDate} tick={AXIS} axisLine={false} tickLine={false} minTickGap={18} />
          <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v) => `${(v / 1000).toFixed(1)}s`} />
          <Tooltip content={<TooltipBox formatter={(v) => (v == null ? "—" : `${(v / 1000).toFixed(2)} s`)} />} cursor={{ stroke: "#cbd5e1" }} />
          <Area type="linear" animationDuration={400} dataKey="avg_response_ms" name="Avg response" stroke={SERIES.blue} strokeWidth={2} fill="url(#rtFill)" connectNulls activeDot={{ r: 4, strokeWidth: 2, stroke: "#fff" }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Magnitude by category: labelled horizontal bars in one hue (value + share shown as text). */
export function BarList({ items, color = SERIES.blue, format = (v) => v }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  const total = items.reduce((s, i) => s + i.value, 0) || 1;
  return (
    <div className="bar-list">
      {items.map((i) => (
        <div className="item" key={i.label} title={`${i.label}: ${format(i.value)} (${Math.round((i.value / total) * 100)}%)`}>
          <div className="top">
            <span>{i.label}</span>
            <span className="muted">{format(i.value)} · {Math.round((i.value / total) * 100)}%</span>
          </div>
          <div className="track"><div className="fill" style={{ width: `${(i.value / max) * 100}%`, background: i.color || color }} /></div>
        </div>
      ))}
    </div>
  );
}
