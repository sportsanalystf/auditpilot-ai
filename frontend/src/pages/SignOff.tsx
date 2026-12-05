import { useState } from "react";
import { Link } from "react-router-dom";
import { Check, CheckCircle2, Download, FileText, GitBranch, Lock, ShieldCheck, Undo2, XCircle } from "lucide-react";
import { api, getSession, humanize, money, when } from "../lib/api";
import { useEid } from "../lib/hooks";
import { Alert, Badge, Button, CLASS, Card, Empty, Field, PageHeader, Pill, REVIEW, SEVERITY, Spinner, Table, cx, inputCls, useAsync, useToast } from "../components/ui";

const CONCLUSIONS: [string, string][] = [
  ["no_exceptions_within_scope", "No exceptions identified within the scope tested"], ["exceptions_identified", "Exceptions identified"],
  ["insufficient_evidence", "Evidence insufficient to reach a conclusion"], ["further_investigation_required", "Further investigation required"],
];

export default function SignOff() {
  const eid = useEid();
  const s = getSession()!;
  const toast = useToast();
  const { data, reload } = useAsync(() => api.get(`/audits/${eid}/workpaper`), [eid]);
  const { data: fs } = useAsync(() => api.get(`/audits/${eid}/findings`), [eid]);
  const { data: eng } = useAsync(() => api.get(`/audits/${eid}`), [eid]);
  const [name, setName] = useState(s.name);
  const [concl, setConcl] = useState("");
  const [attest, setAttest] = useState(false);
  const [comments, setComments] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState("");

  if (!data) return <Spinner />;
  const w = data.workpaper;
  if (!w) return <><PageHeader title="Sign-off & report" /><Card><Empty icon={FileText} title="No workpaper to sign" action={<Link to={`/e/${eid}/workpaper`}><Button>Open workpaper</Button></Link>}>Draft the workpaper first.</Empty></Card></>;
  const q = data.quality;
  const blocked = q.blocking.length + q.signoff.length;
  const findings: any[] = fs || [];
  const reportable = findings.filter((f) => f.review_status !== "rejected" && f.classification !== "no_exception");
  const conclusionSel = concl || w.content.proposed_conclusion || "";

  const act = async (k: string, fn: () => Promise<any>, ok: string) => { setBusy(k); try { await fn(); toast("green", ok); reload(); } catch (e: any) { toast("red", e.message); } finally { setBusy(""); } };
  const dl = (fmt: "docx" | "pdf" | "xlsx", kind: "workpaper" | "report") => api.download(`/audits/${eid}/workpaper/export?format=${fmt}&kind=${kind}`, fmt === "xlsx" ? `${w.workpaper_id}_workpaper.xlsx` : `${w.workpaper_id}_${kind}.${fmt}`).catch((e) => toast("red", e.message));

  const stage = w.status === "approved" ? 2 : w.status === "preparer_signed" ? 1 : 0;
  return (
    <>
      <PageHeader eyebrow={`${w.workpaper_id} · version ${w.version}`} title="Sign-off & report" subtitle="Two-step human approval. The preparer signs only after every section is accepted and no unsupported AI statement remains; manager approval locks the workpaper." />

      <Card className="mb-4" pad={false}>
        <ol className="grid sm:grid-cols-3">
          {[["Draft under review", w.status === "draft" ? "In progress" : "Complete"], ["Preparer signed", w.preparer ? `${w.preparer} · ${when(w.preparer_signed_at)}` : "Auditor"],
            ["Manager approved & locked", w.reviewer && w.status === "approved" ? `${w.reviewer} · ${when(w.reviewer_signed_at)}` : "Audit Manager"]].map(([l, d], i) => (
            <li key={l} className={cx("px-4 py-3 flex gap-3 items-center", i < 2 && "sm:border-r border-b sm:border-b-0 border-line")}>
              <span className={cx("h-7 w-7 rounded-full grid place-items-center text-xs font-semibold shrink-0", i < stage || stage === 2 ? "bg-ok text-white" : i === stage ? "bg-ink text-white" : "bg-canvas ring-1 ring-line text-ink-3")}>{i < stage || stage === 2 ? <Check className="h-4 w-4" /> : i + 1}</span>
              <div className="min-w-0"><div className="text-sm font-medium">{l}</div><div className="text-xs text-ink-3 truncate">{d}</div></div>
            </li>))}
        </ol>
      </Card>

      {w.reviewer_comments && w.status === "draft" && <div className="mb-4"><Alert tone="amber" title="Returned by the audit manager">{w.reviewer_comments}</Alert></div>}

      <div className="grid lg:grid-cols-3 gap-4 items-start">
        <div className="lg:col-span-2 space-y-4">
          <Card title="Sign-off checklist" actions={<Link to={`/e/${eid}/workpaper`} className="text-xs text-brand hover:underline">Fix in workpaper</Link>}>
            {blocked === 0 ? <Alert tone="green" title="Ready for preparer sign-off">All sections accepted, no unresolved unsupported AI statements, no pending findings or open agent questions.</Alert> : (
              <ul className="space-y-1.5 text-sm">
                {q.blocking.map((i: any, k: number) => <li key={`b${k}`} className="flex gap-2 text-bad"><XCircle className="h-4 w-4 shrink-0 mt-0.5" />{i.message}</li>)}
                {q.signoff.map((i: any, k: number) => <li key={`s${k}`} className="flex gap-2 text-ink-2"><span className="h-4 w-4 rounded-full ring-1 ring-line shrink-0 mt-0.5" />{i.message}</li>)}
              </ul>
            )}
            {q.warnings.length > 0 && <p className="text-xs text-warn mt-3">{q.warnings.length} warning(s) do not block sign-off but should be reviewed.</p>}
          </Card>

          <Card title="Audit report preview" subtitle="Generated from the workpaper and reviewed findings"
            actions={<><Button size="sm" icon={Download} onClick={() => dl("pdf", "report")}>Report PDF</Button><Button size="sm" icon={Download} onClick={() => dl("docx", "report")}>Report DOCX</Button></>}>
            {w.status !== "approved" && <div className="mb-3"><Alert tone="amber">Exports are watermarked DRAFT until the manager approves the workpaper.</Alert></div>}
            <div className="text-sm space-y-3">
              <div><div className="text-xs text-ink-3">Engagement</div><div className="font-medium">{eng?.name}</div><div className="text-xs text-ink-3">{eng?.department} · {eng?.period_start} → {eng?.period_end}</div></div>
              <div><div className="text-xs text-ink-3">Conclusion</div><div className="font-medium">{w.conclusion ? CONCLUSIONS.find((c) => c[0] === w.conclusion)?.[1] : <span className="text-ink-3 font-normal">Set at preparer sign-off{w.content.proposed_conclusion ? ` (agent proposed: ${humanize(w.content.proposed_conclusion)})` : ""}</span>}</div></div>
              <div>
                <div className="text-xs text-ink-3 mb-1">Reportable findings ({reportable.length}) · total {money(reportable.reduce((a, f) => a + (f.amount || 0), 0))}</div>
                <Table dense rows={reportable} empty="No reportable findings." columns={[
                  { key: "finding_id", label: "ID", render: (f) => <span className="font-mono text-xs">{f.finding_id}</span> },
                  { key: "title", label: "Finding" },
                  { key: "classification", label: "Classification", render: (f) => <Pill map={CLASS} value={f.classification} /> },
                  { key: "severity", label: "Risk", render: (f) => <Badge tone={SEVERITY[f.severity]}>{f.severity}</Badge> },
                  { key: "review_status", label: "Review", render: (f) => <Pill map={REVIEW} value={f.review_status} /> },
                  { key: "amount", label: "Amount", className: "text-right tabular-nums", render: (f) => money(f.amount) },
                ]} />
              </div>
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          {w.status !== "approved" && w.status !== "preparer_signed" && (
            <Card title={<span className="flex items-center gap-1.5"><ShieldCheck className="h-4 w-4" />Preparer sign-off</span>} subtitle="Auditor role">
              <div className="space-y-3">
                <Field label="Your name"><input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <fieldset><legend className="text-xs font-medium text-ink-2 mb-1">Final conclusion</legend>
                  {CONCLUSIONS.map(([k, l]) => <label key={k} className="flex gap-2 text-sm py-0.5"><input type="radio" name="concl" checked={conclusionSel === k} onChange={() => setConcl(k)} />{l}{w.content.proposed_conclusion === k && <Badge tone="violet">AI proposed</Badge>}</label>)}
                </fieldset>
                <label className="flex gap-2 text-sm items-start"><input type="checkbox" className="mt-1" checked={attest} onChange={(e) => setAttest(e.target.checked)} />
                  <span>I reviewed the AI-generated content and the supporting evidence and accept responsibility for this workpaper.</span></label>
                <Button variant="primary" className="w-full" loading={busy === "sign"} disabled={s.role !== "auditor" || blocked > 0 || !attest || !conclusionSel}
                  onClick={() => act("sign", () => api.post(`/workpapers/${w.workpaper_id}/sign`, { name, conclusion: conclusionSel, attestation: attest }), "Signed as preparer. Sent to the audit manager.")}>Sign as preparer</Button>
                {s.role !== "auditor" && <p className="text-xs text-ink-3">Switch to the Auditor role to sign.</p>}
                {blocked > 0 && <p className="text-xs text-bad">Sign-off is blocked until the checklist is clear.</p>}
              </div>
            </Card>
          )}

          {w.status === "preparer_signed" && (
            <Card title="Manager review" subtitle="Audit Manager role">
              <p className="text-sm mb-3">Signed by <b>{w.preparer}</b> on {when(w.preparer_signed_at)}. Conclusion: {CONCLUSIONS.find((c) => c[0] === w.conclusion)?.[1]}.</p>
              <Field label="Comments (required to return)"><textarea rows={3} className={inputCls} value={comments} onChange={(e) => setComments(e.target.value)} /></Field>
              <div className="flex gap-2 mt-3">
                <Button variant="primary" icon={CheckCircle2} loading={busy === "approve"} disabled={s.role !== "audit_manager"} onClick={() => act("approve", () => api.post(`/workpapers/${w.workpaper_id}/manager`, { approve: true, comments: comments || null }), "Approved. The workpaper is now locked.")}>Approve & lock</Button>
                <Button icon={Undo2} loading={busy === "return"} disabled={s.role !== "audit_manager" || comments.trim().length < 3} onClick={() => act("return", () => api.post(`/workpapers/${w.workpaper_id}/manager`, { approve: false, comments }), "Returned to the preparer.")}>Return</Button>
              </div>
              {s.role !== "audit_manager" && <p className="text-xs text-ink-3 mt-2">Switch to the Audit Manager role to approve or return.</p>}
            </Card>
          )}

          {w.status === "approved" && (
            <Card title={<span className="flex items-center gap-1.5"><Lock className="h-4 w-4 text-ok" />Approved and locked</span>}>
              <p className="text-sm">Approved by <b>{w.reviewer}</b> on {when(w.reviewer_signed_at)}.{w.reviewer_comments ? ` “${w.reviewer_comments}”` : ""}</p>
              <p className="text-xs text-ink-3 mt-2">Locked workpapers cannot be edited. Changes require a new revision, which keeps this version intact.</p>
              <Field label="Reason for a new revision"><input className={cx(inputCls, "mt-2")} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
              <Button className="mt-2" icon={GitBranch} loading={busy === "rev"} disabled={reason.trim().length < 3 || !["auditor", "audit_manager"].includes(s.role)}
                onClick={() => act("rev", () => api.post(`/workpapers/${w.workpaper_id}/revision`, { reason }), "New draft revision created.")}>Create new revision</Button>
            </Card>
          )}

          <Card title="Export workpaper">
            <div className="grid grid-cols-2 gap-2">
              <Button icon={Download} onClick={() => dl("docx", "workpaper")}>DOCX</Button>
              <Button icon={Download} onClick={() => dl("pdf", "workpaper")}>PDF</Button>
              <Button icon={Download} title="Lead schedule, tickmark testing grid, document requests and review notes" onClick={() => dl("xlsx", "workpaper")}>Excel</Button>
            </div>
            <p className="text-xs text-ink-3 mt-2">Exports include AI labels, evidence references, sign-offs and revision history.</p>
          </Card>

          <Card title="Versions" pad={false}>
            <ul className="divide-y divide-line">{data.versions.map((v: any) => <li key={v.version} className="px-4 py-2 text-sm flex justify-between"><span>v{v.version} <span className="text-xs text-ink-3">{when(v.created_at)}</span></span><Badge tone={v.status === "approved" ? "green" : v.status === "superseded" ? "gray" : "blue"}>{humanize(v.status)}</Badge></li>)}</ul>
          </Card>
        </div>
      </div>
    </>
  );
}
