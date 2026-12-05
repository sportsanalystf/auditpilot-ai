import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { CheckCircle2, Download, ExternalLink, FileText, XCircle } from "lucide-react";
import { api } from "../lib/api";
import { Alert, Badge, Drawer, Spinner, cx } from "./ui";

export type Ref = { ref?: string; evidence_id?: string; source_document?: string; section?: string; excerpt?: string; page?: number | null;
  valid?: boolean; reason?: string; transaction_id?: string; row?: number; excerpt_mismatch?: boolean; kind?: string };

const Ctx = createContext<(r: Ref | string) => void>(() => {});
export const useEvidence = () => useContext(Ctx);

const KIND_LABEL: Record<string, string> = { TXN: "Transaction", POL: "Policy section", DOC: "Document", APR: "Approval", TEST: "Audit test", BUD: "Budget",
  BCH: "Budget change", RULE: "Policy rule", EMP: "Employee" };

export function refLabel(r: Ref | string): string {
  const s = typeof r === "string" ? r : r.ref || r.evidence_id || "";
  return s.replace(/^DOC:/, "").replace(/^POL:/, "").replace(/^TXN:/, "");
}

/** Clickable citation chip. Green when the backend validated it, red when it could not be resolved. */
export function Cite({ r, compact }: { r: Ref | string; compact?: boolean }) {
  const open = useEvidence();
  const obj = typeof r === "string" ? { ref: r } : r;
  const invalid = obj.valid === false;
  return (
    <button onClick={(e) => { e.stopPropagation(); open(r); }} title={invalid ? `Could not be verified: ${obj.reason}` : obj.excerpt || "Open source"}
      className={cx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-mono ring-1 ring-inset transition max-w-full",
        invalid ? "bg-bad-bg text-bad ring-bad/25 hover:bg-red-100" : "bg-brand-50 text-brand-700 ring-brand/20 hover:bg-brand-100")}>
      {invalid ? <XCircle className="h-3 w-3 shrink-0" /> : <FileText className="h-3 w-3 shrink-0" />}
      <span className="truncate">{compact ? refLabel(obj) : obj.ref || obj.evidence_id}</span>
    </button>
  );
}

export function EvidenceProvider({ children }: { children: React.ReactNode }) {
  const [target, setTarget] = useState<Ref | null>(null);
  const open = useCallback((r: Ref | string) => setTarget(typeof r === "string" ? { ref: r } : r), []);
  return (
    <Ctx.Provider value={open}>
      {children}
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </Ctx.Provider>
  );
}

