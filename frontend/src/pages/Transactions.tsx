import { useState } from "react";
import { Flag } from "lucide-react";
import { api, humanize, money } from "../lib/api";
import { useEid } from "../lib/hooks";
import { Alert, Badge, Button, Card, Kpi, PageHeader, Pill, REVIEW, Spinner, Table, Tabs, cx, inputCls, useAsync } from "../components/ui";
import { Cite } from "../components/EvidenceViewer";
import { C, HBar } from "../components/charts";

function Ledger({ eid }: { eid: string }) {
  const [f, setF] = useState({ employee_id: "", category: "", start_date: "", end_date: "", q: "" });
  const [applied, setApplied] = useState(f);
  const qs = new URLSearchParams(Object.entries(applied).filter(([, v]) => v) as any).toString();
  const { data, error } = useAsync(() => api.get(`/audits/${eid}/transactions${qs ? `?${qs}` : ""}`), [eid, qs]);
  return (
    <>
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-[repeat(5,minmax(0,1fr))_auto_auto] gap-2 mb-3 items-center">
        <input className={inputCls} placeholder="Employee ID" value={f.employee_id} onChange={(e) => setF({ ...f, employee_id: e.target.value.toUpperCase() })} />
        <input className={inputCls} placeholder="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
        <input type="date" className={inputCls} value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} aria-label="From" />
        <input type="date" className={inputCls} value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} aria-label="To" />
        <input className={inputCls} placeholder="Search text" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} onKeyDown={(e) => e.key === "Enter" && setApplied(f)} />
        <Button variant="primary" onClick={() => setApplied(f)}>Apply</Button>
        <Button variant="ghost" onClick={() => { const z = { employee_id: "", category: "", start_date: "", end_date: "", q: "" }; setF(z); setApplied(z); }}>Clear</Button>
      </div>
      {error && <Alert tone="red">{error}</Alert>}
      {!data ? <Spinner /> : (
        <div className="grid xl:grid-cols-[1fr_320px] gap-4 items-start">
          <Card pad={false} subtitle={data.note} title={`${data.count} transactions · ${money(data.total_amount)}${data.truncated ? ` (showing ${data.returned})` : ""}`}>
            <Table dense rows={data.records} columns={[
              { key: "transaction_id", label: "ID", render: (r) => <Cite r={`TXN:${r.transaction_id}`} compact /> },
              { key: "transaction_date", label: "Date", render: (r) => <span className="text-xs whitespace-nowrap">{r.transaction_date}</span> },
              { key: "employee", label: "Employee", render: (r) => <div className="text-xs"><div>{r.employee_name}</div><div className="text-ink-3">{r.employee_id}</div></div> },
              { key: "expense_category", label: "Category", render: (r) => <span className="text-xs">{r.expense_category}</span> },
              { key: "merchant", label: "Merchant / description", render: (r) => <div className="text-xs max-w-[260px]"><div className="truncate">{r.merchant}</div><div className="text-ink-3 truncate">{r.description}</div></div> },
              { key: "amount", label: "Amount", className: "text-right tabular-nums", render: (r) => money(r.amount) },
              { key: "approval_status", label: "Approval", render: (r) => <Badge tone={r.approval_status === "Approved" ? "green" : "amber"}>{r.approval_status || "—"}</Badge> },
              { key: "receipt_id", label: "Receipt", render: (r) => <span className="font-mono text-[11px]">{r.receipt_id || <span className="text-bad">none</span>}</span> },
              { key: "findings", label: "Findings", render: (r) => r.findings.length ? <div className="flex flex-col gap-0.5">{r.findings.map((x: any) => <span key={x.finding_id} className="inline-flex items-center gap-1 text-[11px]"><Flag className="h-3 w-3 text-warn" />{x.finding_id} <Pill map={REVIEW} value={x.review_status} /></span>)}</div> : null },
            ]} />
          </Card>
          <Card title="Totals by category"><HBar data={Object.entries(data.totals_by_category || {}).map(([k, v]) => ({ k, v })).sort((a: any, b: any) => b.v - a.v)} x="v" y="k" height={Math.max(160, Object.keys(data.totals_by_category || {}).length * 26)} /></Card>
        </div>
      )}
    </>
  );
}

