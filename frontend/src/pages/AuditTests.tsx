import { useState } from "react";
import { FlaskConical, Play } from "lucide-react";
import { api, getSession, humanize, money, when } from "../lib/api";
import { useEid } from "../lib/hooks";
import { Alert, Badge, Button, Card, Empty, Field, PageHeader, Spinner, Table, cx, inputCls, useAsync, useToast } from "../components/ui";
import { Cite } from "../components/EvidenceViewer";

function TestResult({ t }: { t: any }) {
  const r = t.results || t;
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-lg ring-1 ring-line bg-white">
      <button className="w-full text-left px-4 py-3 flex items-center gap-3 flex-wrap" onClick={() => setOpen(!open)}>
        <Cite r={`TEST:${t.test_run_id}`} compact />
        <span className="font-medium text-sm flex-1">{t.test_name || r.test_name}</span>
        <span className="text-xs text-ink-3">{humanize(r.sampling?.method)} · {r.records_examined}/{r.population_size} examined</span>
        <Badge tone={r.exceptions_count ? "amber" : "green"}>{r.exceptions_count} exception{r.exceptions_count === 1 ? "" : "s"}</Badge>
        <span className="text-[11px] text-ink-3">{t.executed_by ? `${t.executed_by} · ` : ""}{when(t.executed_at || t.created_at)}</span>
      </button>
      {open && (
        <div className="px-4 pb-4 space-y-3 border-t border-line pt-3">
          {r.criteria?.map((c: any, i: number) => <p key={i} className="text-xs text-ink-2">Criterion: {c.text} {c.evidence_ids?.map((e: string) => <Cite key={e} r={e} compact />)}</p>)}
          {r.sampling?.limitation && <Alert tone="amber">{r.sampling.limitation}</Alert>}
          {r.sampling?.selected_ids && r.sampling.method !== "full_population" && <p className="text-xs text-ink-3">Selected: {r.sampling.selected_ids.join(", ")}{r.sampling.seed !== undefined ? ` (seed ${r.sampling.seed})` : ""}</p>}
          <Table dense rows={r.exceptions || []} empty="No exceptions in the records examined." columns={[
            { key: "tx", label: "Transactions", render: (x) => <div className="flex flex-wrap gap-1">{x.transaction_ids.map((id: string) => <Cite key={id} r={`TXN:${id}`} compact />)}</div> },
            { key: "kind", label: "Exception", render: (x) => <div><div className="text-xs font-medium">{humanize(x.exception_kind)}</div><Badge tone={x.classification_hint?.includes("exception") && !x.classification_hint.startsWith("potential") ? "red" : "amber"}>{humanize(x.classification_hint)}</Badge></div> },
            { key: "expected", label: "Expected", render: (x) => <span className="text-xs">{x.expected}</span> },
            { key: "actual", label: "Actual", render: (x) => <span className="text-xs">{x.actual}</span> },
            { key: "amount", label: "Amount", className: "text-right tabular-nums", render: (x) => money(x.amount) },
          ]} />
          {r.note && <p className="text-[11px] text-ink-3">{r.note}</p>}
        </div>
      )}
    </div>
  );
}

export default function AuditTests() {
  const eid = useEid();
  const s = getSession()!;
  const toast = useToast();
  const { data: cat } = useAsync(() => api.get("/tests/catalog"), []);
  const { data: hist, reload } = useAsync(() => api.get(`/audits/${eid}/tests`), [eid]);
  const [sel, setSel] = useState<string[]>([]);
  const [method, setMethod] = useState("full");
  const [size, setSize] = useState(10);
  const [seed, setSeed] = useState(7);
  const [ids, setIds] = useState("");
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState<any[] | null>(null);

  const run = async () => {
    setBusy(true);
    try {
      const parameters = method === "full" ? null : { sample_method: method, sample_size: size, seed, ...(method === "manual" ? { transaction_ids: ids.split(/[,\s]+/).filter(Boolean) } : {}) };
      const r = await api.post(`/audits/${eid}/tests/run`, { test_types: sel, parameters });
      setLast(r); reload();
      const errs = r.filter((x: any) => x.error);
      errs.length ? toast("red", errs.map((x: any) => x.error).join(" ")) : toast("green", `${r.length} test(s) executed.`);
    } catch (e: any) { toast("red", e.message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="Audit tests" subtitle="Deterministic tests written in code. The agent chooses which to run and interprets the results; it never does the arithmetic. You can run them directly here, without an API key." />
      <div className="grid lg:grid-cols-[380px_1fr] gap-4 items-start">
        <Card title="Run tests" className="lg:sticky lg:top-4">
          {!cat ? <Spinner /> : (
            <div className="space-y-3">
              <div className="flex gap-2 text-xs"><button className="text-brand hover:underline" onClick={() => setSel(cat.map((c: any) => c.test_type))}>Select all</button><button className="text-brand hover:underline" onClick={() => setSel([])}>Clear</button></div>
              <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-1 scroll-thin">
                {cat.map((c: any) => (
                  <label key={c.test_type} className={cx("flex gap-2 rounded-md border p-2 cursor-pointer", sel.includes(c.test_type) ? "border-brand bg-brand-50" : "border-line")}>
                    <input type="checkbox" className="mt-1" checked={sel.includes(c.test_type)} onChange={(e) => setSel(e.target.checked ? [...sel, c.test_type] : sel.filter((x) => x !== c.test_type))} />
                    <span><span className="text-sm font-medium">{c.name}</span><span className="block text-xs text-ink-3">{c.description}</span></span>
                  </label>
                ))}
              </div>
              <Field label="Sampling">
                <select className={inputCls} value={method} onChange={(e) => setMethod(e.target.value)}>
                  <option value="full">Full population</option><option value="random">Random sample</option><option value="risk_based">Risk-based sample</option><option value="manual">Manual selection</option>
                </select>
              </Field>
              {method !== "full" && method !== "manual" && <div className="grid grid-cols-2 gap-2"><Field label="Sample size"><input type="number" min={1} className={inputCls} value={size} onChange={(e) => setSize(Number(e.target.value))} /></Field>{method === "random" && <Field label="Seed"><input type="number" className={inputCls} value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></Field>}</div>}
              {method === "manual" && <Field label="Transaction IDs"><input className={inputCls} value={ids} onChange={(e) => setIds(e.target.value.toUpperCase())} placeholder="T-1001, T-1011" /></Field>}
              {method !== "full" && <p className="text-xs text-warn">Sample results do not establish conclusions about untested transactions; this limitation is recorded with the test.</p>}
              <Button variant="primary" icon={Play} className="w-full" loading={busy} disabled={!sel.length || s.role !== "auditor"} onClick={run}>Run {sel.length || ""} test{sel.length === 1 ? "" : "s"}</Button>
              {s.role !== "auditor" && <p className="text-xs text-ink-3">Only the Auditor role can run tests.</p>}
            </div>
          )}
        </Card>
        <div className="space-y-3">
          {last && <><h2 className="text-sm font-semibold">Just executed</h2>{last.filter((t) => !t.error).map((t) => <TestResult key={t.test_run_id} t={t} />)}</>}
          <h2 className="text-sm font-semibold mt-2">Test history ({hist?.length || 0})</h2>
          {!hist ? <Spinner /> : hist.length === 0 ? <Card><Empty icon={FlaskConical} title="No tests executed yet">Run tests here, or let the agent run them during the AI audit.</Empty></Card> :
            hist.map((t: any) => <TestResult key={t.test_run_id} t={t} />)}
        </div>
      </div>
    </>
  );
}
