import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { FilePlus2, Lightbulb } from "lucide-react";
import { api } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { relative, titleCase } from "../../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Segmented, Skeleton, useToast } from "../../components/ui";
import { PageHead } from "./common";

export default function Gaps() {
  const toast = useToast();
  const nav = useNavigate();
  const [status, setStatus] = useState("open");
  const { data, error, loading, reload } = useResource(`/api/admin/gaps?status=${status}`);
  const update = async (g, s) => {
    try { await api(`/api/admin/gaps/${g.id}`, { method: "PATCH", body: { status: s } }); toast(`Marked ${s}`, "success"); reload(true); }
    catch (e) { toast(e.message, "error"); }
  };
  return (
    <div>
      <PageHead title="Knowledge gaps" desc="Questions the assistant could not answer reliably, deduplicated and redacted. Nothing is published automatically.">
        <Segmented label="Gap status" value={status} onChange={setStatus}
          options={[{ value: "open", label: "Open" }, { value: "resolved", label: "Resolved" }, { value: "dismissed", label: "Dismissed" }]} />
      </PageHead>
      <Card>
        {error && <ErrorState error={error} onRetry={reload} />}
        {loading && !data && <div className="card-body col">{[1, 2, 3].map((i) => <Skeleton key={i} h={40} />)}</div>}
        {data && data.items.length === 0 && <EmptyState icon={Lightbulb} title={`No ${status} gaps`}>Gaps are recorded when retrieval confidence is too low to answer.</EmptyState>}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Sample question (redacted)</th><th>Category</th><th>Language</th><th>Occurrences</th><th>First seen</th><th>Last seen</th><th /></tr></thead>
              <tbody>{data.items.map((g) => (
                <tr key={g.id}>
                  <td className="small" dir="auto" style={{ maxWidth: 380 }}>{g.sample_query}</td>
                  <td className="small">{titleCase(g.category)}</td>
                  <td className="small">{{ en: "English", ur: "Urdu", roman_ur: "Roman Urdu" }[g.language] || g.language}</td>
                  <td><Badge tone={g.occurrences > 2 ? "red" : g.occurrences > 1 ? "amber" : ""}>{g.occurrences}</Badge></td>
                  <td className="small muted">{relative(g.first_seen_at)}</td><td className="small muted">{relative(g.last_seen_at)}</td>
                  <td>
                    <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
                      {status === "open" && <Button size="sm" icon={FilePlus2} onClick={() => nav(`/admin/knowledge?draft=${encodeURIComponent(g.sample_query)}`)}>Draft article</Button>}
                      {status !== "resolved" && <Button size="sm" variant="ghost" onClick={() => update(g, "resolved")}>Resolve</Button>}
                      {status !== "dismissed" && <Button size="sm" variant="ghost" onClick={() => update(g, "dismissed")}>Dismiss</Button>}
                      {status !== "open" && <Button size="sm" variant="ghost" onClick={() => update(g, "open")}>Reopen</Button>}
                    </div>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="tiny muted" style={{ marginTop: 10 }}>Drafted articles go through the normal review workflow; AI-generated text is never published as verified knowledge.</p>
    </div>
  );
}
