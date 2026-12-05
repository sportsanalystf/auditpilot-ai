import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Bot, Download, Edit3, FileText, UploadCloud } from "lucide-react";
import { api, getSession, humanize, when } from "../lib/api";
import { useEid, useHealth } from "../lib/hooks";
import { Alert, Badge, Button, Card, Empty, Field, Modal, PageHeader, Spinner, Table, cx, inputCls, selectCls, useAsync, useToast } from "../components/ui";
import { UploadBox } from "../components/Upload";

function DocDetail({ ev, eid, included, onChanged }: { ev: string; eid: string; included: boolean; onChanged: () => void }) {
  const s = getSession()!;
  const toast = useToast();
  const health = useHealth();
  const { data: d, reload } = useAsync(() => api.get(`/documents/${ev}`), [ev]);
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<{ field: string; value: string; reason: string } | null>(null);
  const [ai, setAi] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [tx, setTx] = useState("");
  useEffect(() => { setPage(1); setAi(null); }, [ev]);
  useEffect(() => { setTx(d?.transaction_id || ""); }, [d]);
  if (!d) return <Spinner />;
  const flags = d.flags || {};
  const canEdit = s.role === "auditor" || s.role === "finance_manager";

  const run = async (k: string, fn: () => Promise<any>, ok?: string) => { setBusy(k); try { const r = await fn(); if (ok) toast("green", ok); return r; } catch (e: any) { toast("red", e.message); } finally { setBusy(""); } };

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2 flex-wrap">
        <div className="min-w-0 flex-1"><div className="font-mono text-xs text-ink-3">{d.evidence_id}</div><div className="font-semibold break-all">{d.file_name}</div>
          <div className="text-xs text-ink-3">{humanize(d.document_type)} · {d.file_type?.toUpperCase()} · {(d.size_bytes / 1024).toFixed(1)} KB · {d.page_count || 1} page(s) · uploaded by {d.uploaded_by} {when(d.uploaded_at)}</div></div>
        <a href={`/api/documents/${ev}/file`} target="_blank" rel="noreferrer"><Button size="sm" icon={Download}>Original</Button></a>
      </div>
      {Object.keys(flags).length > 0 && (
        <Alert tone="amber" title="Validation flags">
          <ul className="list-disc ml-4">{Object.entries(flags).map(([k, v]) => <li key={k}><b>{humanize(k)}</b>{v !== true ? `: ${typeof v === "object" ? JSON.stringify(v) : v}` : ""}</li>)}</ul>
          {(flags.contains_instruction_text || flags.contains_instructions) && <p className="mt-1 text-xs">This document contains text addressed to an AI system. It is treated strictly as data and the agent is told to ignore it.</p>}
        </Alert>
      )}
      <div className="grid sm:grid-cols-[1fr_auto_auto] gap-2 items-end">
        <Field label="Linked transaction"><input className={inputCls} value={tx} onChange={(e) => setTx(e.target.value.toUpperCase())} placeholder="e.g. T-1008" /></Field>
        <Button disabled={!["auditor", "administrator"].includes(s.role) || tx === (d.transaction_id || "")} loading={busy === "link"}
          onClick={() => run("link", () => api.patch(`/audits/${eid}/documents/${ev}`, { transaction_id: tx || null }), "Link saved.").then(() => { reload(); onChanged(); })}>Save link</Button>
        <Button variant={included ? "secondary" : "primary"} disabled={!["auditor", "administrator"].includes(s.role)} loading={busy === "inc"}
          onClick={() => run("inc", () => api.patch(`/audits/${eid}/documents/${ev}`, { included: !included }), included ? "Excluded from this engagement." : "Included in this engagement.").then(onChanged)}>{included ? "Exclude" : "Include"}</Button>
      </div>

      <div>
        <div className="flex items-center mb-2"><h3 className="text-sm font-semibold flex-1">Extracted fields</h3>
          <span className="text-xs text-ink-3 mr-2">method: {d.extraction_method || "—"} · {d.extraction_status}</span>
          <Button size="sm" variant="ai" icon={Bot} loading={busy === "ai"} disabled={!health?.api_key_configured || !d.text}
            onClick={() => run("ai", () => api.post(`/documents/${ev}/extract-ai`)).then((r) => r && setAi(r))}>Extract with Claude</Button>
        </div>
        <Table dense rows={Object.entries(d.extracted_fields || {}).filter(([, v]) => v !== null && v !== "").map(([k, v]) => ({ k, v }))} empty="No fields extracted." columns={[
          { key: "k", label: "Field", render: (r) => <span className="text-ink-2">{humanize(r.k)}</span> },
          { key: "v", label: "Value", render: (r) => <span className="font-mono text-xs">{String(r.v)}</span> },
          { key: "x", label: "", className: "text-right", render: (r) => canEdit ? <button className="text-xs text-brand hover:underline inline-flex items-center gap-1" onClick={() => setEdit({ field: r.k, value: String(r.v), reason: "" })}><Edit3 className="h-3 w-3" />Correct</button> : null },
        ]} />
        {canEdit && <button className="text-xs text-brand hover:underline mt-1.5" onClick={() => setEdit({ field: "", value: "", reason: "" })}>+ Add a field</button>}
      </div>

      {ai && (
        <div className="rounded-lg ring-1 ring-ai/25 bg-ai-bg p-3 text-sm">
          <div className="font-semibold text-violet-950 flex items-center gap-1.5"><Bot className="h-4 w-4" />Claude extraction</div>
          <p className="text-xs text-ink-3 mt-0.5">Values that do not appear verbatim in the document text were discarded ({Object.keys(ai.rejected_unverifiable || {}).length || (ai.rejected_unverifiable || []).length || 0}). Review before applying with "Correct".</p>
          <Table dense rows={Object.entries(ai.fields || {}).filter(([, v]) => v !== null).map(([k, v]) => ({ k, v }))} columns={[
            { key: "k", label: "Field", render: (r) => humanize(r.k) }, { key: "v", label: "Value", render: (r) => <span className="font-mono text-xs">{String(r.v)}</span> },
            { key: "cur", label: "Current", render: (r) => <span className={cx("font-mono text-xs", String(d.extracted_fields?.[r.k] ?? "") !== String(r.v) && "text-warn")}>{String(d.extracted_fields?.[r.k] ?? "—")}</span> }]} />
          
        </div>
      )}

      {d.corrections?.length > 0 && (
        <div><h3 className="text-sm font-semibold mb-1">Correction history</h3>
          <ul className="text-xs space-y-1">{d.corrections.map((c: any, i: number) => <li key={i}><b>{humanize(c.field)}</b>: <span className="line-through text-ink-3">{String(c.original ?? "—")}</span> → {String(c.corrected)} · {c.by} · “{c.reason}” · {when(c.at)}</li>)}</ul></div>
      )}

      <div>
        <div className="flex items-center mb-2"><h3 className="text-sm font-semibold flex-1">Preview</h3>
          {d.file_type === "pdf" && d.page_count > 1 && <div className="flex items-center gap-1 text-xs"><Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</Button><span className="px-1">Page {page} / {d.page_count}</span><Button size="sm" disabled={page >= d.page_count} onClick={() => setPage(page + 1)}>›</Button></div>}
        </div>
        {d.file_type === "pdf" ? <img alt={`Page ${page}`} className="w-full rounded border border-line" src={`/api/documents/${ev}/page/${page}`} /> :
          <pre className="text-xs bg-canvas rounded p-3 max-h-96 overflow-auto whitespace-pre-wrap">{d.text || "No readable text."}</pre>}
      </div>

      <Modal open={!!edit} onClose={() => setEdit(null)} title="Correct extracted field"
        footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" loading={busy === "fix"} disabled={!edit?.field || (edit?.reason.length || 0) < 3}
          onClick={() => run("fix", () => api.patch(`/documents/${ev}/fields`, { field: edit!.field, value: isNaN(Number(edit!.value)) || edit!.value === "" ? edit!.value : Number(edit!.value), reason: edit!.reason }), "Correction saved with audit trail.").then(() => { setEdit(null); reload(); })}>Save correction</Button></>}>
        {edit && <div className="space-y-3">
          <Field label="Field"><input className={inputCls} value={edit.field} onChange={(e) => setEdit({ ...edit, field: e.target.value })} /></Field>
          <Field label="Corrected value"><input className={inputCls} value={edit.value} onChange={(e) => setEdit({ ...edit, value: e.target.value })} /></Field>
          <Field label="Reason (required)"><input className={inputCls} value={edit.reason} onChange={(e) => setEdit({ ...edit, reason: e.target.value })} placeholder="e.g. OCR misread the total; verified against the original receipt." /></Field>
        </div>}
      </Modal>
    </div>
  );
}