function Recon({ eid }: { eid: string }) {
  const [g, setG] = useState("employee");
  const { data, error } = useAsync(() => api.get(`/audits/${eid}/reconciliation?group_by=${g}`), [eid, g]);
  const over = (data?.rows || []).filter((r: any) => r.over_budget > 0);
  return (
    <>
      <div className="flex gap-2 mb-3 items-center"><span className="text-sm text-ink-2">Group by</span>
        {["employee", "budget", "category", "department"].map((x) => <Button key={x} size="sm" variant={g === x ? "primary" : "secondary"} onClick={() => setG(x)}>{humanize(x)}</Button>)}</div>
      {error && <Alert tone="red">{error}</Alert>}
      {!data ? <Spinner /> : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
            <Kpi label="Approved budget" value={money(data.rows.reduce((a: number, r: any) => a + (r.approved_budget || 0), 0))} />
            <Kpi label="Submitted" value={money(data.rows.reduce((a: number, r: any) => a + (r.total_submitted || 0), 0))} />
            <Kpi label="Reimbursed" value={money(data.rows.reduce((a: number, r: any) => a + (r.total_reimbursed || 0), 0))} />
            <Kpi label="Over budget" value={over.length ? `${over.length} · ${money(over.reduce((a: number, r: any) => a + r.over_budget, 0))}` : "None"} tone={over.length ? "red" : "green"} />
          </div>
          <div className="grid xl:grid-cols-[1fr_360px] gap-4 items-start">
            <Card pad={false} title="Budget reconciliation" subtitle="Computed by the backend from the ledger and budget schedule. The agent receives exactly these numbers.">
              <Table dense rows={data.rows} columns={[
                { key: "group", label: humanize(g), render: (r) => <div className="text-xs"><div className="font-medium">{r.employee_name || r.group}</div>{r.employee_name && <div className="text-ink-3">{r.group}</div>}</div> },
                { key: "approved_budget", label: "Budget", className: "text-right tabular-nums", render: (r) => money(r.approved_budget) },
                { key: "total_submitted", label: "Submitted", className: "text-right tabular-nums", render: (r) => money(r.total_submitted) },
                { key: "total_reimbursed", label: "Reimbursed", className: "text-right tabular-nums", render: (r) => money(r.total_reimbursed) },
                { key: "remaining", label: "Remaining", className: "text-right tabular-nums", render: (r) => <span className={r.remaining < 0 ? "text-bad font-medium" : ""}>{money(r.remaining)}</span> },
                { key: "utilization_pct", label: "Used", className: "w-32", render: (r) => r.utilization_pct == null ? "—" : (
                  <div className="flex items-center gap-1.5"><div className="h-1.5 flex-1 bg-canvas rounded"><div className={cx("h-1.5 rounded", r.utilization_pct > 100 ? "bg-bad" : r.utilization_pct > 85 ? "bg-amber-500" : "bg-brand")} style={{ width: `${Math.min(100, r.utilization_pct)}%` }} /></div><span className="text-[11px] tabular-nums w-10 text-right">{r.utilization_pct}%</span></div>) },
                { key: "transactions", label: "Txns", className: "text-right tabular-nums" },
                { key: "ev", label: "Source", render: (r) => r.evidence_ids?.[0] ? <Cite r={r.evidence_ids[0]} compact /> : null },
              ]} />
            </Card>
            <Card title="Utilization"><HBar data={data.rows.filter((r: any) => r.utilization_pct != null).map((r: any) => ({ ...r, label: r.employee_name || r.group }))} x="utilization_pct" y="label" format={(n) => `${n}%`}
              colors={(r) => r.utilization_pct > 100 ? C.red : C.primary} height={Math.max(180, data.rows.length * 24)} /></Card>
          </div>
        </>
      )}
    </>
  );
}

function Changes({ eid }: { eid: string }) {
  const { data } = useAsync(() => api.get(`/audits/${eid}/budget-changes`), [eid]);
  if (!data) return <Spinner />;
  return (
    <Card pad={false} title="Budget reallocations" subtitle="POL-BUD s.4: reallocations above $250 need chair and finance approval.">
      <Table rows={data} columns={[
        { key: "change_id", label: "ID", render: (r) => <Cite r={`BCH:${r.change_id}`} compact /> },
        ...Object.keys(data[0] || {}).filter((k) => k !== "change_id").map((k) => ({ key: k, label: humanize(k), render: (r: any) => typeof r[k] === "number" ? money(r[k]) : String(r[k] ?? "—") })),
      ]} />
    </Card>
  );
}

export default function Transactions() {
  const eid = useEid();
  const [tab, setTab] = useState("ledger");
  return (
    <>
      <PageHeader title="Transactions & reconciliation" subtitle="The same scoped data the agent's tools return. Totals are calculated in code, never by the model." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "ledger", label: "Ledger" }, { key: "recon", label: "Budget reconciliation" }, { key: "changes", label: "Budget changes" }]} />
      {tab === "ledger" && <Ledger eid={eid} />}
      {tab === "recon" && <Recon eid={eid} />}
      {tab === "changes" && <Changes eid={eid} />}
    </>
  );
}
