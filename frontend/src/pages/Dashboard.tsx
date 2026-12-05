import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Bot, Clock } from "lucide-react";
import { api, humanize, money0, when } from "../lib/api";
import { useHealth } from "../lib/hooks";
import { Alert, Badge, Card, Kpi, PageHeader, Spinner, Table, useAsync } from "../components/ui";
import { C, HBar, SEV_COLOR, TrendLine, VBar } from "../components/charts";

const STATUS_TONE: Record<string, string> = { planning: "gray", in_progress: "blue", in_review: "amber", completed: "green", approved: "green" };

export default function Dashboard() {
  const { data: d, error } = useAsync(() => api.get("/dashboard"), []);
  const health = useHealth();
  if (error) return <Alert tone="red" title="Could not load the dashboard">{error}</Alert>;
  if (!d) return <Spinner />;
  const k = d.kpis;
  return (
    <>
      <PageHeader title="Audit dashboard" subtitle="Northstar University (fictional) · FY2026 reimbursement compliance. Figures come from the SQLite audit database and are recalculated in code." />
      {health && !health.api_key_configured && (
        <div className="mb-4"><Alert tone="amber" title="No Anthropic API key configured">
          Data, tests, workpaper editing and sign-off work without a key. Agent runs need <code className="mono">ANTHROPIC_API_KEY</code> in <code className="mono">backend/.env</code>; restart the server after adding it. The app does not simulate Claude output.
        </Alert></div>
      )}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-3">
        <Kpi label="Engagements" value={k.engagements} hint={`${k.in_progress} active · ${k.completed} completed`} />
        <Kpi label="Transactions analyzed" value={`${k.transactions_analyzed} / ${k.transactions_total}`} hint="Tested by at least one audit test" />
        <Kpi label="Expenditure reviewed" value={money0(k.expenditure_reviewed)} hint={`of ${money0(k.expenditure_total)}`} />
        <Kpi label="Open exceptions" value={k.exceptions} tone={k.exceptions ? "amber" : undefined} hint="Not rejected by an auditor" />
        <Kpi label="High risk" value={k.high_risk} tone={k.high_risk ? "red" : undefined} />
        <Kpi label="Missing docs / duplicates" value={`${k.missing_documentation} / ${k.duplicates}`} />
        <Kpi label="Awaiting approval" value={k.workpapers_awaiting_approval} hint="Workpapers not yet approved" />
        <Kpi label="Est. hours saved" value={k.estimated_hours_saved} hint="Modeled, not measured" />
      </div>
      <p className="text-[11px] text-ink-3 mt-2">{d.hours_saved_basis} API cost to date: ${k.api_cost_usd.toFixed(2)} ({k.tokens.toLocaleString()} tokens).</p>

      <div className="grid lg:grid-cols-3 gap-4 mt-5">
        <Card title="Monthly reimbursed expenditure" subtitle="All departments, FY2026" className="lg:col-span-2"><TrendLine data={d.monthly_expenditure} x="month" y="amount" /></Card>
        <Card title="Findings by risk" subtitle="Agent-recorded findings not rejected">
          {d.risk_distribution.every((r: any) => !r.count)
            ? <div className="h-[220px] grid place-items-center text-sm text-ink-3 text-center px-6">No findings yet. Run the AI audit from an engagement workspace.</div>
            : <HBar data={d.risk_distribution.map((r: any) => ({ ...r, label: humanize(r.severity) }))} x="count" y="label" yWidth={70} format={(n) => String(n)} colors={(r) => SEV_COLOR[r.severity]} />}
        </Card>
        <Card title="Expenditure by department" className="lg:col-span-1"><HBar data={d.expenditure_by_department} x="amount" y="department" /></Card>
        <Card title="Budget vs. actual by department" className="lg:col-span-2">
          <VBar data={d.budget_vs_actual.map((r: any) => ({ ...r, department: r.department.replace(" and Academic Affairs", " & AA").replace(" School", "") }))} x="department"
            series={[{ key: "budget", name: "Budget", color: C.muted }, { key: "actual", name: "Actual", color: C.primary }]} />
        </Card>
        {d.exceptions_by_category.length > 0 && (
          <Card title="Exceptions by type" className="lg:col-span-3">
            <HBar data={d.exceptions_by_category.map((r: any) => ({ ...r, label: humanize(r.exception_type || r.category) }))} x="count" y="label" format={(n) => String(n)} height={Math.max(160, d.exceptions_by_category.length * 28)} />
          </Card>
        )}
      </div>

      <div className="grid lg:grid-cols-3 gap-4 mt-4">
        <Card title="Engagements" className="lg:col-span-2" pad={false} actions={<Link to="/engagements" className="text-xs text-brand hover:underline inline-flex items-center gap-1">All engagements <ArrowRight className="h-3 w-3" /></Link>}>
          <Table rows={d.engagements} columns={[
            { key: "engagement_id", label: "ID", render: (r) => <Link className="font-mono text-xs text-brand hover:underline" to={`/e/${r.engagement_id}/workspace`}>{r.engagement_id}</Link> },
            { key: "name", label: "Engagement", render: (r) => <Link className="hover:underline" to={`/e/${r.engagement_id}/workspace`}>{r.name}</Link> },
            { key: "department", label: "Scope" },
            { key: "status", label: "Status", render: (r) => <Badge tone={STATUS_TONE[r.status] || "gray"}>{humanize(r.status)}</Badge> },
          ]} />
        </Card>
        <Card title="Recent activity" pad={false}>
          <ul className="divide-y divide-line max-h-80 overflow-y-auto scroll-thin">
            {d.activity.length === 0 && <li className="p-4 text-sm text-ink-3">No activity yet.</li>}
            {d.activity.map((a: any, i: number) => (
              <li key={i} className="px-4 py-2.5 text-sm flex gap-2.5">
                {a.actor === "agent" ? <Bot className="h-4 w-4 text-ai mt-0.5 shrink-0" /> : a.action.includes("reject") ? <AlertTriangle className="h-4 w-4 text-warn mt-0.5 shrink-0" /> : <Clock className="h-4 w-4 text-ink-3 mt-0.5 shrink-0" />}
                <div className="min-w-0">
                  <div className="truncate"><span className="font-medium">{a.actor}</span> {humanize(a.action).toLowerCase()} {a.object_id && <span className="font-mono text-xs text-ink-3">{a.object_id}</span>}</div>
                  <div className="text-[11px] text-ink-3">{when(a.created_at)}{a.engagement_id ? ` · ${a.engagement_id}` : ""}</div>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
