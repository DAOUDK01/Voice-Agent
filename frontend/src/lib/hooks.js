import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Load a resource; returns {data, error, loading, reload, setData}. */
export function useResource(path, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const ctrl = useRef(null);
  const load = useCallback(async (silent = false) => {
    if (!path) return;
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    if (!silent) setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await api(path, { signal: c.signal });
      setState({ data, error: null, loading: false });
    } catch (e) {
      if (e.name !== "AbortError") setState((s) => ({ ...s, error: e, loading: false }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); return () => ctrl.current?.abort(); }, [load]);
  return { ...state, reload: load, setData: (d) => setState((s) => ({ ...s, data: typeof d === "function" ? d(s.data) : d })) };
}

/** Run fn every `ms` while the tab is visible. fn may be async. */
export function useInterval(fn, ms, enabled = true) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    if (!enabled || !ms) return undefined;
    let stopped = false;
    let timer;
    const tick = async () => {
      if (stopped) return;
      if (document.visibilityState === "visible") {
        try { await saved.current(); } catch { /* surfaced by caller */ }
      }
      if (!stopped) timer = setTimeout(tick, ms);
    };
    timer = setTimeout(tick, ms);
    return () => { stopped = true; clearTimeout(timer); };
  }, [ms, enabled]);
}

export function useOnline() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  return online;
}