export default function Evidence() {
  const eid = useEid();
  const { data: e, reload } = useAsync(() => api.get(`/audits/${eid}`), [eid]);
  const [sel, setSel] = useState<string | null>(null);
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [up, setUp] = useState(false);
  const docs = useMemo(() => (e?.documents || []).filter((d: any) => (!type || d.document_type === type || (type === "_flagged" && d.flags && Object.keys(d.flags).length)) &&
    (!q || `${d.evidence_id} ${d.file_name} ${d.transaction_id}`.toLowerCase().includes(q.toLowerCase()))), [e, type, q]);
  const types = [...new Set((e?.documents || []).map((d: any) => d.document_type))] as string[];
  const cur = (e?.documents || []).find((d: any) => d.evidence_id === sel);

  return (
    <>
      <PageHeader title="Evidence repository" subtitle="Every document attached to this engagement, with extraction results, validation flags and the audit trail of corrections."
        actions={<Button variant="primary" icon={UploadCloud} onClick={() => setUp(true)}>Upload evidence</Button>} />
      {!e ? <Spinner /> : (
        <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-4 items-start">
          <Card pad={false}>
            <div className="p-3 border-b border-line flex gap-2 flex-wrap">
              <input className={cx(inputCls, "flex-1 min-w-[140px]")} placeholder="Search ID, file or transaction…" value={q} onChange={(x) => setQ(x.target.value)} />
              <select className={selectCls} value={type} onChange={(x) => setType(x.target.value)}><option value="">All types ({e.documents.length})</option><option value="_flagged">Flagged only</option>{types.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}</select>
            </div>
            <div className="max-h-[70vh] overflow-y-auto scroll-thin">
              <Table dense rows={docs} onRow={(r) => setSel(r.evidence_id)} selected={(r) => r.evidence_id === sel} columns={[
                { key: "evidence_id", label: "ID", render: (r) => <span className="font-mono text-xs">{r.evidence_id}</span> },
                { key: "file_name", label: "File", render: (r) => <span className={cx("inline-flex items-center gap-1.5", !r.included && "text-ink-3 line-through")}><FileText className="h-3.5 w-3.5 text-ink-3 shrink-0" /><span className="truncate max-w-[220px]">{r.file_name}</span></span> },
                { key: "document_type", label: "Type", render: (r) => <span className="text-xs">{humanize(r.document_type)}</span> },
                { key: "transaction_id", label: "Txn", render: (r) => <span className="font-mono text-xs">{r.transaction_id || "—"}</span> },
                { key: "flags", label: "", render: (r) => r.flags && Object.keys(r.flags).length ? <Badge tone="amber" title={Object.keys(r.flags).join(", ")}><AlertTriangle className="h-3 w-3" />{Object.keys(r.flags).length}</Badge> : r.extraction_status !== "ok" ? <Badge tone="red">{r.extraction_status}</Badge> : null },
              ]} />
            </div>
          </Card>
          <Card className="xl:sticky xl:top-4">{sel && cur ? <DocDetail key={sel} ev={sel} eid={eid} included={!!cur.included} onChanged={reload} /> : <Empty icon={FileText} title="Select a document">Preview it, check extracted fields and correct them with a reason.</Empty>}</Card>
        </div>
      )}
      <Modal open={up} onClose={() => setUp(false)} title="Upload evidence"><UploadBox eid={eid} onDone={() => reload()} /></Modal>
    </>
  );
}
