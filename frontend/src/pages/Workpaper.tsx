import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Bot, CheckCircle2, Cpu, Download, Edit3, FileText, Lock, RefreshCw, ShieldCheck, Sparkles, Wand2, XCircle } from "lucide-react";
import { api, getSession, humanize, when } from "../lib/api";
import { isActive, useAgentFeed, useEid, useHealth } from "../lib/hooks";
import { Alert, Badge, Button, Card, Empty, Field, Modal, PageHeader, Pill, SUPPORT, Spinner, cx, inputCls, selectCls, useAsync, useToast } from "../components/ui";
import { Md } from "../components/Md";
import { Cite } from "../components/EvidenceViewer";

const ORIGIN: Record<string, [string, string]> = { agent: ["violet", "AI"], system: ["gray", "System"], auditor: ["blue", "Auditor"] };

function StatementEditor({ wp, section, st, mode, onClose, onDone }: { wp: string; section: string; st: any; mode: "edit" | "resolve" | null; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [text, setText] = useState(st?.text || "");
  const [refs, setRefs] = useState((st?.refs || []).map((r: any) => r.ref || r.evidence_id).join(", "));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(st?.text || ""); setRefs((st?.refs || []).map((r: any) => r.ref || r.evidence_id).join(", ")); setNote(""); }, [st, mode]);
  if (!mode || !st) return null;
  const go = async () => {
    setBusy(true);
    try {
      if (mode === "edit") await api.patch(`/workpapers/${wp}/statements/${st.id}`, { section_key: section, text, refs: refs.split(/[,\s]+/).map((x: string) => x.trim()).filter(Boolean) });
      else await api.post(`/workpapers/${wp}/statements/${st.id}/resolve`, { section_key: section, note });
      toast("green", mode === "edit" ? "Statement updated and references re-validated." : "Statement resolved with your note.");
      onDone();
    } catch (e: any) { toast("red", e.message); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`${mode === "edit" ? "Edit statement" : "Resolve statement"} · ${st.id}`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={mode === "resolve" ? note.trim().length < 5 : text.trim().length < 2} onClick={go}>Save</Button></>}>
      {mode === "edit" ? (
        <div className="space-y-3">
          <Field label="Statement text"><textarea rows={5} className={inputCls} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <Field label="Evidence references (comma separated)" hint="e.g. TXN:T-1011, POL:POL-TRV@2.1#2.1, DOC:EV-1011@p1, RULE:R-02. The backend validates each one; invalid references keep the statement unsupported.">
            <input className={cx(inputCls, "font-mono text-xs")} value={refs} onChange={(e) => setRefs(e.target.value)} />
          </Field>
          <p className="text-xs text-ink-3">Edited statements are attributed to you and logged in the revision history.</p>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm bg-canvas rounded p-2.5">{st.text}</p>
          <Alert tone="amber">Resolving records your professional judgement that this statement is acceptable as written. It will be marked "Auditor attested" with your note and name.</Alert>
          <Field label="Resolution note (required)"><textarea rows={3} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Confirmed against the approval memo during walkthrough with the department administrator." /></Field>
        </div>
      )}
    </Modal>
  );
}

