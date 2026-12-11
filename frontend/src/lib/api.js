// API client: same-origin cookies + CSRF header on state-changing requests.
let csrfToken = null;
export const setCsrf = (t) => { csrfToken = t; };

export class ApiError extends Error {
  constructor(message, status, code, fields, extra) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields || {};
    this.extra = extra || {};
  }
}

export async function api(path, { method = "GET", body, form, signal, raw = false } = {}) {
  const headers = {};
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, credentials: "same-origin", signal });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError("We couldn't reach the server. Check your connection and try again.", 0, "network_error");
  }
  if (raw) {
    if (!res.ok) {
      const data = await res.json().catch(() => null);
      throw new ApiError(data?.error?.message || `Request failed (${res.status})`, res.status, data?.error?.code);
    }
    return res;
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error || {};
    if (res.status === 401 && err.code === "unauthenticated") window.dispatchEvent(new Event("auth:expired"));
    const { code, message, fields, ...extra } = err;
    throw new ApiError(message || `Request failed (${res.status})`, res.status, code, fields, extra);
  }
  return data;
}

export const qs = (params) => {
  const p = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== "" && v != null) p.set(k, v); });
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const uid = () => (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : `${Date.now()}${Math.random().toString(36).slice(2)}`);
