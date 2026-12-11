import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { titleCase } from "../../lib/format";

const VARS = ["--chart-1", "--chart-2", "--chart-3", "--chart-4", "--chart-5", "--chart-6", "--line", "--muted", "--surface", "--ink", "--surface-2"];

function readVars() {
  const cs = getComputedStyle(document.documentElement);
  const out = {};
  VARS.forEach((v) => { out[v] = cs.getPropertyValue(v).trim() || "#888"; });
  return out;
}

/** Resolves theme CSS variables to concrete colours (SVG attributes cannot use var()). Re-reads on theme change. */
export function useChartColors() {
  const [c, setC] = useState(readVars);
  useEffect(() => {
    const obs = new MutationObserver(() => setC(readVars()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  return {
    series: [c["--chart-1"], c["--chart-2"], c["--chart-3"], c["--chart-4"], c["--chart-5"], c["--chart-6"]],
    grid: c["--line"], axis: c["--muted"], surface: c["--surface"], ink: c["--ink"], surface2: c["--surface-2"],
  };
}

export function tooltipStyle(col) {
  return { contentStyle: { background: col.surface, border: `1px solid ${col.grid}`, borderRadius: 10, color: col.ink, fontSize: 12.5 },
    itemStyle: { color: col.ink }, labelStyle: { color: col.axis, fontWeight: 600 }, cursor: { fill: col.surface2 } };
}

/** Visually hidden text alternative + optional visible table toggle for a chart. */
export function ChartAlt({ rows, label, valueKey = "count", labelKey }) {
  if (!rows?.length) return null;
  const text = rows.map((r) => `${titleCase(String(r[labelKey] ?? ""))}: ${r[valueKey]}`).join("; ");
  return <p className="sr-only">{label}: {text}</p>;
}

export function HBar({ rows, labelKey, valueKey = "count", label, onSelect, height }) {
  const col = useChartColors();
  const h = height || Math.max(160, rows.length * 34 + 30);
  return (
    <div style={{ width: "100%", height: h }} role="img" aria-label={label}>
      <ChartAlt rows={rows} label={label} labelKey={labelKey} valueKey={valueKey} />
      <ResponsiveContainer>
        <BarChart data={rows.map((r) => ({ ...r, _label: titleCase(String(r[labelKey] ?? "unknown")) }))} layout="vertical" margin={{ left: 8, right: 16, top: 4, bottom: 4 }}>
          <CartesianGrid horizontal={false} stroke={col.grid} />
          <XAxis type="number" allowDecimals={false} stroke={col.axis} fontSize={12} />
          <YAxis type="category" dataKey="_label" width={150} stroke={col.axis} fontSize={12} tickLine={false} />
          <Tooltip {...tooltipStyle(col)} />
          <Bar dataKey={valueKey} name="Count" fill={col.series[0]} radius={[0, 6, 6, 0]} cursor={onSelect ? "pointer" : undefined}
            onClick={onSelect ? (d) => onSelect(d[labelKey]) : undefined} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Donut({ rows, labelKey, valueKey = "count", label }) {
  const col = useChartColors();
  const data = rows.map((r) => ({ name: titleCase(String(r[labelKey] ?? "unknown")), value: r[valueKey] }));
  return (
    <div className="chart-box" role="img" aria-label={label}>
      <ChartAlt rows={rows} label={label} labelKey={labelKey} valueKey={valueKey} />
      <ResponsiveContainer>
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" innerRadius="55%" outerRadius="85%" paddingAngle={2} stroke={col.surface}>
            {data.map((_, i) => <Cell key={i} fill={col.series[i % col.series.length]} />)}
          </Pie>
          <Tooltip {...tooltipStyle(col)} />
          <Legend wrapperStyle={{ fontSize: 12, color: col.axis }} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

export function TrendLines({ rows, xKey, lines, label }) {
  const col = useChartColors();
  return (
    <div className="chart-box" role="img" aria-label={label}>
      <p className="sr-only">{label}: {rows.map((r) => `${r[xKey]} ${lines.map((l) => `${l.name} ${r[l.key] ?? 0}`).join(", ")}`).join("; ")}</p>
      <ResponsiveContainer>
        <LineChart data={rows} margin={{ left: 0, right: 16, top: 8, bottom: 4 }}>
          <CartesianGrid stroke={col.grid} vertical={false} />
          <XAxis dataKey={xKey} stroke={col.axis} fontSize={12} />
          <YAxis allowDecimals={false} stroke={col.axis} fontSize={12} width={44} />
          <Tooltip {...tooltipStyle(col)} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {lines.map((l, i) => (
            <Line key={l.key} type="monotone" dataKey={l.key} name={l.name} stroke={col.series[i % col.series.length]} strokeWidth={2.4} dot={{ r: 3 }} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function StackedBars({ rows, xKey, keys, label }) {
  const col = useChartColors();
  return (
    <div className="chart-box" role="img" aria-label={label}>
      <p className="sr-only">{label}: {rows.map((r) => `${r[xKey]}: ${keys.map((k) => `${k} ${r[k] ?? 0}`).join(", ")}`).join("; ")}</p>
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ left: 0, right: 16, top: 8, bottom: 4 }}>
          <CartesianGrid stroke={col.grid} vertical={false} />
          <XAxis dataKey={xKey} stroke={col.axis} fontSize={11} interval={0} tickFormatter={(v) => String(v).slice(0, 18)} />
          <YAxis allowDecimals={false} stroke={col.axis} fontSize={12} width={36} />
          <Tooltip {...tooltipStyle(col)} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {keys.map((k, i) => <Bar key={k} dataKey={k} name={titleCase(k)} stackId="a" fill={col.series[i % col.series.length]} />)}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function PageHead({ title, desc, children }) {
  return (
    <div className="page-head">
      <div>
        <h2>{title}</h2>
        {desc && <p>{desc}</p>}
      </div>
      {children && <div className="row wrap">{children}</div>}
    </div>
  );
}

export function JsonBlock({ value }) {
  if (value == null) return <span className="muted">–</span>;
  return (
    <pre style={{ margin: 0, padding: 12, background: "var(--surface-2)", border: "1px solid var(--line)", borderRadius: 10, fontSize: 12,
      overflowX: "auto", whiteSpace: "pre-wrap", wordBreak: "break-word", maxHeight: 320 }}>
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

/** Renders field errors from ApiError.fields. */
export const fieldErr = (err, name) => err?.fields?.[name];

export const DEPARTMENTS = [
  { value: "", label: "All departments" }, { value: "sim_security", label: "SIM & Security" }, { value: "billing", label: "Billing" },
  { value: "technical", label: "Technical Support" }, { value: "general", label: "General Support" },
];
export const TICKET_STATUSES = ["open", "waiting", "assigned", "in_progress", "awaiting_customer", "resolved", "closed", "reopened"];
export const PRIORITIES = ["critical", "high", "medium", "standard"];
export const LANGS = [{ value: "", label: "All languages" }, { value: "en", label: "English" }, { value: "ur", label: "Urdu" }, { value: "roman_ur", label: "Roman Urdu" }];
export const ACTION_TONE = {
  ANSWER: "green", CLARIFY: "", RECOMMEND: "blue", TROUBLESHOOT: "violet", EXECUTE_AUTHORIZED_OPERATION: "blue",
  CREATE_TICKET: "amber", ESCALATE: "red", REJECT_OUT_OF_SCOPE: "",
};
