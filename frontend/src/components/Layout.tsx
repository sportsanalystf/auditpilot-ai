import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, BarChart3, Bot, ChevronDown, ClipboardCheck, Coins, FileCheck2, FileSearch, FileText, FlaskConical, FolderKanban,
  LayoutDashboard, ListChecks, LogOut, Receipt, ScrollText, ShieldCheck, Menu, X,
} from "lucide-react";
import { api, getSession, ROLE_LABEL, setSession } from "../lib/api";
import { isActive, useAgentFeed, useEid, useHealth } from "../lib/hooks";
import { cx } from "./ui";
import { EvidenceProvider } from "./EvidenceViewer";

function Item({ to, icon: Icon, children, badge }: { to: string; icon: any; children: React.ReactNode; badge?: React.ReactNode }) {
  return (
    <NavLink to={to} end={to === "/"}
      className={({ isActive }) => cx("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition",
        isActive ? "bg-white/10 text-white font-medium" : "text-slate-300 hover:text-white hover:bg-white/5")}>
      <Icon className="h-4 w-4 shrink-0 opacity-80" /><span className="flex-1 truncate">{children}</span>{badge}
    </NavLink>
  );
}
const Group = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="mt-5"><div className="px-2.5 mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">{label}</div><div className="space-y-0.5">{children}</div></div>
);