export default function Workpaper() {
  const eid = useEid();
  const s = getSession()!;
  const toast = useToast();
  const health = useHealth();
  const [version, setVersion] = useState<number | null>(null);
  const { data, reload, error } = useAsync(() => api.get(`/audits/${eid}/workpaper${version ? `?version=${version}` : ""}`), [eid, version]);
  const feed = useAgentFeed(eid);
  const [selSec, setSelSec] = useState<string>("");
  const [selSt, setSelSt] = useState<string>("");
  const [editor, setEditor] = useState<{ mode: "edit" | "resolve"; section: string; st: any } | null>(null);
  const [revise, setRevise] = useState<{ key: string; text: string } | null>(null);
  const [busy, setBusy] = useState<string>("");
  const running = isActive(feed.run?.status) && ["draft_workpaper", "revise_section", "audit"].includes(feed.run?.run_type || "");

  useEffect(() => { if (!running && feed.run?.status) reload(); }, [feed.run?.status]); // eslint-disable-line

  const w = data?.workpaper;
  const sections: any[] = w?.content?.sections || [];
  const q = data?.quality;
  const sec = sections.find((x) => x.key === selSec) || sections[0];
  const st = sec?.statements.find((x: any) => x.id === selSt) || sec?.statements[0];
  const locked = !!w?.locked;
  const isAuditor = s.role === "auditor";
  const issuesBySt = useMemo(() => {
    const m: Record<string, any[]> = {};
    for (const i of [...(q?.blocking || []), ...(q?.warnings || [])]) if (i.statement_id) (m[i.statement_id] ||= []).push(i);
    for (const i of w?.qa_report?.issues || []) if (i.statement_id) (m[i.statement_id] ||= []).push({ ...i, severity: "qa" });
    return m;
  }, [q, w]);

  const act = async (key: string, fn: () => Promise<any>, ok: string) => {
    setBusy(key);
    try { await fn(); toast("green", ok); reload(); } catch (e: any) { toast("red", e.message); } finally { setBusy(""); }
  };
  const generate = (mode: "agent" | "deterministic") => act(mode, () => api.post(`/audits/${eid}/workpaper/generate`, { mode }),
    mode === "agent" ? "The agent is drafting the workpaper from recorded findings and test results." : "Deterministic draft built from database records (no AI).");

  if (error) return <Alert tone="red">{error}</Alert>;
  if (!data) return <Spinner />;

  if (!w) return (
    <>
      <PageHeader title="Audit workpaper" subtitle="The workpaper is drafted after the audit procedures run. Every AI statement must cite verifiable evidence." />
      <Card><Empty icon={FileText} title="No workpaper yet" action={<div className="flex flex-wrap gap-2 justify-center">
        <Button variant="ai" icon={Sparkles} loading={busy === "agent"} disabled={!isAuditor || !health?.api_key_configured} onClick={() => generate("agent")}>Draft with the agent</Button>
        <Button icon={Cpu} loading={busy === "deterministic"} disabled={!isAuditor} onClick={() => generate("deterministic")}>Build deterministic draft (no AI)</Button>
      </div>}>The full AI audit drafts the workpaper at the end of its run. You can also ask the agent to draft one from the current findings, or build a non-AI draft from database records only (clearly labelled, with sections for you to complete).</Empty></Card>
    </>
  );

  const nBlocking = q?.blocking?.length || 0;
  const accepted = sections.filter((x) => x.accepted).length;
  return (
    <>
      <PageHeader eyebrow={`${w.workpaper_id} · version ${w.version}`} title="Audit workpaper review"
        subtitle={w.content.ai_draft_notice}
        actions={<>
          <select className={selectCls} value={version || ""} onChange={(e) => setVersion(e.target.value ? Number(e.target.value) : null)} aria-label="Version">
            <option value="">Latest</option>{data.versions.map((v: any) => <option key={v.version} value={v.version}>v{v.version} · {humanize(v.status)}</option>)}
          </select>
          <Button icon={Bot} loading={busy === "qa"} disabled={!health?.api_key_configured} onClick={() => act("qa", () => api.post(`/workpapers/${w.workpaper_id}/qa`), "AI quality review complete (advisory).")}>AI quality review</Button>
          {!locked && isAuditor && <Button icon={RefreshCw} loading={busy === "agent"} disabled={running || !health?.api_key_configured} onClick={() => generate("agent")}>Redraft</Button>}
          <Button icon={Download} onClick={() => api.download(`/audits/${eid}/workpaper/export?format=docx${version ? `&version=${version}` : ""}`, `${w.workpaper_id}.docx`).catch((e) => toast("red", e.message))}>DOCX</Button>
          <Button icon={Download} onClick={() => api.download(`/audits/${eid}/workpaper/export?format=pdf${version ? `&version=${version}` : ""}`, `${w.workpaper_id}.pdf`).catch((e) => toast("red", e.message))}>PDF</Button>
          <Button icon={Download} title="Excel workpaper: lead schedule, tickmark testing grid, document requests, review notes" onClick={() => api.download(`/audits/${eid}/workpaper/export?format=xlsx${version ? `&version=${version}` : ""}`, `${w.workpaper_id}_workpaper.xlsx`).catch((e) => toast("red", e.message))}>Excel</Button>
          <Link to={`/e/${eid}/signoff`}><Button variant="primary" icon={ShieldCheck}>Sign-off</Button></Link>
        </>} />

      <div className="space-y-2 mb-4">
        {running && <Alert tone="violet" title="The agent is working on this engagement">{feed.run?.run_type === "revise_section" ? "Revising a section." : "Drafting or updating the workpaper."} The page refreshes when it finishes.</Alert>}
        {locked && <Alert tone="green" title={<span className="flex items-center gap-1.5"><Lock className="h-4 w-4" />Approved and locked</span>}>Signed by {w.preparer} and approved by {w.reviewer} on {when(w.reviewer_signed_at)}. Create a new revision from Sign-off to make changes.</Alert>}
        {!!w.stale && !locked && <Alert tone="amber" title="Findings changed after this draft">A finding was reviewed or reassessed since this version was generated. Redraft or edit the affected sections before signing.</Alert>}
        {w.status === "superseded" && <Alert tone="blue">This version was superseded by a newer revision.</Alert>}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4">
        <div className="bg-white rounded-lg shadow-card px-3 py-2.5"><div className="text-[11px] uppercase text-ink-3">Status</div><div className="font-semibold">{humanize(w.status)}</div></div>
        <div className="bg-white rounded-lg shadow-card px-3 py-2.5"><div className="text-[11px] uppercase text-ink-3">Sections accepted</div><div className="font-semibold tabular-nums">{accepted} / {sections.length}</div></div>
        <div className="bg-white rounded-lg shadow-card px-3 py-2.5"><div className="text-[11px] uppercase text-ink-3">Blocking issues</div><div className={cx("font-semibold tabular-nums", nBlocking ? "text-bad" : "text-ok")}>{nBlocking}</div></div>
        <div className="bg-white rounded-lg shadow-card px-3 py-2.5"><div className="text-[11px] uppercase text-ink-3">Proposed conclusion</div><div className="font-semibold truncate">{humanize(w.content.proposed_conclusion || "Not proposed")}</div></div>
      </div>

      <div className="grid lg:grid-cols-[200px_minmax(0,1fr)_minmax(0,380px)] gap-4 items-start">
        {/* section index */}
        <Card pad={false} className="hidden lg:block lg:sticky lg:top-4">
          <ul className="py-1">
            {sections.map((x) => {
              const bad = x.statements.some((t: any) => ["unsupported", "conflicting"].includes(t.status) && t.origin === "agent");
              return (
                <li key={x.key}><button onClick={() => { setSelSec(x.key); setSelSt(""); document.getElementById(`sec-${x.key}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); }}
                  className={cx("w-full text-left px-3 py-1.5 text-xs flex items-center gap-2 hover:bg-canvas", sec?.key === x.key && "bg-canvas font-medium")}>
                  <span className="font-mono text-ink-3 w-3">{x.letter}</span><span className="flex-1 truncate">{x.title}</span>
                  {x.accepted ? <CheckCircle2 className="h-3.5 w-3.5 text-ok" /> : bad ? <XCircle className="h-3.5 w-3.5 text-bad" /> : null}
                </button></li>
              );
            })}
          </ul>
        </Card>

        {/* draft column */}
        <div className="space-y-3 min-w-0">
          {sections.map((x) => (
            <section key={x.key} id={`sec-${x.key}`} className={cx("bg-white rounded-lg shadow-card scroll-mt-4", sec?.key === x.key && "ring-1 ring-brand/30")}>
              <header className="flex items-center gap-2 px-4 py-2.5 border-b border-line flex-wrap">
                <span className="font-mono text-xs text-ink-3">{x.letter}</span>
                <h3 className="text-sm font-semibold flex-1">{x.title}</h3>
                {x.accepted ? <Badge tone="green"><CheckCircle2 className="h-3 w-3" />Accepted by {x.accepted_by}</Badge> : <Badge tone="gray">Not accepted</Badge>}
                {!locked && isAuditor && <>
                  <Button size="sm" variant="ghost" icon={Wand2} disabled={!health?.api_key_configured || running} onClick={() => setRevise({ key: x.key, text: "" })}>Revise with AI</Button>
                  <Button size="sm" variant={x.accepted ? "secondary" : "primary"} loading={busy === `acc-${x.key}`}
                    onClick={() => act(`acc-${x.key}`, () => api.post(`/workpapers/${w.workpaper_id}/sections/${x.key}/accept`, { accepted: !x.accepted }), x.accepted ? "Section re-opened." : `Section ${x.letter} accepted.`)}>{x.accepted ? "Re-open" : "Accept section"}</Button>
                </>}
              </header>
              <ul className="divide-y divide-line">
                {x.statements.map((t: any) => {
                  const iss = issuesBySt[t.id] || [];
                  return (
                    <li key={t.id} onClick={() => { setSelSec(x.key); setSelSt(t.id); }}
                      className={cx("px-4 py-2.5 cursor-pointer group", st?.id === t.id && sec?.key === x.key ? "bg-brand-50/60" : "hover:bg-canvas/70",
                        t.origin === "agent" && "border-l-2 border-l-ai/60", ["unsupported", "conflicting"].includes(t.status) && t.origin === "agent" && "border-l-bad")}>
                      <div className="flex gap-2 items-start">
                        <Md text={t.text} className="text-sm leading-relaxed flex-1" />
                        <div className="flex flex-col items-end gap-1 shrink-0">
                          <Badge tone={ORIGIN[t.origin]?.[0]}>{t.origin === "agent" && <Bot className="h-3 w-3" />}{ORIGIN[t.origin]?.[1]}{t.edited ? " · edited" : ""}</Badge>
                          <Pill map={SUPPORT} value={t.status} />
                        </div>
                      </div>
                      {t.refs?.length > 0 && <div className="flex flex-wrap gap-1 mt-1.5">{t.refs.map((r: any, i: number) => <Cite key={i} r={r} compact />)}</div>}
                      {iss.length > 0 && <ul className="mt-1.5 space-y-0.5">{iss.map((i, k) => <li key={k} className={cx("text-xs flex gap-1", i.severity === "blocking" ? "text-bad" : i.severity === "qa" ? "text-ai" : "text-warn")}>
                        {i.severity === "qa" ? <Bot className="h-3 w-3 mt-0.5" /> : <AlertTriangle className="h-3 w-3 mt-0.5" />}{i.severity === "qa" ? `AI QA: ${i.message}` : i.message}</li>)}</ul>}
                      {t.resolution && <p className="text-xs text-brand-700 mt-1">Resolved by {t.resolution.by}: “{t.resolution.note}”</p>}
                      {!locked && (isAuditor || s.role === "audit_manager") && (
                        <div className="mt-1.5 flex gap-3 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition">
                          {isAuditor && <button className="text-xs text-brand hover:underline inline-flex items-center gap-1" onClick={(e) => { e.stopPropagation(); setEditor({ mode: "edit", section: x.key, st: t }); }}><Edit3 className="h-3 w-3" />Edit</button>}
                          {t.status !== "supported" && t.status !== "auditor_attested" && <button className="text-xs text-brand hover:underline" onClick={(e) => { e.stopPropagation(); setEditor({ mode: "resolve", section: x.key, st: t }); }}>Resolve with note</button>}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
              {x.table && x.table.rows.length > 0 && (
                <div className="overflow-x-auto border-t border-line">
                  <table className="w-full text-xs">
                    <thead><tr className="bg-canvas text-left text-ink-3">{x.table.columns.map((c: string) => <th key={c} className="px-3 py-1.5 font-medium whitespace-nowrap">{c}</th>)}</tr></thead>
                    <tbody>{x.table.rows.map((r: any[], i: number) => <tr key={i} className="border-t border-line">{r.map((c, j) => <td key={j} className="px-3 py-1.5 align-top">{String(c ?? "—")}</td>)}</tr>)}</tbody>
                  </table>
                </div>
              )}
            </section>
          ))}
        </div>

        {/* evidence column */}
        <div className="space-y-4 lg:sticky lg:top-4 min-w-0">
          <Card title="Supporting evidence" subtitle={st ? `${sec.letter} · ${st.id}` : undefined}>
            {!st ? <p className="text-sm text-ink-3">Select a statement to see its sources.</p> : (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-1.5"><Badge tone={ORIGIN[st.origin]?.[0]}>{ORIGIN[st.origin]?.[1]}</Badge><Pill map={SUPPORT} value={st.status} /></div>
                {st.refs?.length ? st.refs.map((r: any, i: number) => (
                  <div key={i} className={cx("rounded-md ring-1 p-2.5", r.valid === false ? "ring-bad/30 bg-bad-bg" : "ring-line")}>
                    <div className="flex items-center gap-2 flex-wrap"><Cite r={r} /></div>
                    <div className="text-xs text-ink-3 mt-1">{r.source_document}{r.page ? ` · page ${r.page}` : ""}{r.section ? ` · ${r.section}` : ""}</div>
                    {r.excerpt && <blockquote className="text-xs mt-1.5 border-l-2 border-brand/50 pl-2 text-ink-2 line-clamp-6">{r.excerpt}</blockquote>}
                    {r.valid === false && <p className="text-xs text-bad mt-1">Not verified: {r.reason}</p>}
                    {r.excerpt_mismatch && <p className="text-xs text-warn mt-1">Quoted excerpt not found in source.</p>}
                  </div>
                )) : <Alert tone={st.origin === "agent" ? "amber" : "blue"}>{st.origin === "agent" ? "This AI statement cites no evidence. It must be supported, edited or resolved before sign-off." : "No source cited."}</Alert>}
              </div>
            )}
          </Card>

          <Card title="Quality checks" subtitle="Computed by the backend on every load">
            {nBlocking === 0 && !(q?.warnings || []).length ? <Alert tone="green">No blocking issues or warnings.</Alert> : (
              <ul className="space-y-1.5 text-xs max-h-64 overflow-y-auto scroll-thin">
                {(q?.blocking || []).map((i: any, k: number) => <li key={`b${k}`} className="flex gap-1.5 text-bad"><XCircle className="h-3.5 w-3.5 shrink-0" /><span>{i.statement_id && <button className="font-mono underline mr-1" onClick={() => { setSelSec(i.section); setSelSt(i.statement_id); document.getElementById(`sec-${i.section}`)?.scrollIntoView({ behavior: "smooth" }); }}>{sections.find((x) => x.key === i.section)?.letter}·{i.statement_id}</button>}{i.message}</span></li>)}
                {(q?.warnings || []).map((i: any, k: number) => <li key={`w${k}`} className="flex gap-1.5 text-warn"><AlertTriangle className="h-3.5 w-3.5 shrink-0" /><span>{i.statement_id && <button className="font-mono underline mr-1" onClick={() => { setSelSec(i.section); setSelSt(i.statement_id); document.getElementById(`sec-${i.section}`)?.scrollIntoView({ behavior: "smooth" }); }}>{sections.find((x) => x.key === i.section)?.letter}·{i.statement_id}</button>}{i.message}</span></li>)}
              </ul>
            )}
            <p className="text-[11px] text-ink-3 mt-2">{(q?.signoff || []).length} section(s) still need acceptance before sign-off.</p>
          </Card>

          {w.qa_report && (
            <Card title={<span className="flex items-center gap-1.5"><Bot className="h-4 w-4 text-ai" />AI quality review</span>} subtitle={`${w.qa_report.model} · ${when(w.qa_report.at)}`}>
              <p className="text-sm">{w.qa_report.overall_assessment}</p>
              <ul className="mt-2 space-y-1 text-xs">{(w.qa_report.issues || []).map((i: any, k: number) => <li key={k}><Badge tone={i.severity === "high" ? "red" : i.severity === "medium" ? "amber" : "gray"}>{i.severity}</Badge> <span className="font-mono text-ink-3">{i.statement_id || i.section}</span> {i.message}</li>)}</ul>
              <p className="text-[11px] text-ink-3 mt-2">{w.qa_report.disclaimer}</p>
            </Card>
          )}

          <Card title="Revision history" pad={false}>
            <ul className="divide-y divide-line max-h-72 overflow-y-auto scroll-thin">
              {(data.revisions || []).map((r: any) => (
                <li key={r.id} className="px-4 py-2 text-xs"><b className="font-medium">{r.actor}</b> <span className="text-ink-3">({r.actor_role})</span> {humanize(r.action).toLowerCase()} {r.section_key && <span className="font-mono">{r.section_key}{r.statement_id ? `/${r.statement_id}` : ""}</span>}<div className="text-ink-3">{when(r.created_at)}</div></li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <StatementEditor wp={w.workpaper_id} section={editor?.section || ""} st={editor?.st} mode={editor?.mode || null} onClose={() => setEditor(null)} onDone={() => { setEditor(null); reload(); }} />
      <Modal open={!!revise} onClose={() => setRevise(null)} title={`Revise section with the agent`}
        footer={<><Button onClick={() => setRevise(null)}>Cancel</Button><Button variant="ai" icon={Wand2} loading={busy === "revise"} disabled={(revise?.text.length || 0) < 5}
          onClick={() => { const r = revise!; setRevise(null); act("revise", () => api.post(`/workpapers/${w.workpaper_id}/sections/${r.key}/revise`, { instruction: r.text }), "The agent is revising the section. It may only cite validated evidence."); }}>Send to agent</Button></>}>
        <Field label="Instruction" hint="The agent rewrites only this section, using its investigation tools if needed. New statements are validated against evidence like any other AI statement.">
          <textarea rows={4} className={inputCls} value={revise?.text || ""} onChange={(e) => setRevise(revise && { ...revise, text: e.target.value })} placeholder="e.g. Make the conclusion more specific about which exceptions remain open and their total amount." />
        </Field>
      </Modal>
    </>
  );
}
