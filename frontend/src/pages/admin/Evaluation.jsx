import { FlaskConical } from "lucide-react";
import { useResource } from "../../lib/hooks";
import { titleCase } from "../../lib/format";
import { Alert, Badge, Card, EmptyState, ErrorState, SkeletonCards } from "../../components/ui";
import { JsonBlock, PageHead } from "./common";

const isRate = (k, v) => typeof v === "number" && v >= 0 && v <= 1 && /(accuracy|precision|recall|rate|rejection|recall_at|top1|f1|groundedness|wer)/i.test(k);

function fmt(k, v) {
  if (v == null) return "–";
  if (isRate(k, v)) return `${(v * 100).toFixed(1)}%`;
  if (typeof v === "number") return /ms$/i.test(k) ? `${Math.round(v)} ms` : Number.isInteger(v) ? v.toLocaleString() : v.toFixed(3);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

function Scalars({ obj }) {
  const entries = Object.entries(obj).filter(([, v]) => v == null || typeof v !== "object");
  if (!entries.length) return null;
  return (
    <div className="grid cols-4">
      {entries.map(([k, v]) => (
        <div key={k} className="card kpi" style={{ background: "var(--surface-2)" }}>
          <span className="kpi-label">{titleCase(k)}</span>
          <span className="kpi-value num" style={{ fontSize: 22 }}>{fmt(k, v)}</span>
        </div>
      ))}
    </div>
  );
}

function Table({ rows }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r).filter((k) => r[k] == null || typeof r[k] !== "object")))].slice(0, 9);
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr>{cols.map((c) => <th key={c}>{titleCase(c)}</th>)}</tr></thead>
        <tbody>{rows.slice(0, 60).map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className="small" dir="auto">{fmt(c, r[c])}</td>)}</tr>)}</tbody>
      </table>
      {rows.length > 60 && <p className="tiny muted" style={{ padding: 10 }}>Showing 60 of {rows.length} rows.</p>}
    </div>
  );
}

function Section({ name, value, depth = 0 }) {
  if (value == null || typeof value !== "object") return null;
  if (Array.isArray(value)) {
    if (value.length && typeof value[0] === "object") return <Table rows={value} />;
    return <p className="small">{value.join(", ")}</p>;
  }
  const nested = Object.entries(value).filter(([, v]) => v && typeof v === "object");
  return (
    <div className="col" style={{ gap: 14 }}>
      <Scalars obj={value} />
      {nested.map(([k, v]) => (
        depth < 2 ? (
          <div key={k}>
            <div className="section-title" style={{ marginBottom: 8 }}>{titleCase(k)}</div>
            <Section name={k} value={v} depth={depth + 1} />
          </div>
        ) : <details key={k}><summary className="small bold">{titleCase(k)}</summary><JsonBlock value={v} /></details>
      ))}
    </div>
  );
}

export default function Evaluation() {
  const { data, error, loading, reload } = useResource("/api/admin/evaluation");
  return (
    <div>
      <PageHead title="AI evaluation" desc="Measured offline on labelled test sets. These are not live production statistics." />
      {error && <Card><ErrorState error={error} onRetry={reload} /></Card>}
      {loading && !data && <SkeletonCards n={3} />}
      {data && !data.available && (
        <Card>
          <EmptyState icon={FlaskConical} title="No evaluation results yet">
            Run the evaluation suite from the backend folder: <code>python evaluation/run_all.py</code>. Results are written to
            <code> evaluation/results/latest.json</code> and appear here. Nothing is shown until a real run has completed.
          </EmptyState>
        </Card>
      )}
      {data?.available && (
        <div className="col" style={{ gap: 18 }}>
          <Alert tone="blue" icon={FlaskConical}>
            Measured offline on a labelled test set{data.generated ? ` · generated ${data.generated}` : ""}. Live operational rates are on the Analytics page.
            {data.environment && <> · Environment: {typeof data.environment === "object" ? Object.entries(data.environment).map(([k, v]) => `${k}: ${v}`).join(", ") : data.environment}</>}
          </Alert>
          {Object.entries(data).filter(([k, v]) => !["available", "generated", "environment"].includes(k) && v && typeof v === "object").map(([k, v]) => (
            <Card key={k} title={titleCase(k)} action={v.n != null ? <Badge>n = {v.n}</Badge> : null}>
              <div className="card-body"><Section name={k} value={v} /></div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
