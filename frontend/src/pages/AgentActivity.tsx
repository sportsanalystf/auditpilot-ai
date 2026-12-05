import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertOctagon, AlertTriangle, Bot, CheckCircle2, ChevronRight, CircleStop, ClipboardList, FileText, Flag, Hand, Loader2, MessageSquare, Play, Scale, UploadCloud, Wrench, XCircle,
} from "lucide-react";
import { api, getSession, humanize, when } from "../lib/api";
import { AgentEvent, HumanRequest, isActive, useAgentFeed, useEid, useHealth } from "../lib/hooks";
import { Alert, Badge, Button, Card, Empty, PageHeader, cx, inputCls, selectCls, useAsync, useToast } from "../components/ui";
import { UploadBox } from "../components/Upload";
import { Md } from "../components/Md";
import { Cite } from "../components/EvidenceViewer";
import { RUN_TONE } from "./Workspace";

const STYLE: Record<string, { icon: any; ring: string; label: string }> = {
  run_started: { icon: Play, ring: "bg-ink text-white", label: "Run" },
  reasoning: { icon: Bot, ring: "bg-ai text-white", label: "Agent reasoning" },
  plan: { icon: ClipboardList, ring: "bg-ai text-white", label: "Plan" },
  tool_call: { icon: Wrench, ring: "bg-white text-ink ring-1 ring-line", label: "Tool call" },
  human_request: { icon: Hand, ring: "bg-warn text-white", label: "Needs auditor" },
  human_response: { icon: MessageSquare, ring: "bg-brand text-white", label: "Auditor" },
  finding_recorded: { icon: Flag, ring: "bg-ok text-white", label: "Output" },
  workpaper_generated: { icon: FileText, ring: "bg-ok text-white", label: "Output" },
  warning: { icon: AlertTriangle, ring: "bg-warn-bg text-warn ring-1 ring-warn/30", label: "Warning" },
};
const endStyle = (t: string) => t.includes("failed") || t.includes("cancel") ? { icon: XCircle, ring: "bg-bad text-white", label: "Stopped" } :
  t.includes("limit") || t.includes("gaps") ? { icon: AlertOctagon, ring: "bg-warn text-white", label: "Stopped" } : { icon: CheckCircle2, ring: "bg-ok text-white", label: "Done" };

function Json({ v }: { v: any }) {
  return <pre className="mono text-[11px] bg-canvas rounded p-2.5 overflow-auto max-h-72 whitespace-pre-wrap break-words">{JSON.stringify(v, null, 2)}</pre>;
}

function EventRow({ e }: { e: AgentEvent }) {
  const [open, setOpen] = useState(false);
  const st = STYLE[e.event_type] || (e.event_type.startsWith("run_") ? endStyle(e.event_type) : { icon: ChevronRight, ring: "bg-canvas text-ink-3", label: humanize(e.event_type) });
  const Icon = e.status === "running" ? Loader2 : st.icon;
  const isTool = e.event_type === "tool_call";
  const refs: string[] = isTool ? (e.payload?.input?.evidence_refs || []) : [];
  return (
    <li className="relative pl-10 pb-4">
      <span className="absolute left-[13px] top-7 bottom-0 w-px bg-line" />
      <span className={cx("absolute left-0 top-0.5 h-7 w-7 rounded-full grid place-items-center", e.status === "error" ? "bg-bad text-white" : st.ring)}>
        <Icon className={cx("h-3.5 w-3.5", e.status === "running" && "animate-spin")} />
      </span>
      <div className={cx("rounded-lg px-3 py-2",
        e.event_type === "reasoning" && "bg-ai-bg ring-1 ring-ai/15",
        e.event_type === "human_request" && "bg-warn-bg ring-1 ring-warn/20",
        e.event_type === "human_response" && "bg-brand-50 ring-1 ring-brand/15",
        isTool && "bg-white ring-1 ring-line",
        e.status === "error" && "bg-bad-bg ring-1 ring-bad/20",
        (e.event_type === "finding_recorded" || e.event_type === "workpaper_generated") && "bg-ok-bg ring-1 ring-ok/15")}>
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[10px] uppercase tracking-wide font-semibold text-ink-3">{st.label}</span>
          <span className="text-sm font-medium">{e.title}</span>
          {isTool && e.tool_name && <span className="font-mono text-[11px] text-ai">{e.tool_name}()</span>}
          {e.status === "error" && <Badge tone="red">error</Badge>}
          {e.status === "waiting" && <Badge tone="amber">waiting</Badge>}
          <span className="ml-auto text-[11px] text-ink-3 tabular-nums">{when(e.created_at)}{e.duration_ms ? ` · ${(e.duration_ms / 1000).toFixed(1)}s` : ""}</span>
        </div>
        {e.detail && <Md text={e.detail} className={cx("text-sm mt-1 leading-relaxed space-y-0.5", e.event_type === "reasoning" ? "text-violet-950" : "text-ink-2")} />}
        {refs.length > 0 && <div className="flex flex-wrap gap-1 mt-1.5">{refs.slice(0, 8).map((r) => <Cite key={r} r={r} compact />)}</div>}
        {e.payload && (isTool || e.event_type === "plan") && (
          <button onClick={() => setOpen(!open)} className="text-[11px] text-brand mt-1.5 hover:underline">{open ? "Hide" : "Show"} {isTool ? "tool input & output" : "plan details"}</button>
        )}
        {open && (isTool ? (
          <div className="grid md:grid-cols-2 gap-2 mt-2">
            <div><div className="text-[10px] uppercase text-ink-3 mb-1">Input (validated)</div><Json v={e.payload.input} /></div>
            <div><div className="text-[10px] uppercase text-ink-3 mb-1">Output (from backend)</div>{e.payload.output !== undefined ? <Json v={e.payload.output} /> : <div className="text-xs text-ink-3">Running…</div>}</div>
          </div>
        ) : <div className="mt-2"><Json v={e.payload} /></div>)}
      </div>
    </li>
  );
}

