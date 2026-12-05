import { useEffect, useState } from "react";
import { api, humanize, money0 } from "../lib/api";
import { Alert, Badge, Card, Field, Kpi, PageHeader, Spinner, Table, Tabs, inputCls, useAsync } from "../components/ui";
import { C, HBar, VBar } from "../components/charts";

const LABELS: Record<string, [string, string]> = {
  audits_per_year: ["Audits per year", "Engagements across the audit function"], workpapers_per_audit: ["Workpapers per audit", ""],
  manual_hours_per_workpaper: ["Manual hours per workpaper", "Baseline from your time study"], hourly_cost: ["Loaded hourly cost (USD)", "Salary plus benefits and overhead"],
  time_saved_pct: ["Time saved (%)", "Hypothesis to validate in a pilot"], subscription_cost: ["Annual subscription (USD)", "Proposed mid-market tier"],
  ai_cost_per_workpaper: ["API cost per workpaper (USD)", "Replace with measured cost from API usage"],
};
const CAT_COLORS = ["#1D4ED8", "#60A5FA", "#0E7490", "#14B8A6", "#A16207", "#D97706", "#7C3AED", "#A7B4CC", "#475569", "#B91C1C"];

function Roi() {
  const [a, setA] = useState<Record<string, number> | null>(null);
  const [res, setRes] = useState<any>(null);
  useEffect(() => { api.get("/roi").then((d) => { setA(d.assumptions); setRes(d); }); }, []);
  useEffect(() => {
    if (!a) return;
    const t = setTimeout(() => api.get(`/roi?${new URLSearchParams(Object.entries(a).map(([k, v]) => [k, String(v)])).toString()}`).then(setRes).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [a]);
  if (!a || !res) return <Spinner />;
  const r = res.results;
  return (
    <div className="grid lg:grid-cols-[360px_1fr] gap-4 items-start">
      <Card title="Assumptions" subtitle="Edit any value; results recalculate on the server">
        <div className="space-y-3">
          {Object.keys(LABELS).map((k) => (
            <Field key={k} label={LABELS[k][0]} hint={LABELS[k][1] || undefined}>
              <input type="number" step="any" className={inputCls} value={a[k]} onChange={(e) => setA({ ...a, [k]: e.target.value === "" ? 0 : Number(e.target.value) })} />
            </Field>
          ))}
          {res.measured.measured_cost_per_audit_run != null && (
            <button className="text-xs text-brand hover:underline" onClick={() => setA({ ...a, ai_cost_per_workpaper: Number((res.measured.measured_cost_per_audit_run / Math.max(1, a.workpapers_per_audit)).toFixed(4)) })}>
              Use measured API cost (${res.measured.measured_cost_per_audit_run.toFixed(3)} per audit run ÷ workpapers per audit)</button>
          )}
        </div>
      </Card>
      <div className="space-y-4">
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
          <Kpi label="Hours saved / year" value={r.annual_hours_saved.toLocaleString()} hint={`of ${r.annual_manual_hours.toLocaleString()} manual hours`} />
          <Kpi label="Labor value" value={money0(r.annual_labor_value)} />
          <Kpi label="Platform cost" value={money0(r.total_platform_cost)} hint={`incl. ${money0(r.annual_ai_cost)} API`} />
          <Kpi label="Net benefit" value={money0(r.net_annual_benefit)} tone={r.net_annual_benefit >= 0 ? "green" : "red"} hint={r.roi_pct != null ? `ROI ${r.roi_pct}% · payback ${r.payback_months ?? "—"} mo` : undefined} />
        </div>
        <Alert tone="amber">{res.note}</Alert>
        <Card title="Formula">
          <div className="text-sm font-mono text-ink-2 space-y-1 leading-relaxed">
            <div>manual hours = audits × workpapers × hours = {a.audits_per_year} × {a.workpapers_per_audit} × {a.manual_hours_per_workpaper} = {r.annual_manual_hours.toLocaleString()}</div>
            <div>hours saved = manual hours × {a.time_saved_pct}% = {r.annual_hours_saved.toLocaleString()}</div>
            <div>labor value = hours saved × ${a.hourly_cost} = {money0(r.annual_labor_value)}</div>
            <div>platform cost = subscription + (audits × workpapers × ${a.ai_cost_per_workpaper}) = {money0(r.total_platform_cost)}</div>
            <div>net benefit = labor value − platform cost = {money0(r.net_annual_benefit)}</div>
          </div>
        </Card>
        <Card title="Measured to date (this deployment)">
          <div className="grid grid-cols-3 gap-3 text-sm">
            <div><div className="text-xs text-ink-3">API cost</div><div className="font-semibold">${res.measured.api_cost_usd_to_date.toFixed(3)}</div></div>
            <div><div className="text-xs text-ink-3">Audit runs</div><div className="font-semibold">{res.measured.audit_runs}</div></div>
            <div><div className="text-xs text-ink-3">Cost per completed audit run</div><div className="font-semibold">{res.measured.measured_cost_per_audit_run != null ? `$${res.measured.measured_cost_per_audit_run.toFixed(3)}` : "Not yet measured"}</div></div>
          </div>
        </Card>
        <Card title="Proposed pricing tiers" subtitle="Experiments to test with pilot customers, not validated prices">
          <Table rows={res.pricing_tiers} columns={[{ key: "tier", label: "Segment", render: (t) => <span className="font-medium">{t.tier}</span> }, { key: "price", label: "Price" }, { key: "includes", label: "Includes", render: (t) => <span className="text-xs text-ink-2">{t.includes}</span> }]} />
        </Card>
        <Card title="Total cost of ownership is more than inference">
          <ul className="text-sm text-ink-2 grid sm:grid-cols-2 gap-x-6 gap-y-1 list-disc ml-4">
            {["Claude API inference (measured on the API usage page)", "Hosting, storage and backups", "Embedding and re-indexing compute", "Security reviews and access control", "Customer onboarding and policy configuration", "Integration with ERP / expense systems", "Support and model monitoring", "Re-validation when models or policies change"].map((x) => <li key={x}>{x}</li>)}
          </ul>
        </Card>
      </div>
    </div>
  );
}

export default function Analytics() {
  const { data: d } = useAsync(() => api.get("/analytics"), []);
  const [tab, setTab] = useState("roi");
  const cats: string[] = d ? d.expenditure_by_category.map((c: any) => c.category) : [];
  return (
    <>
      <PageHeader title="Analytics & ROI" subtitle="Organization-level spending patterns, how auditors respond to AI findings, and a transparent ROI model." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "roi", label: "ROI calculator" }, { key: "spend", label: "Spending" }, { key: "quality", label: "AI finding quality" }]} />
      {tab === "roi" && <Roi />}
      {tab !== "roi" && !d && <Spinner />}
      {tab === "spend" && d && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Card title="Expenditure by category"><HBar data={d.expenditure_by_category} x="amount" y="category" height={300} /></Card>
          <Card title="Category mix by department">
            <VBar stacked height={300} data={d.department_category.map((r: any) => ({ ...r, department: r.department.replace(" and Academic Affairs", " & AA").replace(" School", "") }))} x="department"
              series={cats.map((c, i) => ({ key: c, name: c, color: CAT_COLORS[i % CAT_COLORS.length] }))} />
          </Card>
          <Card title="Individual stipend utilization" subtitle="Red bars exceed the approved budget" className="lg:col-span-2">
            <HBar data={d.budget_utilization.map((u: any) => ({ ...u, label: `${u.employee_name} (${u.employee_id})` }))} x="utilization_pct" y="label" format={(n) => `${n}%`} colors={(u) => u.utilization_pct > 100 ? C.red : u.utilization_pct > 85 ? C.amber : C.primary} height={Math.max(260, d.budget_utilization.length * 22)} />
          </Card>
        </div>
      )}
      {tab === "quality" && d && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <Kpi label="AI finding acceptance" value={`${d.ai_acceptance_rate}%`} hint="Accepted or edited ÷ decided findings" />
            {d.review_decisions.map((r: any) => <Kpi key={r.decision} label={humanize(r.decision)} value={r.n} />)}
          </div>
          <Card title="Recurring exception types" pad={false}>
            <Table rows={d.recurring_exceptions} empty="No findings yet." columns={[
              { key: "exception_type", label: "Exception type", render: (r) => humanize(r.exception_type) },
              { key: "count", label: "Findings", className: "text-right tabular-nums" },
              { key: "accepted", label: "Accepted", className: "text-right tabular-nums", render: (r) => <Badge tone="green">{r.accepted}</Badge> },
              { key: "rejected", label: "Rejected", className: "text-right tabular-nums", render: (r) => r.rejected ? <Badge tone="red">{r.rejected}</Badge> : "0" },
              { key: "pending", label: "Pending", className: "text-right tabular-nums" },
            ]} />
          </Card>
          <p className="text-xs text-ink-3">Acceptance rate measures auditor agreement, not accuracy. See docs/evaluation_results.md for recall against the seeded ground truth.</p>
        </div>
      )}
    </>
  );
}
