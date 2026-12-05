import { Link } from "react-router-dom";
import { api, humanize, when } from "../lib/api";
import { useHealth } from "../lib/hooks";
import { Alert, Badge, Card, Kpi, PageHeader, Spinner, Table, useAsync } from "../components/ui";
import { RUN_TONE } from "./Workspace";

export default function Usage() {
  const { data: d } = useAsync(() => api.get("/usage"), []);
  const health = useHealth();
  if (!d) return <Spinner />;
  const t = d.totals;
  return (
    <>
      <PageHeader title="Claude API usage" subtitle="Every model call is logged with its token counts, cost, latency and outcome. Costs use the per-token prices below, with prompt-cache writes at 1.25× and cache reads at 0.1× the input price; override prices with MODEL_PRICING_JSON in backend/.env." />
      {!health?.api_key_configured && <div className="mb-4"><Alert tone="amber">No API key is configured, so no calls have been made from this server.</Alert></div>}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-4">
        <Kpi label="API calls" value={t.calls} />
        <Kpi label="Input tokens" value={t.input_tokens.toLocaleString()} hint={t.cache_read_tokens ? `${t.cache_hit_pct}% read from prompt cache` : undefined} />
        <Kpi label="Output tokens" value={t.output_tokens.toLocaleString()} />
        <Kpi label="Cost" value={`$${t.cost_usd.toFixed(3)}`} />
        <Kpi label="Avg latency" value={`${(t.avg_latency_ms / 1000).toFixed(1)}s`} />
        <Kpi label="Errors" value={t.errors} tone={t.errors ? "red" : undefined} />
      </div>
      <div className="grid lg:grid-cols-3 gap-4 mb-4">
        <Card title="Cost by purpose" pad={false} className="lg:col-span-2">
          <Table rows={d.by_purpose} empty="No calls yet." columns={[
            { key: "purpose", label: "Purpose", render: (r) => humanize(r.purpose) }, { key: "calls", label: "Calls", className: "text-right tabular-nums" },
            { key: "input_tokens", label: "Input", className: "text-right tabular-nums", render: (r) => (r.input_tokens || 0).toLocaleString() },
            { key: "cache_read_tokens", label: "Cached", className: "text-right tabular-nums", render: (r) => (r.cache_read_tokens || 0).toLocaleString() },
            { key: "output_tokens", label: "Output", className: "text-right tabular-nums", render: (r) => (r.output_tokens || 0).toLocaleString() },
            { key: "cost_usd", label: "Cost", className: "text-right tabular-nums", render: (r) => `$${(r.cost_usd || 0).toFixed(4)}` }]} />
        </Card>
        <Card title="Pricing in use" subtitle={`Configured model: ${d.model}`}>
          <Table dense rows={Object.entries(d.pricing).map(([m, p]: any) => ({ m, ...p }))} columns={[
            { key: "m", label: "Model", render: (r) => <span className="font-mono text-xs">{r.m}</span> },
            { key: "input_per_mtok", label: "In / MTok", className: "text-right", render: (r) => `$${r.input_per_mtok}` },
            { key: "output_per_mtok", label: "Out / MTok", className: "text-right", render: (r) => `$${r.output_per_mtok}` }]} />
          <p className="text-xs text-ink-3 mt-2">Measured cost per completed audit run: {d.measured_cost_per_audit_run != null ? <b>${d.measured_cost_per_audit_run.toFixed(4)}</b> : "not yet measured"}. Verify current prices at docs.claude.com.</p>
        </Card>
      </div>
      <Card title="Agent runs" pad={false} className="mb-4">
        <Table dense rows={d.runs} empty="No runs yet." columns={[
          { key: "run_id", label: "Run", render: (r) => <Link className="font-mono text-xs text-brand hover:underline" to={`/e/${r.engagement_id}/agent?run=${r.run_id}`}>{r.run_id}</Link> },
          { key: "engagement_id", label: "Engagement", render: (r) => <span className="font-mono text-xs">{r.engagement_id}</span> },
          { key: "run_type", label: "Type", render: (r) => humanize(r.run_type) },
          { key: "status", label: "Status", render: (r) => <Badge tone={RUN_TONE[r.status] || "gray"}>{humanize(r.status)}</Badge> },
          { key: "model", label: "Model", render: (r) => <span className="font-mono text-[11px]">{r.model}</span> },
          { key: "iterations", label: "Calls", className: "text-right tabular-nums" }, { key: "tool_calls", label: "Tools", className: "text-right tabular-nums" },
          { key: "tokens", label: "Tokens", className: "text-right tabular-nums", render: (r) => ((r.input_tokens || 0) + (r.output_tokens || 0)).toLocaleString() },
          { key: "cost_usd", label: "Cost", className: "text-right tabular-nums", render: (r) => `$${(r.cost_usd || 0).toFixed(4)}` },
          { key: "started_at", label: "Started", render: (r) => <span className="text-xs">{when(r.started_at)}</span> },
          { key: "error", label: "Error", render: (r) => r.error ? <span className="text-xs text-bad">{r.error}</span> : null }]} />
      </Card>
      <Card title="Recent API calls" pad={false}>
        <Table dense rows={d.calls} empty="No calls yet." columns={[
          { key: "created_at", label: "Time", render: (r) => <span className="text-xs">{when(r.created_at)}</span> },
          { key: "purpose", label: "Purpose", render: (r) => humanize(r.purpose) }, { key: "model", label: "Model", render: (r) => <span className="font-mono text-[11px]">{r.model}</span> },
          { key: "input_tokens", label: "In", className: "text-right tabular-nums" }, { key: "cache_read_tokens", label: "Cached", className: "text-right tabular-nums", render: (r) => r.cache_read_tokens || 0 }, { key: "output_tokens", label: "Out", className: "text-right tabular-nums" },
          { key: "latency_ms", label: "Latency", className: "text-right tabular-nums", render: (r) => `${((r.latency_ms || 0) / 1000).toFixed(1)}s` },
          { key: "cost_usd", label: "Cost", className: "text-right tabular-nums", render: (r) => `$${(r.cost_usd || 0).toFixed(4)}` },
          { key: "status", label: "Status", render: (r) => <Badge tone={r.status === "ok" ? "green" : "red"}>{r.status}</Badge> },
          { key: "error", label: "", render: (r) => r.error ? <span className="text-xs text-bad">{r.error}</span> : null }]} />
      </Card>
    </>
  );
}