function PlanView({ plan }: { plan: any }) {
  if (!plan) return null;
  return (
    <div className="text-sm space-y-2">
      <p>{plan.objective_summary}</p>
      <ol className="space-y-1">{(plan.procedures || []).map((p: any) => <li key={p.step} className="flex gap-2"><span className="text-xs text-ink-3 w-4 mt-0.5">{p.step}.</span><span><b className="font-medium">{p.action}</b>{p.tool && <span className="font-mono text-[11px] text-ai ml-1">{p.tool}</span>}<span className="block text-xs text-ink-3">{p.rationale}</span></span></li>)}</ol>
      {plan.key_risks?.length > 0 && <div><div className="text-xs font-medium text-ink-2">Key risks</div><ul className="list-disc ml-4 text-xs text-ink-2">{plan.key_risks.map((r: string) => <li key={r}>{r}</li>)}</ul></div>}
      {plan.information_needed?.length > 0 && <div><div className="text-xs font-medium text-ink-2">Information needed</div><ul className="list-disc ml-4 text-xs text-ink-2">{plan.information_needed.map((r: string) => <li key={r}>{r}</li>)}</ul></div>}
    </div>
  );
}

function RequestCard({ req, eid, plan, onDone }: { req: HumanRequest; eid: string; plan: any; onDone: () => void }) {
  const toast = useToast();
  const s = getSession()!;
  const [opt, setOpt] = useState<string>(req.options?.[0] || "");
  const [text, setText] = useState("");
  const [rule, setRule] = useState<string>("");
  const [uploaded, setUploaded] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { data: pol } = useAsync(() => req.kind === "policy_conflict" ? api.get("/policies") : Promise.resolve(null), [req.request_id]);
  const rules: any[] = useMemo(() => (pol?.conflicts || []).flatMap((c: any) => c.rules), [pol]);
  const canAnswer = s.role === "auditor" || s.role === "audit_manager";
  const KIcon = { plan_approval: ClipboardList, policy_conflict: Scale, missing_evidence: UploadCloud }[req.kind] || MessageSquare;

  const submit = async () => {
    if (req.kind === "policy_conflict" && !rule && !/proceed|escalate|unable/i.test(opt)) { toast("amber", "Choose which policy rule applies, or pick an option that defers the decision."); return; }
    if (opt.toLowerCase().includes("changes") && !text.trim()) { toast("amber", "Describe the changes you want to the plan."); return; }
    setBusy(true);
    try {
      await api.post(`/requests/${req.request_id}/respond`, { response: text, selected_option: opt || null, selected_rule_id: rule || null, uploaded_evidence_id: uploaded });
      toast("green", "Answer sent. The agent is resuming.");
      onDone();
    } catch (e: any) { toast("red", e.message); } finally { setBusy(false); }
  };

  return (
    <div className="rounded-lg ring-2 ring-warn/40 bg-white shadow-card">
      <div className="px-4 py-3 border-b border-line flex items-center gap-2 bg-warn-bg rounded-t-lg">
        <KIcon className="h-4 w-4 text-warn" />
        <span className="text-sm font-semibold flex-1">{humanize(req.kind)}</span>
        <span className="font-mono text-[11px] text-ink-3">{req.request_id}</span>
      </div>
      <div className="p-4 space-y-3">
        <p className="text-sm font-medium">{req.question}</p>
        {req.context?.text && req.kind !== "plan_approval" && <Md text={req.context.text} className="text-sm text-ink-2" />}
        {req.related_transaction_ids?.length > 0 && <div className="flex flex-wrap gap-1">{req.related_transaction_ids.map((t) => <Cite key={t} r={`TXN:${t}`} />)}</div>}
        {req.kind === "plan_approval" && <div className="max-h-80 overflow-y-auto pr-1 scroll-thin"><PlanView plan={plan} /></div>}
        {req.context?.policy_sources && req.context.policy_sources.length > 0 && (
          <div className="flex flex-wrap gap-1">{req.context.policy_sources.map((p: any, i: number) => <Cite key={i} r={typeof p === "string" ? p : p.evidence_id || p.ref || JSON.stringify(p)} />)}</div>
        )}
        {req.kind === "policy_conflict" && rules.length > 0 && (
          <fieldset className="space-y-1.5">
            <legend className="text-xs font-medium text-ink-2 mb-1">Which rule applies to this engagement?</legend>
            {rules.map((r) => (
              <label key={r.rule_id} className={cx("flex gap-2 items-start rounded-md border p-2 text-sm cursor-pointer", rule === r.rule_id ? "border-brand bg-brand-50" : "border-line")}>
                <input type="radio" name={`rule-${req.request_id}`} className="mt-1" checked={rule === r.rule_id} onChange={() => setRule(r.rule_id)} />
                <span><b>{r.policy_id} v{r.version} s.{r.section}</b>: {r.value} {r.unit}<span className="block text-xs text-ink-3">{r.description} Effective {r.effective_from} → {r.effective_to || "open"}.</span></span>
              </label>
            ))}
          </fieldset>
        )}
        {req.kind === "missing_evidence" && (
          <div className="rounded-md bg-canvas p-3">
            <div className="text-xs font-medium text-ink-2 mb-2">Upload the missing document (optional)</div>
            {uploaded ? <Alert tone="green">Uploaded as {uploaded}. It will be passed to the agent with your answer.</Alert> :
              <UploadBox compact eid={eid} transactionId={req.related_transaction_ids?.[0]} onDone={(r) => { const ok = r.find((x) => x.ok); if (ok) { setUploaded(ok.evidence_id); const up = req.options.find((o) => /upload|provid/i.test(o)); if (up) setOpt(up); } }} />}
          </div>
        )}
        {req.options?.length > 0 && (
          <div className="space-y-1.5">
            {req.options.map((o) => (
              <label key={o} className={cx("flex gap-2 items-center rounded-md border px-2.5 py-1.5 text-sm cursor-pointer", opt === o ? "border-ink bg-canvas" : "border-line")}>
                <input type="radio" name={`opt-${req.request_id}`} checked={opt === o} onChange={() => setOpt(o)} />{o}
              </label>
            ))}
          </div>
        )}
        <textarea rows={2} className={inputCls} placeholder={req.kind === "plan_approval" ? "Comments or requested changes (required for 'with changes')" : "Explanation for the record (recommended)"} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="flex items-center gap-2">
          <Button variant="primary" loading={busy} disabled={!canAnswer} onClick={submit}>Send to agent</Button>
          {!canAnswer && <span className="text-xs text-ink-3">Only an Auditor or Audit Manager can answer.</span>}
        </div>
        <p className="text-[11px] text-ink-3">Your answer is stored in the audit log and returned to Claude as the result of its tool call.</p>
      </div>
    </div>
  );
}

