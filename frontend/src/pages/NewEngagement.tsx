import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getSession } from "../lib/api";
import { Alert, Button, Card, Field, PageHeader, inputCls, useAsync, useToast } from "../components/ui";

const DEPTS = ["Computer Science", "Engineering", "Business School", "Research and Academic Affairs", "Administration", "All departments"];

export default function NewEngagement() {
  const nav = useNavigate();
  const toast = useToast();
  const s = getSession()!;
  const { data: pol } = useAsync(() => api.get("/policies"), []);
  const [f, setF] = useState({
    name: "FY2026 Engineering Department Reimbursement Audit", organization: "Northstar University", department: "Engineering",
    audit_type: "Expense reimbursement compliance", period_start: "2025-07-01", period_end: "2026-06-30", financial_year: "FY2026",
    objective: "Assess whether faculty reimbursements were supported, approved, within budget and compliant with university policy.",
    scope: "All reimbursement transactions submitted for the department during FY2026.", responsible_auditor: s.name, audit_manager: "Priya Natarajan",
    budget_allocation: "", applicable_policies: [] as string[], attach: true,
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));

  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      const { attach, budget_allocation, ...body } = f;
      const r = await api.post("/audits", { ...body, budget_allocation: budget_allocation ? Number(budget_allocation) : null });
      if (attach) await api.post(`/audits/${r.engagement_id}/attach-org-data`);
      toast("green", `Engagement ${r.engagement_id} created.`);
      nav(`/e/${r.engagement_id}/workspace`);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const docs: any[] = pol?.documents || [];
  return (
    <>
      <PageHeader title="New audit engagement" subtitle="Define the scope first. Agent tools refuse requests outside the department and period set here." />
      <div className="grid lg:grid-cols-3 gap-4">
        <Card title="Engagement details" className="lg:col-span-2">
          <div className="grid sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2"><Field label="Engagement name"><input className={inputCls} value={f.name} onChange={(e) => set("name", e.target.value)} /></Field></div>
            <Field label="Organization"><input className={inputCls} value={f.organization} onChange={(e) => set("organization", e.target.value)} /></Field>
            <Field label="Department in scope">
              <select className={inputCls} value={f.department} onChange={(e) => set("department", e.target.value)}>{DEPTS.map((d) => <option key={d}>{d}</option>)}</select>
            </Field>
            <Field label="Audit type"><input className={inputCls} value={f.audit_type} onChange={(e) => set("audit_type", e.target.value)} /></Field>
            <Field label="Financial year"><input className={inputCls} value={f.financial_year} onChange={(e) => set("financial_year", e.target.value)} /></Field>
            <Field label="Period start"><input type="date" className={inputCls} value={f.period_start} onChange={(e) => set("period_start", e.target.value)} /></Field>
            <Field label="Period end"><input type="date" className={inputCls} value={f.period_end} onChange={(e) => set("period_end", e.target.value)} /></Field>
            <div className="sm:col-span-2"><Field label="Audit objective"><textarea rows={3} className={inputCls} value={f.objective} onChange={(e) => set("objective", e.target.value)} /></Field></div>
            <div className="sm:col-span-2"><Field label="Scope"><textarea rows={2} className={inputCls} value={f.scope} onChange={(e) => set("scope", e.target.value)} /></Field></div>
            <Field label="Responsible auditor"><input className={inputCls} value={f.responsible_auditor} onChange={(e) => set("responsible_auditor", e.target.value)} /></Field>
            <Field label="Audit manager (reviewer)"><input className={inputCls} value={f.audit_manager} onChange={(e) => set("audit_manager", e.target.value)} /></Field>
            <Field label="Budget allocation (optional, USD)"><input type="number" className={inputCls} value={f.budget_allocation} onChange={(e) => set("budget_allocation", e.target.value)} /></Field>
          </div>
        </Card>
        <div className="space-y-4">
          <Card title="Applicable policies" subtitle="Leave empty to let the agent search every policy in effect.">
            <div className="space-y-1.5 max-h-72 overflow-y-auto">
              {docs.map((d) => (
                <label key={d.doc_key} className="flex items-start gap-2 text-sm">
                  <input type="checkbox" className="mt-1" checked={f.applicable_policies.includes(d.doc_key)}
                    onChange={(e) => set("applicable_policies", e.target.checked ? [...f.applicable_policies, d.doc_key] : f.applicable_policies.filter((x) => x !== d.doc_key))} />
                  <span><span className="font-medium">{d.title}</span> <span className="text-ink-3">v{d.version}</span><br /><span className="text-xs text-ink-3">Effective {d.effective_from}{d.effective_to ? ` → ${d.effective_to}` : ""}</span></span>
                </label>
              ))}
            </div>
          </Card>
          <Card title="Evidence">
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={f.attach} onChange={(e) => set("attach", e.target.checked)} />
              <span>Attach the organization's existing ledger, budgets, approval log and receipts for this department. You can also upload files in the workspace.</span>
            </label>
          </Card>
          {err && <Alert tone="red">{err}</Alert>}
          <Button variant="primary" className="w-full" loading={busy} onClick={submit}>Create engagement</Button>
        </div>
      </div>
    </>
  );
}
