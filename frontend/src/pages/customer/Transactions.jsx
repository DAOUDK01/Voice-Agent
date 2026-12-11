import { useState } from "react";
import { CreditCard } from "lucide-react";
import { qs } from "../../lib/api";
import { useResource } from "../../lib/hooks";
import { Badge, Card, EmptyState, ErrorState, Segmented, Skeleton } from "../../components/ui";
import { dateTime, rupees } from "../../lib/format";

const TYPES = [{ value: "", label: "All" }, { value: "package_purchase", label: "Packages" }, { value: "recharge", label: "Recharges" }, { value: "usage_charge", label: "Usage" }];
const LABEL = { package_purchase: "Package", recharge: "Recharge", usage_charge: "Usage", tax: "Tax" };

export default function Transactions() {
  const [type, setType] = useState("");
  const { data, error, loading, reload } = useResource(`/api/customer/transactions${qs({ type, limit: 100 })}`);
  return (
    <div>
      <div className="page-head">
        <div><h2>Transactions</h2><p>Every balance change on your account, with the balance after each one.</p></div>
        <Segmented label="Filter by type" value={type} onChange={setType} options={TYPES} />
      </div>
      <Card>
        {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <div className="card-body"><Skeleton h={240} /></div> :
          data.items.length === 0 ? <EmptyState icon={CreditCard} title="No transactions">Transactions appear here after recharges and activations.</EmptyState> : (
            <div className="table-wrap">
              <table className="table">
                <caption className="sr-only">Transaction history</caption>
                <thead><tr><th>Date (PKT)</th><th>Type</th><th>Description</th><th>Reference</th><th style={{ textAlign: "right" }}>Amount</th><th style={{ textAlign: "right" }}>Balance after</th></tr></thead>
                <tbody>
                  {data.items.map((t) => (
                    <tr key={t.id}>
                      <td className="small">{dateTime(t.created_at)}</td>
                      <td><Badge tone={t.amount_paisa > 0 ? "green" : ""}>{LABEL[t.type] || t.type}</Badge></td>
                      <td>{t.description}</td>
                      <td className="small muted num">{t.reference}</td>
                      <td className="num bold" style={{ textAlign: "right", color: t.amount_paisa > 0 ? "var(--green)" : undefined }}>{t.amount_paisa > 0 ? "+" : ""}{rupees(t.amount_paisa)}</td>
                      <td className="num" style={{ textAlign: "right" }}>{rupees(t.balance_after_paisa)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
      <p className="tiny muted" style={{ marginTop: 10 }}>Think a deduction is wrong? Tell the voice assistant or open a billing complaint; a billing specialist will review it with these records.</p>
    </div>
  );
}
