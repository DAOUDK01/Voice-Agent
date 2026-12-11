import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, CalendarClock, CreditCard, LifeBuoy, MessageSquare, Package, PhoneCall, Wallet, Wifi } from "lucide-react";
import { useResource } from "../../lib/hooks";
import { Badge, Button, Card, EmptyState, ErrorState, Meter, Skeleton, SkeletonCards } from "../../components/ui";
import { dateTime, mb, num, rupees, timeLeft } from "../../lib/format";

function Resource({ label, total, used, remaining, fmt, tone }) {
  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="row between">
        <span className="small bold">{label}</span>
        <span className="small num"><b>{fmt(remaining)}</b> <span className="muted">of {fmt(total)} left</span></span>
      </div>
      <Meter value={remaining} max={total} tone={tone} label={`${label}: ${fmt(remaining)} of ${fmt(total)} remaining`} />
      <span className="tiny muted num">{fmt(used)} used</span>
    </div>
  );
}

export default function Dashboard() {
  const { data, error, loading, reload } = useResource("/api/customer/summary");
  const tx = useResource("/api/customer/transactions?limit=5");
  const nav = useNavigate();
  if (error) return <ErrorState error={error} onRetry={reload} />;
  const first = data?.customer.full_name.split(" ")[0];
  const res = data?.resources;
  return (
    <div className="col" style={{ gap: 20 }}>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>{loading ? <Skeleton w={220} h={28} /> : `Hello, ${first}`}</h2>
          <p>{data ? `${data.customer.masked_phone} · Prepaid · ${data.account.city}` : " "}</p>
        </div>
      </div>

      <section className="card" style={{ padding: 24, background: "linear-gradient(120deg, var(--red) 0%, var(--red-600) 55%, #6d0010 130%)", color: "#fff", border: 0 }}>
        <div className="row between wrap" style={{ gap: 20 }}>
          <div className="col" style={{ gap: 6 }}>
            <span style={{ opacity: 0.85, fontWeight: 600 }}>Need help? Talk to our AI assistant</span>
            <h3 style={{ fontSize: 24, color: "#fff" }}>Voice support in English and Urdu</h3>
            <span style={{ opacity: 0.85 }} className="small">Check balance, compare and activate packages, fix network issues or reach a human agent.</span>
          </div>
          <Button size="lg" icon={PhoneCall} onClick={() => nav("/app/call")} style={{ background: "#fff", color: "var(--red-ink)", borderColor: "#fff" }}>Start voice call</Button>
        </div>
      </section>

      {loading ? <SkeletonCards n={4} h={110} /> : (
        <div className="grid cols-4">
          <div className="card kpi">
            <span className="kpi-label"><Wallet size={15} /> Available balance</span>
            <span className="kpi-value num">{data.account.balance_display}</span>
            <span className="kpi-foot">Sandbox prepaid balance</span>
          </div>
          <div className="card kpi">
            <span className="kpi-label"><Package size={15} /> Active packages</span>
            <span className="kpi-value num">{data.subscriptions.length}</span>
            <span className="kpi-foot">{data.subscriptions[0] ? `Next expiry: ${timeLeft(data.subscriptions[0].expires_at)}` : "No active package"}</span>
          </div>
          <Link to="/app/complaints" className="card kpi" style={{ color: "inherit", textDecoration: "none" }}>
            <span className="kpi-label"><LifeBuoy size={15} /> Open complaints</span>
            <span className="kpi-value num">{data.open_tickets}</span>
            <span className="kpi-foot">Track status and chat with agents</span>
          </Link>
          <div className="card kpi">
            <span className="kpi-label"><MessageSquare size={15} /> Unread notifications</span>
            <span className="kpi-value num">{data.notifications_unread}</span>
            <span className="kpi-foot">Use the bell at the top</span>
          </div>
        </div>
      )}

      <div className="grid cols-2">
        <Card title="Remaining resources" action={<Link to="/app/packages" className="small bold">Get more <ArrowRight size={13} /></Link>}>
          <div className="card-body col" style={{ gap: 18 }}>
            {loading ? <Skeleton h={160} /> : data.subscriptions.length === 0 ? (
              <EmptyState icon={Wifi} title="No active package" action={<Button variant="primary" size="sm" onClick={() => nav("/app/packages")}>Browse packages</Button>}>
                You're on standard rates. Activate a bundle to get data, minutes and SMS.
              </EmptyState>
            ) : (
              <>
                {res.data_mb.total > 0 && <Resource label="Mobile data" {...res.data_mb} fmt={mb} />}
                {res.onnet_minutes.total > 0 && <Resource label="Jazz minutes" {...res.onnet_minutes} fmt={num} tone="blue" />}
                {res.offnet_minutes.total > 0 && <Resource label="Other-network minutes" {...res.offnet_minutes} fmt={num} tone="violet" />}
                {res.sms.total > 0 && <Resource label="SMS" {...res.sms} fmt={num} tone="green" />}
              </>
            )}
          </div>
        </Card>

        <Card title="Active packages">
          <div className="card-body col">
            {loading ? <Skeleton h={160} /> : data.subscriptions.length === 0 ? <p className="muted small">No active packages.</p> : data.subscriptions.map((s) => (
              <div key={s.id} className="row between" style={{ padding: "10px 0", borderBottom: "1px solid var(--line)" }}>
                <div>
                  <div className="bold">{s.package_name}</div>
                  <div className="small muted row" style={{ gap: 6 }}><CalendarClock size={13} /> Expires {dateTime(s.expires_at)}</div>
                </div>
                <div className="col" style={{ alignItems: "flex-end", gap: 4 }}>
                  <Badge tone={new Date(s.expires_at) - Date.now() < 86400000 ? "amber" : "green"}>{timeLeft(s.expires_at)}</Badge>
                  <span className="tiny muted num">Paid {rupees(s.price_paisa)}</span>
                </div>
              </div>
            ))}
            <p className="tiny muted">Packages expire automatically at the end of their validity. Deactivation isn't offered in this service.</p>
          </div>
        </Card>
      </div>

      <Card title="Recent transactions" action={<Link to="/app/transactions" className="small bold">View all <ArrowRight size={13} /></Link>}>
        {tx.loading ? <div className="card-body"><Skeleton h={120} /></div> : tx.error ? <ErrorState error={tx.error} onRetry={tx.reload} /> :
          tx.data.items.length === 0 ? <EmptyState icon={CreditCard} title="No transactions yet" /> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Date</th><th>Description</th><th>Reference</th><th style={{ textAlign: "right" }}>Amount</th></tr></thead>
                <tbody>
                  {tx.data.items.map((t) => (
                    <tr key={t.id}>
                      <td className="small">{dateTime(t.created_at)}</td>
                      <td>{t.description}</td>
                      <td className="small muted num">{t.reference}</td>
                      <td className="num bold" style={{ textAlign: "right", color: t.amount_paisa < 0 ? "var(--ink)" : "var(--green)" }}>{rupees(t.amount_paisa)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
    </div>
  );
}