export default function AgentActivity() {
  const eid = useEid();
  const nav = useNavigate();
  const toast = useToast();
  const health = useHealth();
  const [sp, setSp] = useSearchParams();
  const runParam = sp.get("run") || undefined;
  const { data: runs, reload: reloadRuns } = useAsync(() => api.get(`/audits/${eid}/runs`), [eid]);
  const feed = useAgentFeed(eid, runParam);
  const end = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  const viewRun = runParam ? (runs || []).find((r: any) => r.run_id === runParam) : feed.run;
  const status = runParam ? viewRun?.status : feed.run?.status;

  useEffect(() => { if (follow && isActive(status)) end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [feed.events.length, follow, status]);
  useEffect(() => { reloadRuns(); /* refresh run list when status changes */ }, [feed.run?.status]); // eslint-disable-line

  const plan = [...feed.events].reverse().find((e) => e.event_type === "plan")?.payload;
  const latestRun = feed.run;
  const final = [...feed.events].reverse().find((e) => e.event_type.startsWith("run_") && e.event_type !== "run_started");

  const cancel = async () => { if (!latestRun) return; try { await api.post(`/runs/${latestRun.run_id}/cancel`); toast("blue", "Stopping the run after the current step."); } catch (e: any) { toast("red", e.message); } };

  return (
    <>
      <PageHeader title="Agent activity" subtitle="Live trace of the Claude tool-use loop: what it reasoned, which backend tool it called with which validated inputs, what came back, and where it stopped for you."
        actions={<>
          <select className={selectCls} value={runParam || ""} onChange={(e) => setSp(e.target.value ? { run: e.target.value } : {})} aria-label="Run">
            <option value="">All runs (live)</option>
            {(runs || []).map((r: any) => <option key={r.run_id} value={r.run_id}>{r.run_id} · {humanize(r.run_type)} · {humanize(r.status)}</option>)}
          </select>
          {latestRun && isActive(latestRun.status) && <Button variant="danger" icon={CircleStop} onClick={cancel}>Stop run</Button>}
          <Button icon={Play} onClick={() => nav(`/e/${eid}/workspace`)}>Workspace</Button>
        </>} />

      {feed.error && <div className="mb-3"><Alert tone="red">{feed.error}</Alert></div>}

      {viewRun && (
        <div className="bg-white rounded-lg shadow-card px-4 py-3 mb-4 flex flex-wrap gap-x-6 gap-y-2 items-center text-sm">
          <div className="flex items-center gap-2"><span className="font-mono text-xs">{viewRun.run_id}</span><Badge tone={RUN_TONE[viewRun.status] || "gray"}>{isActive(viewRun.status) && <Loader2 className="h-3 w-3 animate-spin" />}{humanize(viewRun.status)}</Badge><span className="text-ink-3 text-xs">{humanize(viewRun.run_type)}</span></div>
          <div><span className="text-ink-3 text-xs">Model calls</span> <b className="tabular-nums">{viewRun.iterations}</b>{health && <span className="text-ink-3 text-xs"> / {health.max_iterations}</span>}</div>
          <div><span className="text-ink-3 text-xs">Tool calls</span> <b className="tabular-nums">{viewRun.tool_calls}</b></div>
          <div><span className="text-ink-3 text-xs">Tokens</span> <b className="tabular-nums">{((viewRun.input_tokens || 0) + (viewRun.output_tokens || 0)).toLocaleString()}</b></div>
          <div><span className="text-ink-3 text-xs">Cost</span> <b className="tabular-nums">${(viewRun.cost_usd || 0).toFixed(3)}</b></div>
          {viewRun.error && <div className="text-bad text-xs">Error: {viewRun.error}</div>}
          <label className="ml-auto text-xs text-ink-3 flex items-center gap-1.5"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />Follow live</label>
        </div>
      )}

      <div className="grid lg:grid-cols-[1fr_380px] gap-4 items-start">
        <Card pad={false}>
          {feed.events.length === 0 ? (
            <Empty icon={Bot} title="No agent activity yet" action={<Button variant="ai" icon={Play} onClick={() => nav(`/e/${eid}/workspace`)}>Go to workspace to start the AI audit</Button>}>
              When you start an AI audit, every reasoning step, tool call, result and question appears here as it happens.
            </Empty>
          ) : (
            <ol className="p-4">
              {feed.events.map((e) => <EventRow key={e.id} e={e} />)}
              {isActive(status) && <li className="pl-10 text-sm text-ai flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Agent is working…</li>}
              <div ref={end} />
            </ol>
          )}
        </Card>

        <div className="space-y-4 lg:sticky lg:top-4">
          {feed.requests.length > 0 ? feed.requests.map((r) => <RequestCard key={r.request_id} req={r} eid={eid} plan={plan} onDone={feed.refresh} />) : (
            <Card title="Auditor interventions">
              <p className="text-sm text-ink-3">The agent pauses here when it needs you: to approve the plan, to choose between conflicting policies, or to supply missing evidence. Nothing is waiting right now.</p>
            </Card>
          )}
          {final && !isActive(status) && status !== "awaiting_input" && (
            <Card title="Run result">
              <Md text={final.detail || final.title} className="text-sm text-ink-2 space-y-0.5" />
              <div className="flex flex-wrap gap-2 mt-3">
                <Link to={`/e/${eid}/findings`}><Button size="sm" icon={Flag}>Review findings</Button></Link>
                <Link to={`/e/${eid}/workpaper`}><Button size="sm" icon={FileText}>Open workpaper</Button></Link>
              </div>
            </Card>
          )}
          <Card title="Legend">
            <ul className="text-xs space-y-1.5 text-ink-2">
              {[["bg-ai", "Claude reasoning / plan (AI-generated text)"], ["bg-white ring-1 ring-line", "Backend tool call with validated input and real output"], ["bg-warn", "Paused for auditor input"], ["bg-brand", "Auditor response"], ["bg-ok", "Finding or workpaper produced"], ["bg-bad", "Tool or API error (returned to the agent, never hidden)"]].map(([c, l]) => (
                <li key={l} className="flex gap-2 items-center"><span className={cx("h-3 w-3 rounded-full shrink-0", c)} />{l}</li>))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
