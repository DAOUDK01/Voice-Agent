import { useState } from "react";
import { Search } from "lucide-react";
import { qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { dateTime, titleCase } from "../../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Skeleton } from "../../components/ui";
import { JsonBlock, PageHead } from "./common";

export default function Audit() {
  const [q, setQ] = useState("");
  const [action, setAction] = useState("");
  const [open, setOpen] = useState(null);
  const { data, error, loading, reload } = useResource(`/api/admin/audit${qs({ action })}`);
  return (
    <div>
      <PageHead title="Audit history" desc="Sensitive and administrative actions. Details are redacted before storage." />
      <form className="row wrap" style={{ marginBottom: 14 }} onSubmit={(e) => { e.preventDefault(); setAction(q.trim()); }}>
        <div className="input-group" style={{ width: 320 }}>
          <Search size={16} aria-hidden />
          <input className="input" placeholder="Filter by action, e.g. package, kb, ticket" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter by action" />
        </div>
        <Button type="submit">Apply</Button>
        {action && <Button variant="ghost" onClick={() => { setQ(""); setAction(""); }}>Clear</Button>}
      </form>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3, 4, 5].map((i) => <Skeleton key={i} h={36} />)}</div>}
        {data && data.items.length === 0 && <EmptyState title="No audit events match">Try a different filter.</EmptyState>}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>When (PKT)</th><th>Actor</th><th>Role</th><th>Action</th><th>Target</th><th><span className="sr-only">Details</span></th></tr></thead>
              <tbody>{data.items.map((a) => [
                <tr key={a.id}>
                  <td className="small">{dateTime(a.created_at)}</td>
                  <td className="small">{a.actor || "System"}</td>
                  <td className="small">{titleCase(a.actor_role || "system")}</td>
                  <td><Badge tone={a.action.startsWith("security") ? "red" : a.action.startsWith("package") ? "blue" : ""}>{a.action}</Badge></td>
                  <td className="small">{a.target_type ? `${a.target_type} #${a.target_id ?? ""}` : "–"}</td>
                  <td>{Object.keys(a.details || {}).length > 0 && (
                    <Button size="sm" variant="ghost" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>{open === a.id ? "Hide" : "Details"}</Button>
                  )}</td>
                </tr>,
                open === a.id && <tr key={`${a.id}-d`}><td colSpan={6}><JsonBlock value={a.details} /></td></tr>,
              ])}</tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="tiny muted" style={{ marginTop: 10 }}>Showing the latest 200 matching events.</p>
    </div>
  );
}
