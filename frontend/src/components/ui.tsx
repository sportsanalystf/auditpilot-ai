import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";

export function cx(...c: (string | false | null | undefined)[]) { return c.filter(Boolean).join(" "); }

export function Button({ variant = "secondary", size = "md", loading, icon: Icon, children, className, ...p }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" | "ai"; size?: "sm" | "md"; loading?: boolean; icon?: any }) {
  const v = {
    primary: "bg-ink text-white hover:bg-ink-2 border-ink",
    secondary: "bg-white text-ink border-line hover:border-ink-3/40 hover:bg-canvas",
    ghost: "bg-transparent border-transparent text-ink-2 hover:bg-canvas",
    danger: "bg-white text-bad border-line hover:bg-bad-bg hover:border-bad/30",
    ai: "bg-ai text-white border-ai hover:bg-violet-800",
  }[variant];
  return (
    <button {...p} disabled={p.disabled || loading}
      className={cx("inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm", v, className)}>
      {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : Icon ? <Icon className="h-3.5 w-3.5" /> : null}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className, pad = true, subtitle }: { title?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; pad?: boolean; subtitle?: React.ReactNode }) {
  return (
    <section className={cx("bg-white rounded-lg shadow-card min-w-0", className)}>
      {(title || actions) && (
        <header className="flex items-center gap-3 px-4 py-3 border-b border-line">
          <div className="min-w-0 flex-1">
            {title && <h2 className="text-[13px] font-semibold text-ink truncate">{title}</h2>}
            {subtitle && <p className="text-xs text-ink-3 mt-0.5">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-2 flex-wrap justify-end">{actions}</div>}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

const TONES: Record<string, string> = {
  green: "bg-ok-bg text-ok ring-ok/20", amber: "bg-warn-bg text-warn ring-warn/20", red: "bg-bad-bg text-bad ring-bad/20",
  blue: "bg-brand-50 text-brand-700 ring-brand/20", gray: "bg-canvas text-ink-2 ring-ink/10", violet: "bg-ai-bg text-ai ring-ai/20", navy: "bg-ink text-white ring-ink",
};
export function Badge({ tone = "gray", children, className, title }: { tone?: string; children: React.ReactNode; className?: string; title?: string }) {
  return <span title={title} className={cx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset whitespace-nowrap", TONES[tone] || TONES.gray, className)}>{children}</span>;
}

export const SUPPORT: Record<string, [string, string]> = {
  supported: ["green", "Supported"], partially_supported: ["amber", "Partially supported"], unsupported: ["red", "Unsupported"],
  conflicting: ["red", "Conflicting evidence"], requires_review: ["amber", "Requires auditor review"], auditor_attested: ["blue", "Auditor attested"],
};
export const CLASS: Record<string, [string, string]> = {
  verified_exception: ["red", "Verified exception"], potential_exception: ["amber", "Potential exception"], insufficient_evidence: ["violet", "Insufficient evidence"],
  no_exception: ["green", "No exception identified"], conflicting_evidence: ["red", "Conflicting evidence"], requires_auditor_decision: ["blue", "Requires auditor decision"],
};
export const REVIEW: Record<string, [string, string]> = {
  pending: ["gray", "Pending review"], accepted: ["green", "Accepted"], rejected: ["red", "Rejected"], edited: ["blue", "Edited & accepted"],
  needs_investigation: ["amber", "Investigation requested"], needs_evidence: ["violet", "Evidence requested"],
};
export const SEVERITY: Record<string, string> = { high: "red", medium: "amber", low: "gray" };

export function Pill({ map, value }: { map: Record<string, [string, string]>; value?: string }) {
  const m = (value && map[value]) || ["gray", value ? value.replace(/_/g, " ") : "—"];
  return <Badge tone={m[0]}>{m[1]}</Badge>;
}

export function Spinner({ label }: { label?: string }) {
  return <div className="flex items-center gap-2 text-sm text-ink-3 py-6 justify-center"><Loader2 className="h-4 w-4 animate-spin" />{label || "Loading…"}</div>;
}

export function Empty({ icon: Icon = Info, title, children, action }: { icon?: any; title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center py-10 px-6">
      <div className="h-10 w-10 rounded-full bg-canvas grid place-items-center mb-3"><Icon className="h-5 w-5 text-ink-3" /></div>
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {children && <p className="text-sm text-ink-3 mt-1 max-w-md">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Alert({ tone = "blue", title, children, action }: { tone?: "blue" | "amber" | "red" | "green" | "violet"; title?: React.ReactNode; children?: React.ReactNode; action?: React.ReactNode }) {
  const Icon = { blue: Info, amber: AlertTriangle, red: XCircle, green: CheckCircle2, violet: Info }[tone];
  const c = { blue: "bg-brand-50 text-brand-900 ring-brand/15", amber: "bg-warn-bg text-amber-900 ring-warn/20", red: "bg-bad-bg text-red-900 ring-bad/20",
    green: "bg-ok-bg text-green-900 ring-ok/20", violet: "bg-ai-bg text-violet-900 ring-ai/20" }[tone];
  return (
    <div className={cx("rounded-md ring-1 ring-inset px-3 py-2.5 text-sm flex gap-2.5 items-start", c)}>
      <Icon className="h-4 w-4 mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">{title && <div className="font-semibold">{title}</div>}{children && <div className={title ? "mt-0.5" : ""}>{children}</div>}</div>
      {action}
    </div>
  );
}

export function Kpi({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "red" | "amber" | "green" }) {
  return (
    <div className="bg-white rounded-lg shadow-card px-4 py-3 min-w-0">
      <div className="text-[11px] uppercase tracking-wide text-ink-3 font-medium">{label}</div>
      <div className={cx("text-xl font-semibold mt-1 tabular-nums", tone === "red" && "text-bad", tone === "amber" && "text-warn", tone === "green" && "text-ok")}>{value}</div>
      {hint && <div className="text-xs text-ink-3 mt-0.5">{hint}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, eyebrow }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; eyebrow?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-3 mb-5">
      <div className="min-w-0 flex-1">
        {eyebrow && <div className="text-xs font-medium text-brand mb-1">{eyebrow}</div>}
        <h1 className="text-xl font-semibold text-ink tracking-tight">{title}</h1>
        {subtitle && <p className="text-sm text-ink-3 mt-1 max-w-3xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex gap-2 flex-wrap">{actions}</div>}
    </div>
  );
}

export function Table({ columns, rows, onRow, empty, dense, selected }: { columns: { key: string; label: React.ReactNode; className?: string; render?: (r: any) => React.ReactNode }[]; rows: any[]; onRow?: (r: any) => void; empty?: React.ReactNode; dense?: boolean; selected?: (r: any) => boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wide text-ink-3 border-b border-line">
            {columns.map((c) => <th key={c.key} className={cx("font-medium px-3 py-2 whitespace-nowrap", c.className)}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={columns.length} className="px-3 py-8 text-center text-ink-3 text-sm">{empty || "Nothing to show."}</td></tr>}
          {rows.map((r, i) => (
            <tr key={r.id || r.transaction_id || r.finding_id || i} onClick={onRow ? () => onRow(r) : undefined}
              className={cx("border-b border-line last:border-0", onRow && "cursor-pointer hover:bg-canvas", selected?.(r) && "bg-brand-50")}>
              {columns.map((c) => <td key={c.key} className={cx("px-3 align-top", dense ? "py-1.5" : "py-2.5", c.className)}>{c.render ? c.render(r) : r[c.key] ?? "—"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide, footer }: { open: boolean; onClose: () => void; title: React.ReactNode; children: React.ReactNode; wide?: boolean; footer?: React.ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-4 pt-[6vh] bg-ink/30" onMouseDown={onClose}>
      <div className={cx("bg-white rounded-lg shadow-xl w-full flex flex-col max-h-[88vh]", wide ? "max-w-5xl" : "max-w-xl")} onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center px-4 py-3 border-b border-line">
          <h2 className="text-sm font-semibold flex-1 min-w-0 truncate">{title}</h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-canvas" aria-label="Close"><X className="h-4 w-4" /></button>
        </header>
        <div className="p-4 overflow-y-auto">{children}</div>
        {footer && <footer className="px-4 py-3 border-t border-line flex justify-end gap-2">{footer}</footer>}
      </div>
    </div>
  );
}

export function Drawer({ open, onClose, title, children, width = "max-w-2xl" }: { open: boolean; onClose: () => void; title: React.ReactNode; children: React.ReactNode; width?: string }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/20" onMouseDown={onClose}>
      <div className={cx("bg-white h-full w-full shadow-xl flex flex-col", width)} onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center px-5 py-3 border-b border-line">
          <h2 className="text-sm font-semibold flex-1 min-w-0 truncate">{title}</h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-canvas" aria-label="Close"><X className="h-4 w-4" /></button>
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: React.ReactNode }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="flex gap-1 border-b border-line mb-4 overflow-x-auto">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
          className={cx("px-3 py-2 text-sm -mb-px border-b-2 whitespace-nowrap", value === t.key ? "border-ink text-ink font-medium" : "border-transparent text-ink-3 hover:text-ink")}>{t.label}</button>
      ))}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-ink-2">{label}</span>
      <div className="mt-1">{children}</div>
      {hint && <span className="text-xs text-ink-3 mt-1 block">{hint}</span>}
    </label>
  );
}
export const selectCls = "w-auto rounded-md border border-line bg-white px-2.5 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-brand/30 focus:border-brand";
export const inputCls = "w-full rounded-md border border-line bg-white px-2.5 py-1.5 text-sm text-ink placeholder:text-ink-3/70 focus:outline-none focus:ring-2 focus:ring-brand/30 focus:border-brand";

// ---------------------------------------------------------------------------------------------- toasts
type Toast = { id: number; tone: "green" | "red" | "blue" | "amber"; text: string };
const ToastCtx = createContext<(tone: Toast["tone"], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((tone: Toast["tone"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, tone, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), tone === "red" ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 max-w-sm">
        {items.map((t) => <Alert key={t.id} tone={t.tone}>{t.text}</Alert>)}
      </div>
    </ToastCtx.Provider>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => {
    setLoading(true);
    return fn().then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message)).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}
