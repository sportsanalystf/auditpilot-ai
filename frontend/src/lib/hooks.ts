import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "./api";

export type AgentEvent = {
  id: number; run_id: string; event_type: string; title: string; detail: string | null; tool_name: string | null;
  payload: any; status: string; duration_ms: number | null; created_at: string;
};
export type HumanRequest = {
  request_id: string; agent_run_id: string; kind: string; question: string; context: { text?: string; policy_sources?: any[] } | null;
  options: string[]; related_transaction_ids: string[]; status: string; created_at: string;
};
export type Run = {
  run_id: string; run_type: string; status: string; iterations: number; tool_calls: number; input_tokens: number; output_tokens: number;
  cost_usd: number; error: string | null; started_at: string; ended_at: string | null; summary?: string | null; target_id?: string | null;
};

export const ACTIVE = ["queued", "running"];
export const isActive = (s?: string) => !!s && ACTIVE.includes(s);

export function useEid(): string {
  // parsed from the path so it also works in the layout, which sits above the /e/:eid route
  const eid = useLocation().pathname.match(/^\/e\/([^/]+)/)?.[1];
  const fallback = (() => { try { return localStorage.getItem("ap_eid") || "ENG-001"; } catch { return "ENG-001"; } })();
  useEffect(() => { if (eid) try { localStorage.setItem("ap_eid", eid); } catch { /* ignore */ } }, [eid]);
  return eid || fallback;
}

let healthCache: any = null;
export function useHealth() {
  const [h, setH] = useState<any>(healthCache);
  useEffect(() => {
    let live = true;
    const load = () => api.get("/health").then((d) => { healthCache = d; live && setH(d); }).catch(() => live && setH({ status: "down" }));
    load();
    const t = setInterval(load, 30000);
    return () => { live = false; clearInterval(t); };
  }, []);
  return h;
}

/** Polls agent events for an engagement. Fast while a run is active, slow otherwise. */
export function useAgentFeed(eid: string | undefined, runId?: string) {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [requests, setRequests] = useState<HumanRequest[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const last = useRef(0);
  const runRef = useRef<Run | null>(null);

  const poll = useCallback(async () => {
    if (!eid) return;
    try {
      const q = `/audits/${eid}/agent-events?after=${last.current}${runId ? `&run_id=${runId}` : ""}`;
      const d = await api.get(q);
      setError(null);
      if (d.events.length || d.updated.length) {
        setEvents((prev) => {
          const map = new Map(prev.map((e) => [e.id, e]));
          for (const e of [...d.updated, ...d.events]) map.set(e.id, e);
          return [...map.values()].sort((a, b) => a.id - b.id);
        });
        if (d.events.length) last.current = d.events[d.events.length - 1].id;
      }
      setRequests(d.open_requests);
      setRun(d.latest_run);
      runRef.current = d.latest_run;
    } catch (e: any) { setError(e.message); }
  }, [eid, runId]);

  useEffect(() => {
    last.current = 0; setEvents([]); setRequests([]); setRun(null);
    let stop = false; let timer: any;
    const loop = async () => {
      await poll();
      if (stop) return;
      const s = runRef.current?.status;
      timer = setTimeout(loop, isActive(s) ? 1200 : s === "awaiting_input" ? 3000 : 6000);
    };
    loop();
    return () => { stop = true; clearTimeout(timer); };
  }, [poll]);

  return { events, requests, run, error, refresh: poll };
}

export function useInterval(fn: () => void, ms: number | null) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    if (ms === null) return;
    const t = setInterval(() => saved.current(), ms);
    return () => clearInterval(t);
  }, [ms]);
}
