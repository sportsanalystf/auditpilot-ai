import { Link, useNavigate } from "react-router-dom";
import { Plus, RotateCcw } from "lucide-react";
import { api, day, getSession, humanize, money0 } from "../lib/api";
import { Badge, Button, Card, PageHeader, Spinner, Table, useAsync, useToast } from "../components/ui";

const TONE: Record<string, string> = { planning: "gray", in_progress: "blue", in_review: "amber", completed: "green", approved: "green" };
const RUN_TONE: Record<string, string> = { completed: "green", completed_with_gaps: "amber", failed: "red", running: "violet", queued: "violet", awaiting_input: "amber", stopped_limit: "amber", cancelled: "gray", interrupted: "gray" };

export default function Engagements() {
  const nav = useNavigate();
  const toast = useToast();
  const s = getSession()!;
  const { data, reload } = useAsync(() => api.get("/audits"), []);
  const reset = async () => {
    if (!window.confirm("Reset all demo data? This deletes runs, findings, workpapers and uploads and reloads the fictional dataset.")) return;
    try { await api.post("/admin/reset-demo"); toast("green", "Demo data reset."); reload(); } catch (e: any) { toast("red", e.message); }
  };
  return (
    <>
      <PageHeader title="Audit engagements" subtitle="Each engagement defines the scope (department, period, policies) that every agent tool call is restricted to."
        actions={<>
          {(s.role === "administrator" || s.role === "auditor") && <Button icon={RotateCcw} onClick={reset}>Reset demo data</Button>}
          <Button variant="primary" icon={Plus} onClick={() => nav("/engagements/new")}>New engagement</Button>
        </>} />
      <Card pad={false}>
        {!data ? <Spinner /> : (
          <Table rows={data} onRow={(r) => nav(`/e/${r.engagement_id}/workspace`)} columns={[
            { key: "engagement_id", label: "ID", render: (r) => <span className="font-mono text-xs">{r.engagement_id}</span> },
            { key: "name", label: "Engagement", render: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-ink-3">{r.organization} · {r.audit_type}</div></div> },
            { key: "department", label: "Department" },
            { key: "period", label: "Period", render: (r) => <span className="text-xs whitespace-nowrap">{day(r.period_start)} → {day(r.period_end)}</span> },
            { key: "transactions", label: "Txns", className: "text-right tabular-nums" },
            { key: "exceptions", label: "Exceptions", className: "text-right tabular-nums", render: (r) => r.findings ? `${r.exceptions} (${r.pending_review} pending)` : "—" },
            { key: "last_run", label: "Last AI run", render: (r) => r.last_run ? <Badge tone={RUN_TONE[r.last_run.status] || "gray"}>{humanize(r.last_run.status)}</Badge> : <span className="text-ink-3 text-xs">Not run</span> },
            { key: "workpaper", label: "Workpaper", render: (r) => r.workpaper ? <Badge tone={r.workpaper.status === "approved" ? "green" : "blue"}>{humanize(r.workpaper.status)}</Badge> : <span className="text-ink-3 text-xs">—</span> },
            { key: "status", label: "Status", render: (r) => <Badge tone={TONE[r.status] || "gray"}>{humanize(r.status)}</Badge> },
            { key: "budget_allocation", label: "Budget", className: "text-right tabular-nums", render: (r) => money0(r.budget_allocation) },
          ]} />
        )}
      </Card>
      <p className="text-xs text-ink-3 mt-3">Open an engagement to upload evidence and start the AI audit. <Link className="text-brand hover:underline" to="/engagements/new">Create a new engagement</Link> to scope a different department or period.</p>
    </>
  );
}
