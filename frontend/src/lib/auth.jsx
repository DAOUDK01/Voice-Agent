import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, setCsrf } from "./api";
import { PageLoader } from "../components/ui";

const AuthCtx = createContext(null);
export const HOME = { customer: "/app", agent: "/agent", admin: "/admin" };

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = loading

  const refresh = useCallback(async () => {
    try {
      const r = await api("/api/auth/me");
      setCsrf(r.csrf_token || null);
      setUser(r.user || null);
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const onExpired = () => { setCsrf(null); setUser(null); };
    window.addEventListener("auth:expired", onExpired);
    return () => window.removeEventListener("auth:expired", onExpired);
  }, []);

  const accept = (r) => { setCsrf(r.csrf_token); setUser(r.user); return r.user; };
  const login = async (phone, password) => accept(await api("/api/auth/login", { method: "POST", body: { phone, password } }));
  const register = async (data) => accept(await api("/api/auth/register", { method: "POST", body: data }));
  const logout = async () => {
    window.dispatchEvent(new Event("app:logout")); // stops any audio/mic before the session ends
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* already signed out */ }
    setCsrf(null);
    setUser(null);
  };
  return <AuthCtx.Provider value={{ user, login, register, logout, refresh }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);

export function RequireRole({ role, children }) {
  const { user } = useAuth();
  const loc = useLocation();
  if (user === undefined) return <PageLoader />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (user.role !== role) return <Navigate to={HOME[user.role]} replace />;
  return children;
}
