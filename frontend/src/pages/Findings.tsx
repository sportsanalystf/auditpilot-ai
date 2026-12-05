import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Bot, Check, Edit3, FileQuestion, Flag, History, Loader2, Search, ThumbsDown, UploadCloud } from "lucide-react";
import { api, getSession, humanize, money, when } from "../lib/api";
import { isActive, useEid, useInterval } from "../lib/hooks";
import { Alert, Badge, Button, CLASS, Card, Empty, Field, Modal, PageHeader, Pill, REVIEW, SEVERITY, SUPPORT, Spinner, Table, Tabs, cx, inputCls, useAsync, useToast } from "../components/ui";
import { Md } from "../components/Md";
import { Cite } from "../components/EvidenceViewer";
import { UploadBox } from "../components/Upload";

type Action = null | "accept" | "edit" | "reject" | "investigate" | "evidence";

function ReviewModal({ f, action, onClose, onDone }: { f: any; action: Action; onClose: () => void; onDone: (r: any) => void }) {
  const toast = useToast();
  const [feedback, setFeedback] = useState("");
  const [reassess, setReassess] = useState(true);
  const [edits, setEdits] = useState({ title: f.title, explanation: f.explanation, classification: f.classification, severity: f.severity, recommended_next_step: f.recommended_next_step || "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { setFeedback(""); }, [action]);
  if (!action) return null;
  const titles: Record<string, string> = { accept: "Accept finding", edit: "Edit and accept finding", reject: "Reject finding", investigate: "Ask the agent to investigate", evidence: "Request more evidence" };
  const go = async () => {
    setBusy(true);
    try {
      let r;
      if (action === "investigate") r = await api.post(`/findings/${f.finding_id}/investigate`, { question: feedback });
      else r = await api.post(`/findings/${f.finding_id}/review`, {
        decision: { accept: "accepted", edit: "edited", reject: "rejected", evidence: "needs_evidence" }[action],
        feedback: feedback || null, edits: action === "edit" ? edits : null, reassess,
      });
      if (r.note) toast("amber", r.note);
      else toast("green", action === "reject" && r.reassessment_run_id ? "Rejected. The agent is reassessing the finding with your feedback." : action === "investigate" ? "Investigation started." : "Decision saved.");
      onDone(r);
    } catch (e: any) { toast("red", e.message); } finally { setBusy(false); }
  };
  const needsText = action === "reject" || action === "investigate" || action === "evidence";
  return (
    <Modal open onClose={onClose} title={`${titles[action]} · ${f.finding_id}`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant={action === "reject" ? "danger" : "primary"} loading={busy} disabled={needsText && feedback.trim().length < 5} onClick={go}>{titles[action]}</Button></>}>
      <div className="space-y-3">
        <p className="text-sm font-medium">{f.title}</p>
        {action === "edit" && (
          <div className="grid sm:grid-cols-2 gap-3">
            <div className="sm:col-span-2"><Field label="Title"><input className={inputCls} value={edits.title} onChange={(e) => setEdits({ ...edits, title: e.target.value })} /></Field></div>
            <Field label="Classification"><select className={inputCls} value={edits.classification} onChange={(e) => setEdits({ ...edits, classification: e.target.value })}>{Object.entries(CLASS).map(([k, v]) => <option key={k} value={k}>{v[1]}</option>)}</select></Field>
            <Field label="Risk"><select className={inputCls} value={edits.severity} onChange={(e) => setEdits({ ...edits, severity: e.target.value })}>{["high", "medium", "low"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <div className="sm:col-span-2"><Field label="Explanation"><textarea rows={4} className={inputCls} value={edits.explanation} onChange={(e) => setEdits({ ...edits, explanation: e.target.value })} /></Field></div>
            <div className="sm:col-span-2"><Field label="Recommended next step"><textarea rows={2} className={inputCls} value={edits.recommended_next_step} onChange={(e) => setEdits({ ...edits, recommended_next_step: e.target.value })} /></Field></div>
          </div>
        )}
        {action !== "accept" && (
          <Field label={action === "investigate" ? "What should the agent investigate?" : action === "edit" ? "Reason for the edit (optional)" : "Feedback (required, at least 5 characters)"}
            hint={action === "reject" ? "Explain why the finding is wrong. The agent receives this verbatim, re-examines the evidence and either agrees, maintains or revises the finding. Your rejection stands either way." : undefined}>
            <textarea rows={4} className={inputCls} value={feedback} onChange={(e) => setFeedback(e.target.value)}
              placeholder={action === "reject" ? "e.g. T-1017 and T-1018 are the outbound and return legs of the same trip with different ticket numbers; this is not a duplicate." : action === "investigate" ? "e.g. Check whether the conference dates explain the two lodging stays." : ""} />
          </Field>
        )}
        {action === "reject" && <label className="flex gap-2 text-sm"><input type="checkbox" checked={reassess} onChange={(e) => setReassess(e.target.checked)} />Ask the agent to reassess with my feedback (uses the Claude API)</label>}
        {action === "accept" && <Alert tone="blue">Accepting confirms you reviewed the evidence and agree with the classification. The decision is recorded with your name in the audit trail.</Alert>}
      </div>
    </Modal>
  );
}

function FindingDetail({ fid, onChanged }: { fid: string; onChanged: () => void }) {
  const s = getSession()!;
  const toast = useToast();
  const eid = useEid();
  const { data: f, reload, error } = useAsync(() => api.get(`/findings/${fid}`), [fid]);
  const [action, setAction] = useState<Action>(null);
  const [tab, setTab] = useState("detail");
  const [mr, setMr] = useState("");
  const [upload, setUpload] = useState(false);
  const activeRun = f?.runs?.find((r: any) => isActive(r.status));
  useInterval(() => { reload(); }, activeRun ? 2000 : null);
  useEffect(() => { if (f && !activeRun) onChanged(); }, [activeRun?.run_id]); // eslint-disable-line
  if (error) return <Alert tone="red">{error}</Alert>;
  if (!f) return <Spinner />;
  const canReview = s.role === "auditor" || s.role === "audit_manager";
  const ra = f.agent_reassessment;

  const saveMr = async () => { try { await api.post(`/findings/${fid}/management-response`, { response: mr }); toast("green", "Management response saved."); setMr(""); reload(); } catch (e: any) { toast("red", e.message); } };

  return (
    <div>
      <div className="flex items-start gap-2 flex-wrap">
        <span className="font-mono text-xs text-ink-3 mt-1">{f.finding_id} · v{f.version}</span>
        <Pill map={CLASS} value={f.classification} /><Badge tone={SEVERITY[f.severity]}>{humanize(f.severity)} risk</Badge><Pill map={REVIEW} value={f.review_status} />
        <Pill map={SUPPORT} value={f.support_status} />
        {f.origin === "agent" && <Badge tone="violet"><Bot className="h-3 w-3" />AI-generated</Badge>}
      </div>
      <h2 className="text-base font-semibold mt-2">{f.title}</h2>
      <div className="text-sm text-ink-3 mt-0.5">{f.employee_name || f.employee_id} · {money(f.amount)} · {humanize(f.exception_type)}</div>

      {activeRun && <div className="mt-3"><Alert tone="violet" title={`Agent ${humanize(activeRun.run_type).toLowerCase()} in progress`} action={<Link to={`/e/${eid}/agent?run=${activeRun.run_id}`}><Button size="sm">Watch</Button></Link>}><span className="inline-flex items-center gap-1.5"><Loader2 className="h-3.5 w-3.5 animate-spin" />Re-examining the evidence with your feedback…</span></Alert></div>}

      {ra && (
        <div className="mt-3 rounded-lg ring-1 ring-ai/25 bg-ai-bg p-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-violet-950"><Bot className="h-4 w-4" />Agent {ra.type === "investigation" ? "investigation" : "reassessment"}
            {ra.agent_assessment && ra.type !== "investigation" && <Badge tone="violet">{humanize(ra.agent_assessment)}</Badge>}
            {ra.evidence_validation && <Pill map={SUPPORT} value={ra.evidence_validation} />}<span className="ml-auto text-[11px] font-normal text-ink-3">{when(ra.at)} · {ra.run_id}</span></div>
          {ra.explanation_of_previous_error && <div className="text-sm mt-2"><b className="font-medium">{ra.agent_assessment === "maintain_finding" ? "Why the agent maintains its finding:" : "What the agent got wrong:"}</b> <Md text={ra.explanation_of_previous_error} className="inline" /></div>}
          {(ra.revised_explanation || ra.summary) && <Md text={ra.revised_explanation || ra.summary} className="text-sm mt-1.5 space-y-0.5" />}
          {ra.revised_classification && <p className="text-xs mt-1.5">Revised classification: <Pill map={CLASS} value={ra.revised_classification} /></p>}
          {ra.recommended_classification && <p className="text-xs mt-1.5">Recommended classification: <Pill map={CLASS} value={ra.recommended_classification} /></p>}
          {ra.open_questions?.length > 0 && <ul className="list-disc ml-4 text-xs mt-1.5">{ra.open_questions.map((q: string) => <li key={q}>{q}</li>)}</ul>}
          {ra.evidence_refs?.length > 0 && <div className="flex flex-wrap gap-1 mt-2">{ra.evidence_refs.map((r: any, i: number) => <Cite key={i} r={r} />)}</div>}
          <p className="text-[11px] text-ink-3 mt-2">The agent cannot change your review decision. {f.review_status === "rejected" ? "Your rejection stands." : ""}</p>
        </div>
      )}

      {canReview && (
        <div className="flex flex-wrap gap-2 mt-4">
          <Button size="sm" variant="primary" icon={Check} onClick={() => setAction("accept")}>Accept</Button>
          <Button size="sm" icon={Edit3} onClick={() => setAction("edit")}>Edit & accept</Button>
          <Button size="sm" variant="danger" icon={ThumbsDown} onClick={() => setAction("reject")}>Reject</Button>
          <Button size="sm" icon={Search} onClick={() => setAction("investigate")}>Investigate further</Button>
          <Button size="sm" icon={FileQuestion} onClick={() => setAction("evidence")}>Needs evidence</Button>
        </div>
      )}

      <div className="mt-4"><Tabs value={tab} onChange={setTab} tabs={[{ key: "detail", label: "Detail" }, { key: "evidence", label: `Evidence (${(f.evidence_refs || []).length})` }, { key: "tests", label: "Tests" }, { key: "history", label: `History (${f.versions.length + f.reviews.length})` }]} /></div>

      {tab === "detail" && (
        <dl className="space-y-3 text-sm">
          {[["Explanation", f.explanation], ["Reason flagged", f.reason_flagged], ["Missing information", f.missing_information], ["Recommended next step", f.recommended_next_step], ["Agent confidence", f.confidence]].filter(([, v]) => v).map(([k, v]) => (
            <div key={k as string}><dt className="text-xs font-medium text-ink-3">{k}</dt><dd className="mt-0.5"><Md text={String(v)} /></dd></div>))}
          <div><dt className="text-xs font-medium text-ink-3">Transactions</dt>
            <dd className="mt-1"><Table dense rows={f.transactions} columns={[
              { key: "transaction_id", label: "ID", render: (t) => <Cite r={`TXN:${t.transaction_id}`} compact /> },
              { key: "transaction_date", label: "Date" }, { key: "merchant", label: "Merchant" }, { key: "expense_category", label: "Category" },
              { key: "amount", label: "Amount", className: "text-right tabular-nums", render: (t) => money(t.amount) }]} /></dd></div>
          <div><dt className="text-xs font-medium text-ink-3">Management response</dt>
            <dd className="mt-0.5">{f.management_response || <span className="text-ink-3">None recorded.</span>}
              {(s.role === "finance_manager" || s.role === "auditor") && <div className="flex gap-2 mt-2"><input className={inputCls} placeholder="Add a management response…" value={mr} onChange={(e) => setMr(e.target.value)} /><Button size="md" disabled={mr.length < 3} onClick={saveMr}>Save</Button></div>}
            </dd></div>
          {f.review_status === "needs_evidence" && (
            <div><Button size="sm" icon={UploadCloud} onClick={() => setUpload(!upload)}>Upload requested evidence</Button>
              {upload && <div className="mt-2"><UploadBox compact eid={f.engagement_id} transactionId={f.transaction_ids?.[0]} onDone={() => { reload(); }} /></div>}</div>
          )}
        </dl>
      )}
      {tab === "evidence" && (
        <div className="space-y-2">
          {f.validation && <Alert tone={f.support_status === "supported" ? "green" : f.support_status === "unsupported" ? "red" : "amber"}>
            Backend validation: {f.validation.valid_count ?? "?"} of {(f.evidence_refs || []).length} references resolved to real evidence ({humanize(f.support_status)}).</Alert>}
          {(f.evidence_refs || []).map((r: any, i: number) => (
            <div key={i} className="rounded-md ring-1 ring-line p-2.5 text-sm">
              <div className="flex items-center gap-2 flex-wrap"><Cite r={r} />{r.source_document && <span className="text-xs text-ink-3">{r.source_document}{r.page ? ` · p.${r.page}` : ""}{r.section ? ` · ${r.section}` : ""}</span>}</div>
              {r.excerpt && <p className="text-xs text-ink-2 mt-1.5 line-clamp-3">{r.excerpt}</p>}
              {r.valid === false && <p className="text-xs text-bad mt-1">{r.reason}</p>}
            </div>
          ))}
          {!(f.evidence_refs || []).length && <Empty title="No evidence cited">A finding without evidence cannot be accepted into a signed workpaper without an auditor note.</Empty>}
        </div>
      )}
      {tab === "tests" && (
        <div className="space-y-3">
          {f.tests.map((t: any) => (
            <div key={t.test_run_id} className="rounded-md ring-1 ring-line p-3 text-sm">
              <div className="flex items-center gap-2"><Cite r={`TEST:${t.test_run_id}`} /><span className="font-medium">{t.test_name}</span><span className="text-xs text-ink-3 ml-auto">{t.records_examined} records examined</span></div>
              {t.criteria?.map((c: any, i: number) => <p key={i} className="text-xs text-ink-2 mt-1.5">Criterion: {c.text} {c.evidence_ids?.map((e: string) => <Cite key={e} r={e} compact />)}</p>)}
              {t.exceptions.map((x: any, i: number) => <div key={i} className="mt-2 text-xs bg-canvas rounded p-2"><div><b>Expected:</b> {x.expected}</div><div><b>Actual:</b> {x.actual}</div></div>)}
            </div>
          ))}
          {!f.tests.length && <p className="text-sm text-ink-3">No linked test results.</p>}
        </div>
      )}
      {tab === "history" && (
        <ol className="space-y-2 text-sm">
          {[...f.reviews.map((r: any) => ({ ...r, _t: "review" })), ...f.versions.map((v: any) => ({ ...v, _t: "version" }))]
            .sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).map((h: any, i: number) => (
              <li key={i} className="flex gap-2.5">
                {h._t === "review" ? <Flag className="h-4 w-4 text-brand mt-0.5 shrink-0" /> : <History className="h-4 w-4 text-ink-3 mt-0.5 shrink-0" />}
                <div className="min-w-0">
                  {h._t === "review" ? <div><b className="font-medium">{h.reviewer}</b> <span className="text-ink-3">({h.role})</span> <Pill map={REVIEW} value={h.decision} />{h.feedback && <p className="text-ink-2 mt-0.5 whitespace-pre-wrap">“{h.feedback}”</p>}</div>
                    : <div>Version {h.version} snapshot · <span className="text-ink-3">{h.change_reason}</span> <span className="text-xs">({h.changed_by})</span>{h.snapshot && <span className="text-xs text-ink-3"> · was <Pill map={CLASS} value={h.snapshot.classification} /> / <Pill map={REVIEW} value={h.snapshot.review_status} /></span>}</div>}
                  <div className="text-[11px] text-ink-3">{when(h.created_at)}</div>
                </div>
              </li>
            ))}
        </ol>
      )}
      <ReviewModal f={f} action={action} onClose={() => setAction(null)} onDone={() => { setAction(null); reload(); onChanged(); }} />
    </div>
  );
}

export default function Findings() {
  const eid = useEid();
  const { data, reload } = useAsync(() => api.get(`/audits/${eid}/findings`), [eid]);
  const [sel, setSel] = useState<string | null>(null);
  const [filter, setFilter] = useState({ review: "", cls: "", sev: "", q: "" });
  const rows = useMemo(() => (data || []).filter((f: any) =>
    (!filter.review || f.review_status === filter.review) && (!filter.cls || f.classification === filter.cls) && (!filter.sev || f.severity === filter.sev) &&
    (!filter.q || JSON.stringify([f.title, f.transaction_ids, f.employee_name, f.finding_id]).toLowerCase().includes(filter.q.toLowerCase()))), [data, filter]);
  useEffect(() => { if (!sel && rows.length) setSel(rows[0].finding_id); }, [rows]); // eslint-disable-line
  const counts = (data || []).reduce((a: any, f: any) => ({ ...a, [f.review_status]: (a[f.review_status] || 0) + 1 }), {});

  return (
    <>
      <PageHeader title="Findings & review" subtitle="Findings are recorded by the agent from deterministic test results and validated evidence. Nothing is final until an auditor decides."
        actions={<Link to={`/e/${eid}/workpaper`}><Button>Go to workpaper</Button></Link>} />
      {data && data.length > 0 && (
        <div className="flex flex-wrap gap-2 mb-3 text-xs">
          {Object.entries(REVIEW).map(([k, [tone, label]]) => counts[k] ? <button key={k} onClick={() => setFilter({ ...filter, review: filter.review === k ? "" : k })}><Badge tone={filter.review === k ? "navy" : tone}>{label}: {counts[k]}</Badge></button> : null)}
        </div>
      )}
      {!data ? <Spinner /> : data.length === 0 ? (
        <Card><Empty icon={Flag} title="No findings yet" action={<Link to={`/e/${eid}/workspace`}><Button variant="ai">Start the AI audit</Button></Link>}>
          Findings appear after the agent runs the audit procedures. Deterministic test results are also available under Audit tests without an API key.</Empty></Card>
      ) : (
        <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] gap-4 items-start">
          <Card pad={false}>
            <div className="p-3 border-b border-line grid grid-cols-2 gap-2">
              <input className={inputCls} placeholder="Search…" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
              <select className={inputCls} value={filter.cls} onChange={(e) => setFilter({ ...filter, cls: e.target.value })}><option value="">All classifications</option>{Object.entries(CLASS).map(([k, v]) => <option key={k} value={k}>{v[1]}</option>)}</select>
              <select className={inputCls} value={filter.sev} onChange={(e) => setFilter({ ...filter, sev: e.target.value })}><option value="">All risk</option>{["high", "medium", "low"].map((x) => <option key={x}>{x}</option>)}</select>
              <select className={inputCls} value={filter.review} onChange={(e) => setFilter({ ...filter, review: e.target.value })}><option value="">All review states</option>{Object.entries(REVIEW).map(([k, v]) => <option key={k} value={k}>{v[1]}</option>)}</select>
            </div>
            <Table rows={rows} onRow={(r) => setSel(r.finding_id)} selected={(r) => r.finding_id === sel} columns={[
              { key: "title", label: "Finding", render: (r) => <div><div className="font-mono text-[11px] text-ink-3">{r.finding_id}</div><div className="font-medium leading-snug">{r.title}</div><div className="text-xs text-ink-3 mt-0.5">{(r.transaction_ids || []).join(", ")} · {r.employee_name || r.employee_id || "—"}</div></div> },
              { key: "status", label: "Assessment", render: (r) => <div className="flex flex-col gap-1 items-start"><Pill map={CLASS} value={r.classification} /><Badge tone={SEVERITY[r.severity]}>{r.severity} risk</Badge></div> },
              { key: "review_status", label: "Review", render: (r) => <div className="flex flex-col gap-1 items-start"><Pill map={REVIEW} value={r.review_status} />{r.agent_reassessment && <Badge tone="violet"><Bot className="h-3 w-3" />reassessed</Badge>}</div> },
              { key: "amount", label: "Amount", className: "text-right tabular-nums whitespace-nowrap", render: (r) => money(r.amount) },
            ]} />
          </Card>
          <Card className="xl:sticky xl:top-4">{sel ? <FindingDetail key={sel} fid={sel} onChanged={reload} /> : <Empty title="Select a finding" />}</Card>
        </div>
      )}
    </>
  );
}
