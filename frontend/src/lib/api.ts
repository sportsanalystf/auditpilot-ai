// Thin fetch wrapper. The API key never touches the browser: all Claude calls happen on the backend.
export type Role = "auditor" | "audit_manager" | "finance_manager" | "administrator";
export const ROLE_LABEL: Record<Role, string> = {
  auditor: "Auditor", audit_manager: "Audit Manager", finance_manager: "Finance Manager", administrator: "Administrator",
};

export function getSession(): { name: string; role: Role } | null {
  try { const s = localStorage.getItem("ap_session"); return s ? JSON.parse(s) : null; } catch { return null; }
}
export function setSession(s: { name: string; role: Role } | null) {
  try { s ? localStorage.setItem("ap_session", JSON.stringify(s)) : localStorage.removeItem("ap_session"); } catch { /* ignore */ }
}

export class ApiError extends Error {
  status: number; code?: string;
  constructor(status: number, message: string, code?: string) { super(message); this.status = status; this.code = code; }
}

function headers(extra: Record<string, string> = {}) {
  const s = getSession();
  return { ...(s ? { "X-User-Name": s.name, "X-User-Role": s.role } : {}), ...extra };
}

async function handle(r: Response) {
  if (r.ok) {
    const ct = r.headers.get("content-type") || "";
    return ct.includes("application/json") ? r.json() : r;
  }
  let msg = `Request failed (${r.status})`, code: string | undefined;
  try {
    const j = await r.json();
    const d = j.detail;
    if (typeof d === "string") msg = d;
    else if (d?.message) { msg = d.message; code = d.code; }
    else if (Array.isArray(d)) msg = d.map((x: any) => `${(x.loc || []).slice(1).join(".")}: ${x.msg}`).join("; ");
  } catch { /* not json */ }
  throw new ApiError(r.status, msg, code);
}

export const api = {
  get: (p: string) => fetch(`/api${p}`, { headers: headers() }).then(handle),
  post: (p: string, body?: any) => fetch(`/api${p}`, { method: "POST", headers: headers({ "Content-Type": "application/json" }), body: JSON.stringify(body ?? {}) }).then(handle),
  patch: (p: string, body?: any) => fetch(`/api${p}`, { method: "PATCH", headers: headers({ "Content-Type": "application/json" }), body: JSON.stringify(body ?? {}) }).then(handle),
  upload: (p: string, form: FormData) => fetch(`/api${p}`, { method: "POST", headers: headers(), body: form }).then(handle),
  download: async (p: string, filename: string) => {
    const r = await fetch(`/api${p}`, { headers: headers() });
    if (!r.ok) await handle(r);
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  },
};

export const money = (n: number | null | undefined) =>
  n === null || n === undefined || isNaN(n as any) ? "—" : `$${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const money0 = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `$${Math.round(Number(n)).toLocaleString()}`);
export const when = (s?: string | null) => (s ? new Date(s).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "—");
export const day = (s?: string | null) => (s ? s.slice(0, 10) : "—");
export const humanize = (s?: string | null) => (s ? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "—");