export default function Layout() {
  const nav = useNavigate();
  const loc = useLocation();
  const eid = useEid();
  const session = getSession()!;
  const health = useHealth();
  const [audits, setAudits] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const feed = useAgentFeed(eid);
  useEffect(() => { api.get("/audits").then(setAudits).catch(() => {}); }, [loc.pathname]);
  useEffect(() => setOpen(false), [loc.pathname]);

  const current = audits.find((a) => a.engagement_id === eid);
  const pending = current?.pending_review || 0;
  const runStatus = feed.run?.status;
  const waiting = feed.requests.length;

  const switchEng = (id: string) => {
    if (loc.pathname.startsWith("/e/")) nav(loc.pathname.replace(`/e/${eid}`, `/e/${id}`));
    else nav(`/e/${id}/workspace`);
  };

  const sidebar = (
    <aside className="w-60 shrink-0 bg-ink text-white flex flex-col h-full">
      <div className="px-4 h-14 flex items-center gap-2 border-b border-white/10">
        <div className="h-7 w-7 rounded-md bg-white grid place-items-center"><ShieldCheck className="h-4 w-4 text-ink" /></div>
        <div className="leading-tight"><div className="text-sm font-semibold">AuditPilot AI</div><div className="text-[10px] text-slate-400">Audit → workpaper, human-approved</div></div>
      </div>
      <nav className="flex-1 overflow-y-auto px-2 py-3 scroll-thin">
        <div className="space-y-0.5">
          <Item to="/" icon={LayoutDashboard}>Dashboard</Item>
          <Item to="/engagements" icon={FolderKanban}>Engagements</Item>
        </div>
        <Group label={`Engagement · ${eid}`}>
          <Item to={`/e/${eid}/workspace`} icon={ClipboardCheck}>Audit workspace</Item>
          <Item to={`/e/${eid}/agent`} icon={Bot} badge={waiting ? <span className="h-2 w-2 rounded-full bg-amber-400" title="Agent waiting for you" /> : isActive(runStatus) ? <span className="h-2 w-2 rounded-full bg-violet-400 animate-pulse" /> : null}>Agent activity</Item>
          <Item to={`/e/${eid}/findings`} icon={ListChecks} badge={pending ? <span className="text-[10px] bg-white/15 rounded px-1.5">{pending}</span> : null}>Findings & review</Item>
          <Item to={`/e/${eid}/workpaper`} icon={FileText}>Workpaper</Item>
          <Item to={`/e/${eid}/signoff`} icon={FileCheck2}>Sign-off & report</Item>
        </Group>
        <Group label="Engagement data">
          <Item to={`/e/${eid}/evidence`} icon={FileSearch}>Evidence</Item>
          <Item to={`/e/${eid}/transactions`} icon={Receipt}>Transactions</Item>
          <Item to={`/e/${eid}/tests`} icon={FlaskConical}>Audit tests</Item>
        </Group>
        <Group label="Organization">
          <Item to="/policies" icon={ScrollText}>Policies</Item>
          <Item to="/analytics" icon={BarChart3}>Analytics & ROI</Item>
          <Item to="/usage" icon={Coins}>API usage</Item>
        </Group>
      </nav>
      <div className="px-4 py-3 border-t border-white/10 text-[11px] text-slate-400 leading-relaxed">
        Fictional demo data. AI drafts; auditors decide.
      </div>
    </aside>
  );

  return (
    <div className="h-full flex">
      <div className="hidden lg:flex">{sidebar}</div>
      {open && <div className="fixed inset-0 z-50 flex lg:hidden" onClick={() => setOpen(false)}><div onClick={(e) => e.stopPropagation()}>{sidebar}</div><div className="flex-1 bg-ink/40" /></div>}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-14 bg-white border-b border-line flex items-center gap-3 px-4">
          <button className="lg:hidden p-1.5 rounded hover:bg-canvas" onClick={() => setOpen(true)} aria-label="Menu">{open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</button>
          <div className="relative min-w-0">
            <select value={eid} onChange={(e) => switchEng(e.target.value)} aria-label="Engagement"
              className="appearance-none bg-canvas border border-line rounded-md pl-3 pr-8 py-1.5 text-sm font-medium max-w-[52vw] sm:max-w-md truncate focus:outline-none focus:ring-2 focus:ring-brand/30">
              {audits.map((a) => <option key={a.engagement_id} value={a.engagement_id}>{a.engagement_id} · {a.name}</option>)}
              {!audits.length && <option value={eid}>{eid}</option>}
            </select>
            <ChevronDown className="h-4 w-4 absolute right-2 top-2 text-ink-3 pointer-events-none" />
          </div>
          <div className="flex-1" />
          <button onClick={() => nav(`/e/${eid}/agent`)} className="hidden md:flex items-center gap-1.5 text-xs text-ink-2 rounded-md px-2 py-1 hover:bg-canvas">
            <Activity className={cx("h-3.5 w-3.5", isActive(runStatus) ? "text-ai animate-pulse" : waiting ? "text-warn" : "text-ink-3")} />
            {waiting ? "Agent waiting for your input" : isActive(runStatus) ? "Agent running" : runStatus ? `Last run: ${runStatus.replace(/_/g, " ")}` : "Agent idle"}
          </button>
          <span className={cx("hidden sm:inline-flex items-center gap-1.5 text-xs rounded-md px-2 py-1",
            health?.api_key_configured ? "text-ok" : "text-warn bg-warn-bg")} title={health?.model}>
            <span className={cx("h-1.5 w-1.5 rounded-full", health?.api_key_configured ? "bg-ok" : "bg-warn")} />
            {health?.status === "down" ? "Backend offline" : health?.api_key_configured ? `Claude connected · ${health.model}` : "No API key configured"}
          </span>
          <div className="flex items-center gap-2 pl-3 border-l border-line">
            <div className="text-right leading-tight hidden sm:block">
              <div className="text-xs font-medium">{session.name}</div>
              <div className="text-[11px] text-ink-3">{ROLE_LABEL[session.role]}</div>
            </div>
            <button title="Switch user / sign out" onClick={() => { setSession(null); nav("/login"); }} className="p-1.5 rounded hover:bg-canvas"><LogOut className="h-4 w-4 text-ink-3" /></button>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto scroll-thin">
          <div className="max-w-[1400px] mx-auto px-4 sm:px-6 py-6"><EvidenceProvider><Outlet /></EvidenceProvider></div>
        </main>
      </div>
    </div>
  );
}
