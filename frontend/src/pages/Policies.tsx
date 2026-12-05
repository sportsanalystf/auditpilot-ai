import { useState } from "react";
import { AlertTriangle, Search, UploadCloud } from "lucide-react";
import { api, getSession, humanize } from "../lib/api";
import { Alert, Badge, Button, Card, Empty, Field, Modal, PageHeader, Spinner, Table, Tabs, cx, inputCls, useAsync, useToast } from "../components/ui";
import { Cite } from "../components/EvidenceViewer";

function Docs({ docs }: { docs: any[] }) {
  const [sel, setSel] = useState<string | null>(docs[0]?.doc_key || null);
  const { data } = useAsync(() => sel ? api.get(`/policies/${encodeURIComponent(sel)}`) : Promise.resolve(null), [sel]);
  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] gap-4 items-start">
      <Card pad={false}>
        <Table rows={docs} onRow={(r) => setSel(r.doc_key)} selected={(r) => r.doc_key === sel} columns={[
          { key: "title", label: "Policy", render: (r) => <div><div className="font-medium">{r.title}</div><div className="text-xs text-ink-3 font-mono">{r.doc_key}</div></div> },
          { key: "eff", label: "Effective", render: (r) => <span className="text-xs whitespace-nowrap">{r.effective_from} → {r.effective_to || "open"}</span> },
          { key: "chunks", label: "Sections", className: "text-right tabular-nums" },
          { key: "status", label: "", render: (r) => <Badge tone={r.status === "active" ? "green" : "gray"}>{r.status}</Badge> },
        ]} />
      </Card>
      <Card title={data?.title} subtitle={data ? `${data.owner || ""} · v${data.version} · ${data.file_name}` : undefined}>
        {!data ? <Spinner /> : (
          <ul className="space-y-3">
            {data.chunks.map((c: any) => (
              <li key={c.chunk_id || c.section} className="text-sm">
                <div className="flex items-center gap-2"><Cite r={`POL:${data.doc_key}#${c.section}`} compact /><span className="font-medium">{c.section_title || c.section}</span><span className="text-xs text-ink-3 ml-auto">p.{c.page}</span></div>
                <p className="text-ink-2 mt-1 text-[13px] leading-relaxed whitespace-pre-wrap">{c.text}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function Rules({ rules, conflicts, reload }: { rules: any[]; conflicts: any[]; reload: () => void }) {
  const s = getSession()!;
  const toast = useToast();
  const [edit, setEdit] = useState<any>(null);
  const conflictIds = new Set(conflicts.flatMap((c) => c.rules.map((r: any) => r.rule_id)));
  const save = async () => {
    try { await api.patch(`/policies/rules/${edit.rule_id}`, { value: Number(edit.value), status: edit.status, effective_to: edit.effective_to || null }); toast("green", `${edit.rule_id} updated and logged.`); setEdit(null); reload(); }
    catch (e: any) { toast("red", e.message); }
  };
  return (
    <>
      <p className="text-sm text-ink-3 mb-3">Structured rules are what the deterministic tests use for thresholds. Each is tied to a policy section and effective window. {s.role !== "administrator" && "Only an Administrator can edit them."}</p>
      <Card pad={false}>
        <Table dense rows={rules} columns={[
          { key: "rule_id", label: "Rule", render: (r) => <Cite r={`RULE:${r.rule_id}`} compact /> },
          { key: "rule_key", label: "Key", render: (r) => <span className="text-xs">{humanize(r.rule_key)}{conflictIds.has(r.rule_id) && <AlertTriangle className="inline h-3 w-3 text-warn ml-1" />}</span> },
          { key: "value", label: "Value", className: "text-right tabular-nums", render: (r) => <span className="font-medium">{r.value} <span className="text-ink-3 text-xs font-normal">{r.unit}</span></span> },
          { key: "src", label: "Source", render: (r) => <span className="text-xs">{r.policy_id} v{r.version} s.{r.section} p.{r.page}</span> },
          { key: "eff", label: "Effective", render: (r) => <span className="text-xs whitespace-nowrap">{r.effective_from} → {r.effective_to || "open"}</span> },
          { key: "description", label: "Description", render: (r) => <span className="text-xs text-ink-2">{r.description}</span> },
          { key: "status", label: "Status", render: (r) => <Badge tone={r.status === "active" ? "green" : r.status === "proposed" ? "amber" : "gray"}>{r.status}</Badge> },
          { key: "x", label: "", render: (r) => s.role === "administrator" ? <button className="text-xs text-brand hover:underline" onClick={() => setEdit({ ...r })}>Edit</button> : null },
        ]} />
      </Card>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.rule_id}`} footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" onClick={save}>Save</Button></>}>
        {edit && <div className="space-y-3">
          <p className="text-sm text-ink-2">{edit.description} ({edit.policy_id} v{edit.version} s.{edit.section})</p>
          <Field label={`Value (${edit.unit})`}><input type="number" className={inputCls} value={edit.value} onChange={(e) => setEdit({ ...edit, value: e.target.value })} /></Field>
          <Field label="Status"><select className={inputCls} value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}><option>active</option><option>proposed</option><option>retired</option></select></Field>
          <Field label="Effective to"><input type="date" className={inputCls} value={edit.effective_to || ""} onChange={(e) => setEdit({ ...edit, effective_to: e.target.value })} /></Field>
          <Alert tone="amber">Changes affect future test runs and are recorded in the audit log with before/after values.</Alert>
        </div>}
      </Modal>
    </>
  );
}

function SearchTab() {
  const [q, setQ] = useState("What is the maximum allowable hotel lodging reimbursement per night?");
  const [period, setPeriod] = useState({ s: "2025-07-01", e: "2026-06-30" });
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); try { setRes(await api.post("/policies/search", { query: q, period_start: period.s, period_end: period.e })); } finally { setBusy(false); } };
  return (
    <>
      <Card className="mb-4">
        <div className="grid md:grid-cols-[1fr_150px_150px_auto] gap-2 items-end">
          <Field label="Query"><input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} /></Field>
          <Field label="Audit period from"><input type="date" className={inputCls} value={period.s} onChange={(e) => setPeriod({ ...period, s: e.target.value })} /></Field>
          <Field label="to"><input type="date" className={inputCls} value={period.e} onChange={(e) => setPeriod({ ...period, e: e.target.value })} /></Field>
          <Button variant="primary" icon={Search} loading={busy} onClick={go}>Search</Button>
        </div>
        <p className="text-xs text-ink-3 mt-2">This is the same retrieval the agent's <span className="font-mono">search_audit_policy</span> tool uses: local LSA embeddings in FAISS plus keyword scoring, with effective-date checks and rule-conflict detection. No data leaves your machine for retrieval.</p>
      </Card>
      {res && (
        <div className="space-y-3">
          {res.policy_conflicts?.length > 0 && <Alert tone="amber" title="Conflicting rules for this period">{res.policy_conflicts.map((c: any) => <div key={c.rule_key}>{humanize(c.rule_key)}: {(c.sources || c.rules || []).map((r: any) => `${r.policy_id} v${r.version} s.${r.section} = ${r.value} ${r.unit}`).join(" vs ")}. {c.message}</div>)}</Alert>}
          {res.note && <p className="text-xs text-ink-3">{res.note}</p>}
          {res.results.map((h: any) => (
            <Card key={h.evidence_id}>
              <div className="flex items-center gap-2 flex-wrap"><Cite r={h.evidence_id} /><span className="font-medium text-sm">{h.document} v{h.version} · s.{h.section} {h.section_title}</span>
                <Badge tone={h.in_effect_for_audit_period ? "green" : "gray"}>{h.in_effect_for_audit_period ? "In effect for period" : "Not in effect"}</Badge>
                <span className="ml-auto text-xs text-ink-3 tabular-nums">relevance {h.relevance} (semantic {h.semantic_score} · keyword {h.keyword_score}) · p.{h.page}</span></div>
              <p className="text-sm text-ink-2 mt-2">{h.excerpt}</p>
              <p className="text-[11px] text-ink-3 mt-1">Effective {h.effective_from} → {h.effective_to || "open"} · {h.file_name}</p>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

export default function Policies() {
  const s = getSession()!;
  const toast = useToast();
  const { data, reload } = useAsync(() => api.get("/policies"), []);
  const [tab, setTab] = useState("docs");
  const [up, setUp] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const upload = async () => {
    if (!file) return;
    setBusy(true);
    try { const fd = new FormData(); fd.append("file", file); const r = await api.upload("/policies/upload", fd); toast("green", `Ingested ${r.doc_key}: ${r.chunks} sections indexed${(Array.isArray(r.proposed_rules) ? r.proposed_rules.length : r.proposed_rules) ? `, ${Array.isArray(r.proposed_rules) ? r.proposed_rules.length : r.proposed_rules} rule(s) proposed for review` : ""}.`); setUp(false); setFile(null); reload(); }
    catch (e: any) { toast("red", e.message); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title="Policy library" subtitle="Versioned policy documents, section-level chunks, structured rules and detected conflicts."
        actions={s.role === "administrator" ? <Button variant="primary" icon={UploadCloud} onClick={() => setUp(true)}>Upload policy</Button> : undefined} />
      {!data ? <Spinner /> : (
        <>
          {data.conflicts.length > 0 && <div className="mb-4"><Alert tone="amber" title={`${data.conflicts.length} rule conflict(s) in FY2026`}>
            {data.conflicts.map((c: any) => <div key={c.rule_key}>{humanize(c.rule_key)}: {c.rules.map((r: any) => `${r.policy_id} v${r.version} s.${r.section} (${r.value} ${r.unit})`).join(" vs ")}. The agent must ask an auditor which applies.</div>)}
          </Alert></div>}
          <Tabs value={tab} onChange={setTab} tabs={[{ key: "docs", label: `Documents (${data.documents.length})` }, { key: "rules", label: `Rules (${data.rules.length})` }, { key: "search", label: "Search (RAG)" }]} />
          {tab === "docs" && (data.documents.length ? <Docs docs={data.documents} /> : <Empty title="No policies" />)}
          {tab === "rules" && <Rules rules={data.rules} conflicts={data.conflicts} reload={reload} />}
          {tab === "search" && <SearchTab />}
        </>
      )}
      <Modal open={up} onClose={() => setUp(false)} title="Upload a policy document" footer={<><Button onClick={() => setUp(false)}>Cancel</Button><Button variant="primary" loading={busy} disabled={!file} onClick={upload}>Upload & index</Button></>}>
        <div className="space-y-3">
          <input type="file" accept=".pdf,.docx,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)} className={cx(inputCls, "py-2")} />
          <p className="text-xs text-ink-3">The header should state the policy ID, version and effective date. Sections are chunked and indexed; numeric thresholds are proposed as rules with status "proposed" until an administrator activates them.</p>
        </div>
      </Modal>
    </>
  );
}