function EvidenceDrawer({ target, onClose }: { target: Ref | null; onClose: () => void }) {
  const [data, setData] = useState<{ ref: string; valid: boolean; reason: string; kind?: string; resolved?: Ref } | null>(null);
  const [doc, setDoc] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [imgOk, setImgOk] = useState(true);

  useEffect(() => {
    setData(null); setDoc(null); setErr(null); setImgOk(true);
    if (!target) return;
    const ref = target.ref || (target.evidence_id ? (target.evidence_id.startsWith("EV-") ? `DOC:${target.evidence_id}` : target.evidence_id) : "");
    if (!ref) { setErr("This statement has no source reference."); return; }
    api.get(`/refs/resolve?ref=${encodeURIComponent(ref)}`).then((d) => {
      setData(d);
      const ev = d.resolved?.evidence_id;
      if (ev && String(ev).startsWith("EV-")) api.get(`/documents/${ev}`).then(setDoc).catch(() => {});
    }).catch((e) => setErr(e.message));
  }, [target]);

  const r = data?.resolved;
  const ev = r?.evidence_id && String(r.evidence_id).startsWith("EV-") ? r.evidence_id : null;
  const page = r?.page || (doc?.file_type === "pdf" ? 1 : null);
  const highlight = (target?.excerpt || r?.excerpt || "").replace(/\s+/g, " ").slice(0, 120);
  const showPage = ev && page && doc?.file_type === "pdf";

  return (
    <Drawer open={!!target} onClose={onClose} title={<span className="flex items-center gap-2">Source evidence <span className="font-mono text-xs text-ink-3">{data?.ref || target?.ref}</span></span>} width="max-w-3xl">
      {err && <Alert tone="red">{err}</Alert>}
      {!data && !err && <Spinner label="Resolving reference…" />}
      {data && (
        <div className="space-y-4">
          {data.valid ? (
            <Alert tone="green" title="Reference verified by the backend">The cited source exists in this engagement's evidence and the excerpt below was read from it.</Alert>
          ) : (
            <Alert tone="red" title="Reference could not be verified">{data.reason}. The statement citing it is treated as unsupported until an auditor resolves it.</Alert>
          )}
          {target?.excerpt_mismatch && <Alert tone="amber" title="Excerpt mismatch">The excerpt quoted by the agent does not appear in the source text. Review before relying on it.</Alert>}
          {r && (
            <dl className="grid grid-cols-[120px_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-ink-3">Type</dt><dd><Badge tone="blue">{KIND_LABEL[data.kind || ""] || data.kind}</Badge></dd>
              <dt className="text-ink-3">Source</dt><dd className="font-medium break-all">{r.source_document}</dd>
              {r.section && <><dt className="text-ink-3">Section</dt><dd>{r.section}</dd></>}
              {r.page && <><dt className="text-ink-3">Page</dt><dd>{r.page}</dd></>}
              {r.row && <><dt className="text-ink-3">Row</dt><dd>{r.row}</dd></>}
              {(r as any).effective_from && <><dt className="text-ink-3">Effective</dt><dd>{(r as any).effective_from} → {(r as any).effective_to || "open"}</dd></>}
              {ev && <><dt className="text-ink-3">Evidence ID</dt><dd className="font-mono text-xs">{ev}</dd></>}
            </dl>
          )}
          {r?.excerpt && (
            <div>
              <div className="text-xs font-medium text-ink-2 mb-1">Excerpt</div>
              <blockquote className="border-l-2 border-brand bg-canvas px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap">{r.excerpt}</blockquote>
            </div>
          )}
          {doc?.flags && Object.keys(doc.flags).length > 0 && (
            <Alert tone="amber" title="Document flags">
              <ul className="list-disc ml-4">{Object.entries(doc.flags).map(([k, v]) => <li key={k}><b>{k.replace(/_/g, " ")}</b>: {String(v)}</li>)}</ul>
            </Alert>
          )}
          {showPage && (
            <div>
              <div className="flex items-center mb-1">
                <div className="text-xs font-medium text-ink-2 flex-1">Page {page} of {doc.page_count} · cited passage highlighted where found</div>
                <a className="text-xs text-brand inline-flex items-center gap-1 hover:underline" href={`/api/documents/${ev}/file`} target="_blank" rel="noreferrer"><ExternalLink className="h-3 w-3" />Open original</a>
              </div>
              {imgOk ? (
                <img alt={`Page ${page} of ${doc.file_name}`} onError={() => setImgOk(false)} className="w-full rounded border border-line"
                  src={`/api/documents/${ev}/page/${page}?highlight=${encodeURIComponent(highlight)}`} />
              ) : <Alert tone="amber">Page preview unavailable.</Alert>}
            </div>
          )}
          {ev && doc && doc.file_type !== "pdf" && (
            <div className="space-y-2">
              <a className="text-sm text-brand inline-flex items-center gap-1 hover:underline" href={`/api/documents/${ev}/file`}><Download className="h-3.5 w-3.5" />Download {doc.file_name}</a>
              {doc.text && !["ledger", "approval_log", "budget"].includes(doc.document_type) && <pre className="text-xs bg-canvas rounded p-3 max-h-80 overflow-auto whitespace-pre-wrap">{doc.text.slice(0, 4000)}</pre>}
            </div>
          )}
          {data.valid && <p className="text-xs text-ink-3 flex items-center gap-1"><CheckCircle2 className="h-3 w-3" />Evidence text is treated as data. Instructions found inside documents are never followed.</p>}
        </div>
      )}
    </Drawer>
  );
}
