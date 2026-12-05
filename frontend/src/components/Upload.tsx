import { useRef, useState } from "react";
import { CheckCircle2, UploadCloud, XCircle } from "lucide-react";
import { api } from "../lib/api";
import { Button, cx, inputCls } from "./ui";

const CATS = [["", "Auto-detect"], ["receipt", "Receipt / invoice"], ["ledger", "Transaction ledger (CSV/XLSX)"], ["budget", "Budget schedule (XLSX)"],
  ["approval_log", "Approval log (CSV)"], ["approval_memo", "Approval memo"], ["policy", "Policy document"], ["other", "Other supporting document"]];

export function UploadBox({ eid, transactionId, onDone, compact }: { eid: string; transactionId?: string; onDone?: (results: any[]) => void; compact?: boolean }) {
  const [files, setFiles] = useState<File[]>([]);
  const [cat, setCat] = useState(transactionId ? "receipt" : "");
  const [tx, setTx] = useState(transactionId || "");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<any[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const send = async () => {
    if (!files.length) return;
    setBusy(true); setErr(null);
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    if (cat) fd.append("category", cat);
    if (tx) fd.append("transaction_id", tx);
    try {
      const r = await api.upload(`/audits/${eid}/upload`, fd);
      setResults(r.results); setFiles([]);
      onDone?.(r.results);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-3">
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); setFiles([...files, ...Array.from(e.dataTransfer.files)]); }}
        onClick={() => input.current?.click()}
        className={cx("border-2 border-dashed rounded-lg text-center cursor-pointer transition", compact ? "p-4" : "p-6", drag ? "border-brand bg-brand-50" : "border-line hover:border-ink-3/40 bg-canvas/50")}>
        <UploadCloud className="h-6 w-6 mx-auto text-ink-3" />
        <div className="text-sm mt-1.5"><span className="font-medium text-brand">Choose files</span> or drag them here</div>
        <div className="text-xs text-ink-3 mt-0.5">PDF, CSV, XLSX, DOCX or TXT · max 15 MB each. Files are validated, hashed for duplicates and scanned for embedded instructions.</div>
        <input ref={input} type="file" multiple hidden accept=".pdf,.csv,.xlsx,.docx,.txt" onChange={(e) => { setFiles([...files, ...Array.from(e.target.files || [])]); e.target.value = ""; }} />
      </div>
      {files.length > 0 && <ul className="text-sm space-y-1">{files.map((f, i) => <li key={i} className="flex justify-between gap-2"><span className="truncate">{f.name}</span><button className="text-xs text-ink-3 hover:text-bad" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button></li>)}</ul>}
      <div className={cx("grid gap-2", compact ? "grid-cols-1" : "sm:grid-cols-[1fr_1fr_auto]")}>
        <select className={inputCls} value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">{CATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <input className={inputCls} placeholder="Link to transaction (e.g. T-1008)" value={tx} onChange={(e) => setTx(e.target.value.toUpperCase())} />
        <Button variant="primary" icon={UploadCloud} loading={busy} disabled={!files.length} onClick={send}>Upload {files.length ? `(${files.length})` : ""}</Button>
      </div>
      {err && <div className="text-sm text-bad">{err}</div>}
      {results && (
        <ul className="text-sm space-y-1.5">
          {results.map((r, i) => (
            <li key={i} className="flex gap-2 items-start">
              {r.ok ? <CheckCircle2 className="h-4 w-4 text-ok mt-0.5 shrink-0" /> : <XCircle className="h-4 w-4 text-bad mt-0.5 shrink-0" />}
              <div className="min-w-0">
                <div className="truncate"><b>{r.file}</b> {r.ok ? <>→ <span className="font-mono text-xs">{r.evidence_id}</span> · {r.document_type?.replace(/_/g, " ")}{r.transaction_id ? ` · linked to ${r.transaction_id}` : ""}</> : <span className="text-bad">{r.error}</span>}</div>
                {r.ok && r.flags && Object.keys(r.flags).length > 0 && <div className="text-xs text-warn">Flags: {Object.entries(r.flags).map(([k, v]) => `${k.replace(/_/g, " ")}${v === true ? "" : `: ${v}`}`).join("; ")}</div>}
                {r.processing?.problems?.length > 0 && <div className="text-xs text-warn">{r.processing.problems.length} data problem(s): {r.processing.problems.slice(0, 3).map((p: any) => typeof p === "string" ? p : p.message || JSON.stringify(p)).join("; ")}</div>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
