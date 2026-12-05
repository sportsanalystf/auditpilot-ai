import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, Bot, Check, FileText, Play, Scale } from "lucide-react";
import { api, day, getSession, humanize, money, when } from "../lib/api";
import { isActive, useEid, useHealth } from "../lib/hooks";
import { Alert, Badge, Button, Card, Empty, PageHeader, Spinner, Table, cx, inputCls, useAsync, useToast } from "../components/ui";
import { UploadBox } from "../components/Upload";

const RUN_TONE: Record<string, string> = { completed: "green", completed_with_gaps: "amber", failed: "red", running: "violet", queued: "violet", awaiting_input: "amber", stopped_limit: "amber", cancelled: "gray", interrupted: "gray" };
export { RUN_TONE };

export default function Workspace() {
  const eid = useEid();
  const nav = useNavigate();
  const toast = useToast();
  const health = useHealth();
  const s = getSession()!;
  const { data: e, error, reload } = useAsync(() => api.get(`/audits/${eid}`), [eid]);
  const { data: fs } = useAsync(() => api.get(`/audits/${eid}/findings`), [eid]);
  const { data: wp } = useAsync(() => api.get(`/audits/${eid}/workpaper`), [eid]);
  const [instr, setInstr] = useState("");
  const [busy, setBusy] = useState(false);

  if (error) return <Alert tone="red">{error}</Alert>;
  if (!e) return <Spinner />;

  const running = e.runs.find((r: any) => isActive(r.status) || r.status === "awaiting_input");
  const docs = e.documents.filter((d: any) => d.included);
  const findings: any[] = fs || [];
  const pending = findings.filter((f) => f.review_status === "pending").length;
  const w = wp?.workpaper;
  const lastAudit = e.runs.find((r: any) => r.run_type === "audit");
  const steps = [
    { label: "Scope defined", done: true, detail: `${e.department} · ${day(e.period_start)} → ${day(e.period_end)}` },
    { label: "Evidence attached", done: docs.length > 0, detail: `${docs.length} documents` },
    { label: "Plan approved", done: e.plan_status === "approved", detail: e.plan_status ? humanize(e.plan_status) : "Agent proposes on first run" },
    { label: "Procedures run", done: !!lastAudit && !["queued", "running", "awaiting_input"].includes(lastAudit.status), detail: lastAudit ? humanize(lastAudit.status) : "Not started" },
    { label: "Findings recorded", done: findings.length > 0, detail: `${findings.length} findings` },
    { label: "Findings reviewed", done: findings.length > 0 && pending === 0, detail: findings.length ? `${pending} pending` : "—" },
    { label: "Workpaper drafted", done: !!w, detail: w ? `v${w.version} · ${humanize(w.status)}` : "—" },
    { label: "Signed & approved", done: w?.status === "approved", detail: w?.preparer ? `Prepared by ${w.preparer}` : "—" },
  ];

  const start = async () => {
    setBusy(true);
    try {
      await api.post(`/audits/${eid}/run-agent`, { instruction: instr || null });
      toast("blue", "AI audit started. Follow it live in Agent activity.");
      nav(`/e/${eid}/agent`);
    } catch (err: any) { toast("red", err.message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader eyebrow={`${e.engagement_id} · ${e.organization}`} title={e.name} subtitle={e.objective}
        actions={<>
          <Button icon={FileText} onClick={() => nav(`/e/${eid}/workpaper`)}>Workpaper</Button>
          <Button variant="ai" icon={running ? Bot : Play} loading={busy} disabled={s.role !== "auditor" || !!running || !health?.api_key_configured}
            title={s.role !== "auditor" ? "Only the Auditor role can start an AI audit" : !health?.api_key_configured ? "Configure ANTHROPIC_API_KEY on the backend first" : undefined}
            onClick={running ? () => nav(`/e/${eid}/agent`) : start}>{running ? "Agent running…" : "Start AI audit"}</Button>
        </>} />

      {running && <div className="mb-4"><Alert tone="violet" title={`Agent run ${running.run_id} is ${humanize(running.status).toLowerCase()}`} action={<Button size="sm" onClick={() => nav(`/e/${eid}/agent`)}>Open activity</Button>}>
        {running.status === "awaiting_input" ? "The agent paused and is waiting for an auditor decision." : "The agent is working through the audit procedures."}</Alert></div>}
      {e.open_requests.length > 0 && !running && <div className="mb-4"><Alert tone="amber" title="Open agent questions">{e.open_requests.length} question(s) need an answer in Agent activity.</Alert></div>}

      {/* workflow */}
      <div className="mb-4 rounded-lg shadow-card overflow-hidden">
        <ol className="grid grid-cols-2 sm:grid-cols-4 2xl:grid-cols-8 gap-px bg-line">
          {steps.map((st, i) => (
            <li key={st.label} className="bg-white px-4 py-3">
              <div className="flex items-center gap-2">
                <span className={cx("h-5 w-5 rounded-full grid place-items-center text-[10px] font-semibold shrink-0", st.done ? "bg-ok text-white" : "bg-canvas text-ink-3 ring-1 ring-line")}>{st.done ? <Check className="h-3 w-3" /> : i + 1}</span>
                <span className="text-xs font-medium leading-tight">{st.label}</span>
              </div>
              <div className="text-[11px] text-ink-3 mt-1 truncate pl-7">{st.detail}</div>
            </li>
          ))}
        </ol>
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 space-y-4">
          <Card title="Run the AI audit" subtitle="Claude plans the audit, then calls backend tools. Every number comes from a tool; every finding cites evidence.">
            <ol className="text-sm text-ink-2 grid sm:grid-cols-2 gap-x-6 gap-y-1.5 mb-4">
              {["Proposes an audit plan and waits for your approval", "Searches policy (RAG) with effective dates and flags conflicts", "Runs deterministic audit tests and budget reconciliation",
                "Retrieves receipts, approvals and memos for each exception", "Asks you when evidence is missing or policies conflict", "Records findings for your review, then drafts the workpaper"].map((t, i) => (
                <li key={t} className="flex gap-2"><span className="text-ai font-semibold text-xs mt-0.5">{i + 1}</span>{t}</li>))}
            </ol>
            <label className="block text-xs font-medium text-ink-2 mb-1">Optional instruction to the agent</label>
            <textarea rows={2} className={inputCls} placeholder="e.g. Pay particular attention to lodging and conference travel." value={instr} onChange={(x) => setInstr(x.target.value)} />
            <div className="flex flex-wrap items-center gap-2 mt-3">
              <Button variant="ai" icon={Play} loading={busy} disabled={s.role !== "auditor" || !!running || !health?.api_key_configured} onClick={start}>Start AI audit</Button>
              {!health?.api_key_configured && <span className="text-xs text-warn">No API key configured on the backend. Agent runs are disabled; nothing is simulated.</span>}
              {s.role !== "auditor" && <span className="text-xs text-ink-3">Switch to the Auditor role to start a run.</span>}
              <span className="text-xs text-ink-3 ml-auto">Model {health?.model} · up to {health?.max_iterations} model calls · plan approval {health?.plan_approval_required ? "required" : "off"}</span>
            </div>
          </Card>

          {e.audit_plan && (
            <Card title="Audit plan" actions={<Badge tone={e.plan_status === "approved" ? "green" : e.plan_status === "rejected" ? "red" : "amber"}>{humanize(e.plan_status || "proposed")}</Badge>}>
              <p className="text-sm mb-3">{e.audit_plan.objective_summary}</p>
              <ol className="space-y-1.5 text-sm">{(e.audit_plan.procedures || []).map((p: any) => (
                <li key={p.step} className="flex gap-2"><span className="font-mono text-xs text-ink-3 mt-0.5 w-5">{p.step}.</span><div><span className="font-medium">{p.action}</span>{p.tool && <span className="font-mono text-[11px] text-ai ml-1.5">{p.tool}</span>}<div className="text-xs text-ink-3">{p.rationale}</div></div></li>))}
              </ol>
            </Card>
          )}

          <Card title="Upload evidence" subtitle="Receipts, invoices, ledgers, budgets, approval logs, memos.">
            <UploadBox eid={eid} onDone={() => reload()} />
          </Card>

          <Card title="AI run history" pad={false}>
            <Table rows={e.runs} empty="No agent runs yet." columns={[
              { key: "run_id", label: "Run", render: (r) => <Link to={`/e/${eid}/agent?run=${r.run_id}`} className="font-mono text-xs text-brand hover:underline">{r.run_id}</Link> },
              { key: "run_type", label: "Type", render: (r) => humanize(r.run_type) + (r.target_id ? ` · ${r.target_id}` : "") },
              { key: "status", label: "Status", render: (r) => <Badge tone={RUN_TONE[r.status] || "gray"}>{humanize(r.status)}</Badge> },
              { key: "started_at", label: "Started", render: (r) => <span className="text-xs">{when(r.started_at)}</span> },
              { key: "tool_calls", label: "Tools", className: "text-right tabular-nums" },
              { key: "tokens", label: "Tokens", className: "text-right tabular-nums", render: (r) => (r.input_tokens + r.output_tokens).toLocaleString() },
              { key: "cost_usd", label: "Cost", className: "text-right tabular-nums", render: (r) => `$${(r.cost_usd || 0).toFixed(3)}` },
            ]} />
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Engagement">
            <dl className="text-sm grid grid-cols-[110px_1fr] gap-y-2 gap-x-3">
              <dt className="text-ink-3">Department</dt><dd>{e.department}</dd>
              <dt className="text-ink-3">Period</dt><dd>{day(e.period_start)} → {day(e.period_end)} ({e.financial_year})</dd>
              <dt className="text-ink-3">Population</dt><dd>{e.population.transactions} transactions · {money(e.population.total_amount)}</dd>
              <dt className="text-ink-3">Auditor</dt><dd>{e.responsible_auditor || "—"}</dd>
              <dt className="text-ink-3">Manager</dt><dd>{e.audit_manager || "—"}</dd>
              <dt className="text-ink-3">Status</dt><dd><Badge tone="blue">{humanize(e.status)}</Badge></dd>
              <dt className="text-ink-3">Scope</dt><dd className="text-ink-2">{e.scope}</dd>
            </dl>
          </Card>

          {e.policy_conflicts?.length > 0 && (
            <Card title={<span className="flex items-center gap-1.5"><Scale className="h-4 w-4 text-warn" />Policy conflicts in this period</span>}>
              {e.policy_conflicts.map((c: any) => {
                const dec = e.policy_decisions?.[c.rule_key];
                return (
                  <div key={c.rule_key} className="text-sm">
                    <div className="font-medium">{humanize(c.rule_key)}</div>
                    <ul className="mt-1 space-y-0.5">{c.rules.map((r: any) => <li key={r.rule_id} className="text-xs text-ink-2">{r.policy_id} v{r.version} s.{r.section}: <b>{r.value} {r.unit}</b> <span className="text-ink-3">({r.effective_from} → {r.effective_to || "open"})</span></li>)}</ul>
                    {dec ? <div className="mt-2 text-xs text-ok flex gap-1"><Check className="h-3.5 w-3.5" />Auditor decision: {dec.label} ({dec.decided_by})</div>
                      : <div className="mt-2 text-xs text-warn flex gap-1"><AlertTriangle className="h-3.5 w-3.5" />Unresolved. The agent will ask you which rule applies.</div>}
                  </div>
                );
              })}
            </Card>
          )}

          <Card title="Evidence attached" actions={<Link to={`/e/${eid}/evidence`} className="text-xs text-brand hover:underline">Open repository</Link>}>
            {docs.length === 0 ? <Empty title="No evidence yet">Upload files or attach the organization's data.</Empty> : (
              <ul className="text-sm space-y-1">
                {Object.entries(docs.reduce((a: any, d: any) => ({ ...a, [d.document_type]: (a[d.document_type] || 0) + 1 }), {})).map(([k, v]: any) => (
                  <li key={k} className="flex justify-between"><span>{humanize(k)}</span><span className="tabular-nums text-ink-3">{v}</span></li>))}
              </ul>
            )}
            {e.documents.some((d: any) => d.flags && Object.keys(d.flags).length) && (
              <div className="mt-3"><Alert tone="amber">{e.documents.filter((d: any) => d.flags && Object.keys(d.flags).length).length} document(s) carry validation flags (duplicates, embedded instructions, unreadable).</Alert></div>
            )}
          </Card>

          <Card title="Approval & activity history" pad={false}>
            <ul className="divide-y divide-line max-h-80 overflow-y-auto scroll-thin">
              {e.approval_history.length === 0 && <li className="p-4 text-sm text-ink-3">No activity yet.</li>}
              {e.approval_history.map((a: any) => (
                <li key={a.id} className="px-4 py-2 text-xs"><span className="font-medium">{a.actor}</span> <span className="text-ink-3">({a.actor_role})</span> {humanize(a.action).toLowerCase()} <span className="font-mono">{a.object_id}</span><div className="text-ink-3">{when(a.created_at)}</div></li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
