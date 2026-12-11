import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import {
  Activity, BarChart3, BookOpen, ClipboardList, CreditCard, FileSearch, Gauge, Headphones, History, Home, LifeBuoy,
  Lightbulb, Package, PhoneCall, RadioTower, ScrollText, ShieldCheck, Users, UserCog, FlaskConical,
} from "lucide-react";
import Layout from "./components/Layout";
import { HOME, RequireRole, useAuth } from "./lib/auth";
import { PageLoader } from "./components/ui";

const Landing = lazy(() => import("./pages/public/Landing"));
const Login = lazy(() => import("./pages/public/Login"));
const Register = lazy(() => import("./pages/public/Register"));

const CDashboard = lazy(() => import("./pages/customer/Dashboard"));
const CCall = lazy(() => import("./pages/customer/Call"));
const CPackages = lazy(() => import("./pages/customer/Packages"));
const CTransactions = lazy(() => import("./pages/customer/Transactions"));
const CComplaints = lazy(() => import("./pages/customer/Complaints"));
const CComplaintDetail = lazy(() => import("./pages/customer/ComplaintDetail"));
const CHistory = lazy(() => import("./pages/customer/History"));

const AgentConsole = lazy(() => import("./pages/agent/AgentConsole"));

const AOverview = lazy(() => import("./pages/admin/Overview"));
const AInspector = lazy(() => import("./pages/admin/Inspector"));
const AHealth = lazy(() => import("./pages/admin/Health"));
const ATickets = lazy(() => import("./pages/admin/Tickets"));
const ACustomers = lazy(() => import("./pages/admin/Customers"));
const AStaff = lazy(() => import("./pages/admin/Staff"));
const APackages = lazy(() => import("./pages/admin/Packages"));
const AKnowledge = lazy(() => import("./pages/admin/Knowledge"));
const AGaps = lazy(() => import("./pages/admin/Gaps"));
const AOutages = lazy(() => import("./pages/admin/Outages"));
const AAudit = lazy(() => import("./pages/admin/Audit"));
const AEvaluation = lazy(() => import("./pages/admin/Evaluation"));

const CUSTOMER_NAV = [
  { items: [
    { to: "/app", end: true, label: "Overview", icon: Home },
    { to: "/app/call", label: "Voice support", icon: PhoneCall },
    { to: "/app/packages", label: "Packages", icon: Package },
    { to: "/app/transactions", label: "Transactions", icon: CreditCard },
    { to: "/app/complaints", label: "Complaints", icon: LifeBuoy },
    { to: "/app/history", label: "Conversation history", icon: History },
  ] },
];
const AGENT_NAV = [{ items: [{ to: "/agent", label: "Support console", icon: Headphones }] }];
const ADMIN_NAV = [
  { label: "Insights", items: [
    { to: "/admin", end: true, label: "Analytics", icon: BarChart3 },
    { to: "/admin/inspector", label: "AI Decision Inspector", icon: FileSearch },
    { to: "/admin/evaluation", label: "AI evaluation", icon: FlaskConical },
    { to: "/admin/health", label: "Security & health", icon: Gauge },
  ] },
  { label: "Operations", items: [
    { to: "/admin/tickets", label: "Complaints", icon: ClipboardList },
    { to: "/admin/customers", label: "Customers", icon: Users },
    { to: "/admin/staff", label: "Agents & roles", icon: UserCog },
    { to: "/admin/outages", label: "Service notices", icon: RadioTower },
  ] },
  { label: "Catalog & knowledge", items: [
    { to: "/admin/packages", label: "Package catalog", icon: Package },
    { to: "/admin/knowledge", label: "Knowledge base", icon: BookOpen },
    { to: "/admin/gaps", label: "Knowledge gaps", icon: Lightbulb },
    { to: "/admin/audit", label: "Audit history", icon: ScrollText },
  ] },
];

function PublicOnly({ children }) {
  const { user } = useAuth();
  if (user === undefined) return <PageLoader />;
  if (user) return <Navigate to={HOME[user.role]} replace />;
  return children;
}

export default function App() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
        <Route path="/register" element={<PublicOnly><Register /></PublicOnly>} />

        <Route path="/app" element={<RequireRole role="customer"><Layout nav={CUSTOMER_NAV} sub="Customer support" /></RequireRole>}>
          <Route index element={<CDashboard />} />
          <Route path="call" element={<CCall />} />
          <Route path="packages" element={<CPackages />} />
          <Route path="transactions" element={<CTransactions />} />
          <Route path="complaints" element={<CComplaints />} />
          <Route path="complaints/:id" element={<CComplaintDetail />} />
          <Route path="history" element={<CHistory />} />
        </Route>

        <Route path="/agent" element={<RequireRole role="agent"><Layout nav={AGENT_NAV} sub="Agent workspace" /></RequireRole>}>
          <Route index element={<AgentConsole />} />
          <Route path="tickets/:id" element={<AgentConsole />} />
        </Route>

        <Route path="/admin" element={<RequireRole role="admin"><Layout nav={ADMIN_NAV} sub="Administration" /></RequireRole>}>
          <Route index element={<AOverview />} />
          <Route path="inspector" element={<AInspector />} />
          <Route path="evaluation" element={<AEvaluation />} />
          <Route path="health" element={<AHealth />} />
          <Route path="tickets" element={<ATickets />} />
          <Route path="customers" element={<ACustomers />} />
          <Route path="staff" element={<AStaff />} />
          <Route path="outages" element={<AOutages />} />
          <Route path="packages" element={<APackages />} />
          <Route path="knowledge" element={<AKnowledge />} />
          <Route path="gaps" element={<AGaps />} />
          <Route path="audit" element={<AAudit />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
function NotFound() {
  return (
    <div className="state" style={{ minHeight: "80vh" }}>
      <div className="state-icon"><Activity size={22} /></div>
      <h4>Page not found</h4>
      <a href="/">Go to the home page</a>
    </div>
  );
}
