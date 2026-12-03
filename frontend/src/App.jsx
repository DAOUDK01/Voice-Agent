import { Suspense, createContext, lazy, useContext, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api, auth } from "./api";
const AdminLayout = lazy(() => import("./pages/admin/AdminLayout"));
const Analytics = lazy(() => import("./pages/admin/Analytics"));
const Calls = lazy(() => import("./pages/admin/Calls"));
const Dashboard = lazy(() => import("./pages/admin/Dashboard"));
const KnowledgeBase = lazy(() => import("./pages/admin/KnowledgeBase"));
const Login = lazy(() => import("./pages/admin/Login"));
const Settings = lazy(() => import("./pages/admin/Settings"));
const Tickets = lazy(() => import("./pages/admin/Tickets"));
import CustomerCall from "./pages/CustomerCall";
import { Loading } from "./components/ui";

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = checking
  useEffect(() => {
    if (!auth.token) { setUser(null); return; }
    api("/api/auth/me").then((r) => setUser(r.user)).catch(() => { auth.clear(); setUser(null); });
    const onLogout = () => setUser(null);
    window.addEventListener("voicedesk:logout", onLogout);
    return () => window.removeEventListener("voicedesk:logout", onLogout);
  }, []);
  const login = (token, u) => { auth.set(token); setUser(u); };
  const logout = () => { auth.clear(); setUser(null); };
  return <AuthCtx.Provider value={{ user, login, logout }}>{children}</AuthCtx.Provider>;
}

function RequireAdmin({ children }) {
  const { user } = useAuth();
  const loc = useLocation();
  if (user === undefined) return <Loading />;
  if (!user) return <Navigate to="/admin/login" replace state={{ from: loc.pathname }} />;
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<CustomerCall />} />
        <Route path="/admin/login" element={<Login />} />
        <Route path="/admin" element={<RequireAdmin><AdminLayout /></RequireAdmin>}>
          <Route index element={<Dashboard />} />
          <Route path="calls" element={<Calls />} />
          <Route path="knowledge" element={<KnowledgeBase />} />
          <Route path="tickets" element={<Tickets />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </AuthProvider>
  );
}
