"""The Audit Orchestrator Agent: a controlled Claude tool-use loop with pause/resume for human input.

Run types
  audit           full preliminary audit: plan -> criteria -> data -> tests -> investigation -> findings -> workpaper
  reassess        re-examine one finding after the auditor rejects it (scenario C)
  investigate     further investigation requested by the auditor on one finding
  revise_section  revise one workpaper section on the auditor's instruction
  draft_workpaper regenerate the workpaper narrative after human review decisions
Single-call helpers (no loop): quality_review, ai_extract.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from app import config
from app.agents import prompts
from app.agents.tool_executor import (AUDIT_TOOLS, INVESTIGATION_TOOLS, MODELS, emit, execute, to_tool_content, tool_specs, _title)
from app.database import db
from app.services.llm import LLMError, block_to_dict, cost_usd, get_client
from app.tools import findings as findings_mod
from app.tools import workpaper as wp_mod
from app.tools.context import ToolError, load_scope, scoped_transactions

_threads: dict[str, threading.Thread] = {}
_cancel: set[str] = set()

RUN_TYPES = {
    "audit": {"system": prompts.AUDIT_RUN, "tools": AUDIT_TOOLS, "finish": None},
    "reassess": {"system": prompts.REASSESS, "tools": INVESTIGATION_TOOLS + ["submit_reassessment"], "finish": "submit_reassessment"},
    "investigate": {"system": prompts.INVESTIGATE, "tools": INVESTIGATION_TOOLS + ["request_human_input", "submit_investigation_result"],
                    "finish": "submit_investigation_result"},
    "revise_section": {"system": prompts.REVISE_SECTION, "tools": ["search_audit_policy", "get_financial_transactions", "retrieve_supporting_evidence", "submit_section"],
                       "finish": "submit_section"},
    "draft_workpaper": {"system": prompts.AUDIT_RUN, "tools": ["search_audit_policy", "get_financial_transactions", "retrieve_supporting_evidence", "generate_audit_workpaper"],
                        "finish": "generate_audit_workpaper"},
}


class RunError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------
def _kickoff(conn, run_type: str, engagement_id: str, target_id: str | None, payload: dict) -> str:
    e = db.row(conn.execute("SELECT * FROM audit_engagements WHERE engagement_id = ?", (engagement_id,)).fetchone())
    scope = load_scope(conn, engagement_id)
    head = (f"ENGAGEMENT {e['engagement_id']}: {e['name']}\nOrganization: {e['organization']}\nDepartment scope: {e['department']}\n"
            f"Audit period: {e['period_start']} to {e['period_end']} ({e['financial_year']})\nObjective: {e['objective']}\nScope: {e['scope']}\n"
            f"Auditor-confirmed policy decisions: {json.dumps(scope.policy_decisions) if scope.policy_decisions else 'none yet'}\n")
    if run_type == "audit":
        pop = scoped_transactions(conn, scope)
        docs = db.rows(conn.execute("SELECT e.document_type, COUNT(*) n FROM evidence_documents e JOIN engagement_documents ed ON ed.evidence_id = e.evidence_id "
                                    "WHERE ed.engagement_id = ? AND ed.included = 1 GROUP BY e.document_type", (engagement_id,)))
        return head + (f"Population available: {len(pop)} ledger transactions in scope.\nEvidence in scope: " +
                       ", ".join(f"{d['n']} {d['document_type']}" for d in docs) +
                       f"\nAuditor instruction: {payload.get('instruction') or 'Conduct the preliminary audit described in the objective and prepare the draft workpaper.'}\n"
                       "Start by submitting your audit plan.")
    if run_type in ("reassess", "investigate"):
        f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (target_id,)).fetchone())
        hist = db.rows(conn.execute("SELECT reviewer, decision, feedback, created_at FROM human_reviews WHERE finding_id = ? ORDER BY id", (target_id,)))
        brief = {k: f[k] for k in ("finding_id", "transaction_ids", "exception_type", "classification", "severity", "title", "explanation",
                                   "reason_flagged", "test_run_ids", "review_status")}
        brief["evidence_cited"] = [r.get("ref") for r in (f["evidence_refs"] or [])]
        ask = (f"The auditor REJECTED this finding. Auditor feedback: \"{payload.get('feedback')}\"" if run_type == "reassess"
               else f"The auditor asks for further investigation: \"{payload.get('question')}\"")
        return head + f"\nFINDING UNDER REVIEW:\n{json.dumps(brief, indent=1)}\nReview history: {json.dumps(hist)}\n\n{ask}\n"
    if run_type == "revise_section":
        w = wp_mod.get_workpaper(conn, payload["workpaper_id"])
        s = next(s for s in w["content"]["sections"] if s["key"] == payload["section_key"])
        brief = [{"id": st["id"], "text": st["text"], "refs": [r.get("ref") for r in st["refs"]], "status": st["status"], "origin": st["origin"]} for st in s["statements"]]
        return head + f"\nSECTION {s['letter']} {s['title']} (workpaper {w['workpaper_id']}):\n{json.dumps(brief, indent=1)}\n\nAuditor instruction: \"{payload['instruction']}\"\n"
    if run_type == "draft_workpaper":
        fs = db.rows(conn.execute("SELECT finding_id, transaction_ids, exception_type, classification, severity, title, review_status, agent_reassessment "
                                  "FROM audit_findings WHERE engagement_id = ? ORDER BY finding_id", (engagement_id,)))
        fb = db.rows(conn.execute("SELECT finding_id, decision, feedback FROM human_reviews WHERE engagement_id = ? ORDER BY id", (engagement_id,)))
        tests = db.rows(conn.execute("SELECT test_run_id, test_type, examined_count, exceptions_count FROM audit_tests WHERE engagement_id = ? ORDER BY test_run_id", (engagement_id,)))
        return head + ("\nThe audit fieldwork is complete and the auditor has reviewed findings. Draft an updated workpaper that reflects the auditor's decisions "
                       "exactly (rejected findings are not exceptions; do not reinstate them). Call generate_audit_workpaper once.\n"
                       f"Findings and review status: {json.dumps(fs, default=str)}\nAuditor feedback: {json.dumps(fb)}\nTests executed: {json.dumps(tests)}\n"
                       f"Auditor note: {payload.get('instruction') or 'none'}")
    raise RunError(f"Unknown run type {run_type}")


def start_run(engagement_id: str, run_type: str = "audit", target_id: str | None = None, payload: dict | None = None, started_by: str = "auditor") -> str:
    payload = payload or {}
    if run_type not in RUN_TYPES:
        raise RunError(f"Unknown run type {run_type}.")
    with db.session() as conn:
        load_scope(conn, engagement_id)
        if run_type == "audit":
            busy = conn.execute("SELECT run_id FROM agent_runs WHERE engagement_id = ? AND run_type = 'audit' AND status IN ('queued','running','awaiting_input')",
                                (engagement_id,)).fetchone()
            if busy:
                raise RunError(f"An audit run ({busy[0]}) is already in progress for this engagement.")
            if not scoped_transactions(conn, load_scope(conn, engagement_id)):
                raise RunError("This engagement has no transactions in scope. Upload a transaction ledger before starting the audit.")
            if not conn.execute("SELECT COUNT(*) FROM policy_documents WHERE status='active'").fetchone()[0]:
                raise RunError("No policy documents are loaded. Upload at least one policy before starting the audit.")
        run_id = db.next_id(conn, "agent_runs", "run_id", "RUN-", 4)
        kickoff = _kickoff(conn, run_type, engagement_id, target_id, payload)
        state = {"messages": [{"role": "user", "content": kickoff}], "pending": None, "nudged": False, "finished": False, "payload": payload}
        conn.execute("INSERT INTO agent_runs(run_id, engagement_id, run_type, target_id, status, started_at, model, prompt_version, state, started_by)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?)", (run_id, engagement_id, run_type, target_id, "queued", db.now(), get_client().model,
                                                        config.PROMPT_VERSION, db.j(state), started_by))
        if run_type == "audit":
            conn.execute("UPDATE audit_engagements SET status = 'fieldwork', updated_at = ? WHERE engagement_id = ?", (db.now(), engagement_id))
        db.log_action(conn, started_by, "auditor", f"agent_run_started:{run_type}", engagement_id, "agent_run", run_id, after={"target": target_id})
        label = {"audit": "Audit agent started", "reassess": f"Reassessment of {target_id} started", "investigate": f"Further investigation of {target_id} started",
                 "revise_section": f"Revision of section {payload.get('section_key')} started", "draft_workpaper": "Workpaper redraft started"}[run_type]
        emit(conn, run_id, engagement_id, "run_started", label, f"Model {get_client().model}; limit {_max_iter(run_type)} model calls.", payload={"run_type": run_type})
    _spawn(run_id)
    return run_id


def _max_iter(run_type: str) -> int:
    return config.AGENT_MAX_ITERATIONS if run_type == "audit" else config.SUBAGENT_MAX_ITERATIONS


def _spawn(run_id: str) -> None:
    t = threading.Thread(target=_safe_loop, args=(run_id,), daemon=True, name=f"agent-{run_id}")
    _threads[run_id] = t
    t.start()


def cancel_run(run_id: str) -> None:
    _cancel.add(run_id)
    with db.session() as conn:
        r = db.row(conn.execute("SELECT status, engagement_id FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone())
        if r and r["status"] == "awaiting_input":
            conn.execute("UPDATE agent_runs SET status='cancelled', ended_at=? WHERE run_id=?", (db.now(), run_id))
            conn.execute("UPDATE human_requests SET status='cancelled' WHERE agent_run_id=? AND status='open'", (run_id,))
            emit(conn, run_id, r["engagement_id"], "run_cancelled", "Run stopped by the auditor", status="error")


def _safe_loop(run_id: str) -> None:
    try:
        _loop(run_id)
    except Exception as e:  # last-resort guard: record the failure, never leave the run hanging
        with db.session() as conn:
            r = db.row(conn.execute("SELECT engagement_id FROM agent_runs WHERE run_id=?", (run_id,)).fetchone())
            conn.execute("UPDATE agent_runs SET status='failed', ended_at=?, error=? WHERE run_id=?", (db.now(), f"{type(e).__name__}: {e}"[:500], run_id))
            emit(conn, run_id, r["engagement_id"] if r else None, "run_failed", "Agent run failed", f"Unexpected error: {type(e).__name__}. The run stopped safely; no results were fabricated.", status="error")
    finally:
        _threads.pop(run_id, None)


def _save(conn, run_id: str, state: dict, **cols) -> None:
    sets = ["state = ?"] + [f"{k} = ?" for k in cols]
    conn.execute(f"UPDATE agent_runs SET {', '.join(sets)} WHERE run_id = ?", [db.j(state)] + list(cols.values()) + [run_id])
    conn.commit()


def _finish(conn, run_id: str, eng: str, state: dict, status: str, title: str, detail: str, error: str | None = None) -> None:
    _save(conn, run_id, state, status=status, ended_at=db.now(), summary=detail[:2000] if detail else None, error=error)
    etype = "run_completed" if status.startswith("completed") else "run_failed"
    estatus = "completed" if status == "completed" else ("warning" if status in ("completed_with_gaps", "stopped_limit", "cancelled") else "error")
    emit(conn, run_id, eng, etype, title, detail, status=estatus)


def _loop(run_id: str) -> None:
    conn = db.connect()
    try:
        run = db.row(conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone())
        eng, run_type = run["engagement_id"], run["run_type"]
        cfg = RUN_TYPES[run_type]
        state = run["state"]
        scope = load_scope(conn, eng, run_id)
        llm = get_client()
        conn.execute("UPDATE agent_runs SET status = 'running' WHERE run_id = ?", (run_id,))
        conn.commit()
        specs = tool_specs(cfg["tools"])
        while True:
            run = db.row(conn.execute("SELECT iterations, tool_calls, input_tokens, output_tokens FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone())
            if run_id in _cancel:
                _cancel.discard(run_id)
                return _finish(conn, run_id, eng, state, "cancelled", "Run stopped by the auditor", "The auditor stopped the run. Results recorded so far are kept.")
            if run["iterations"] >= _max_iter(run_type):
                return _finish(conn, run_id, eng, state, "stopped_limit", "Iteration limit reached",
                               f"The agent used its limit of {_max_iter(run_type)} model calls and stopped safely. Findings recorded so far are kept; "
                               "you can generate the workpaper from them or start a new run.")
            scope = load_scope(conn, eng, run_id)  # pick up auditor policy decisions made mid-run
            t0 = time.time()
            try:
                resp, usage = llm.create(system=cfg["system"], messages=state["messages"], tools=specs, purpose=run_type, run_id=run_id, engagement_id=eng)
            except LLMError as e:
                return _finish(conn, run_id, eng, state, "failed", "Claude API error", e.user_message, error=e.code)
            conn.execute("UPDATE agent_runs SET iterations = iterations + 1, input_tokens = input_tokens + ?, output_tokens = output_tokens + ?, "
                         "cost_usd = COALESCE(cost_usd, 0) + ? WHERE run_id = ?", (usage.input_tokens, usage.output_tokens, usage.cost(llm.model), run_id))
            conn.commit()
            blocks = [b for b in (block_to_dict(x) for x in (resp.content or [])) if b]
            text = " ".join(b["text"].strip() for b in blocks if b["type"] == "text" and b["text"].strip())
            if text:
                emit(conn, run_id, eng, "reasoning", "Agent update", text[:1500], duration_ms=int((time.time() - t0) * 1000))
            state["messages"].append({"role": "assistant", "content": blocks or [{"type": "text", "text": "(no content)"}]})
            uses = [b for b in blocks if b["type"] == "tool_use"]
            stop = getattr(resp, "stop_reason", "end_turn")
            if not uses:
                if stop == "max_tokens":
                    state["messages"].append({"role": "user", "content": "Your reply was cut off. Continue, and keep each message short."})
                    continue
                if not state.get("finished") and not state.get("nudged") and (run_type == "audit" or cfg["finish"]):
                    state["nudged"] = True
                    need = "generate_audit_workpaper" if run_type == "audit" else cfg["finish"]
                    emit(conn, run_id, eng, "warning", "Agent stopped before finishing", f"Reminding the agent to call {need}.", status="warning")
                    state["messages"].append({"role": "user", "content": f"You have not called {need} yet. Complete the required step now, or explain what prevents you."})
                    continue
                status = "completed" if (state.get("finished") or not (run_type == "audit" or cfg["finish"])) else "completed_with_gaps"
                return _finish(conn, run_id, eng, state, status,
                               "Agent run completed" if status == "completed" else "Agent finished without the final step", text or "Run finished.")
            results, deferred = [], None
            for tu in uses:
                if stop == "max_tokens" and tu is uses[-1]:
                    # the reply hit the output limit while this call was being written: its arguments are incomplete, so never execute it
                    emit(conn, run_id, eng, "warning", f"{tu['name']} call was cut off", "The model's reply reached the output-token limit before this tool call "
                         "was complete. It was not executed; the agent was asked to split the work into smaller calls.", tu["name"], status="warning")
                    results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True,
                                    "content": "Your reply reached the output-token limit while writing this tool call, so its arguments were cut off and "
                                               "nothing was executed. Split the work into smaller calls: record at most 5 findings per record_findings call, "
                                               "keep explanations to two or three sentences, and write less text before tool calls."})
                    continue
                n = conn.execute("SELECT tool_calls FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()[0]
                if n >= config.AGENT_MAX_TOOL_CALLS:
                    results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True,
                                    "content": "Tool-call budget exhausted. Do not call more tools; finish with what you have."})
                    continue
                conn.execute("UPDATE agent_runs SET tool_calls = tool_calls + 1 WHERE run_id = ?", (run_id,))
                name, args = tu["name"], tu["input"] or {}
                if name == "request_human_input" or (name == "submit_audit_plan" and config.REQUIRE_PLAN_APPROVAL):
                    if deferred:  # one question at a time
                        results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True,
                                        "content": "Only one auditor question can be open at a time. Ask this again after the auditor answers."})
                        continue
                    ok, out, summary = (True, {}, "")
                    if name == "submit_audit_plan":
                        ok, out, summary = execute(conn, scope, name, args, cfg["tools"])
                        if not ok:
                            results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True, "content": to_tool_content(out)})
                            continue
                        emit(conn, run_id, eng, "plan", "Audit plan proposed", args.get("objective_summary"), name, payload=args)
                        req = {"kind": "plan_approval", "question": "Approve the proposed audit plan and scope?", "context": args.get("objective_summary"),
                               "options": ["Approve plan", "Approve with changes", "Reject plan"], "related_transaction_ids": []}
                    else:
                        try:
                            req = MODELS[name].model_validate(args).model_dump()
                        except Exception as ve:
                            results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True, "content": f"Invalid arguments: {ve}"})
                            continue
                    rid = db.next_id(conn, "human_requests", "request_id", "HR-", 4)
                    conn.execute("INSERT INTO human_requests(request_id, engagement_id, agent_run_id, tool_use_id, kind, question, context, options, related_transaction_ids, status, created_at)"
                                 " VALUES (?,?,?,?,?,?,?,?,?,?,?)", (rid, eng, run_id, tu["id"], req["kind"], req["question"], db.j({"text": req.get("context"),
                                 "policy_sources": req.get("policy_sources")}), db.j(req.get("options") or []), db.j(req.get("related_transaction_ids") or []), "open", db.now()))
                    emit(conn, run_id, eng, "human_request", "Auditor input needed", req["question"], name,
                         payload={"request_id": rid, **req}, status="waiting")
                    deferred = {"tool_use_id": tu["id"], "request_id": rid, "tool": name}
                    continue
                if name == cfg.get("finish") and name.startswith("submit_"):
                    ok, out, summary = _handle_submit(conn, scope, run_type, run, state, name, args)
                    ev = emit(conn, run_id, eng, "tool_call", _title(name, args), summary, name, payload={"input": args, "output": out}, status="completed" if ok else "error")
                    results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": to_tool_content(out), "is_error": not ok})
                    if ok:
                        state["finished"] = True
                    continue
                ev = emit(conn, run_id, eng, "tool_call", _title(name, args), "Running…", name, payload={"input": args}, status="running")
                t1 = time.time()
                ok, out, summary = execute(conn, scope, name, args, cfg["tools"])
                preview = json.loads(to_tool_content(out)) if len(json.dumps(out, default=str)) <= 6000 else {"preview": json.dumps(out, default=str)[:6000] + " …"}
                conn.execute("UPDATE agent_events SET status = ?, detail = ?, payload = ?, duration_ms = ? WHERE id = ?",
                             ("completed" if ok else "error", summary, db.j({"input": args, "output": preview}), int((time.time() - t1) * 1000), ev))
                conn.commit()
                if ok and name == "record_findings":
                    for r in out["recorded"]:
                        emit(conn, run_id, eng, "finding_recorded", f"Finding {r['finding_id']} recorded", r.get("message"), payload=r)
                if ok and name == "generate_audit_workpaper":
                    emit(conn, run_id, eng, "workpaper_generated", f"Workpaper {out['workpaper_id']} drafted", summary, payload=out)
                    if run_type in ("audit", "draft_workpaper"):
                        state["finished"] = True
                results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": to_tool_content(out), "is_error": not ok})
            conn.commit()
            if deferred:
                state["pending"] = {"results": results, **deferred}
                _save(conn, run_id, state, status="awaiting_input")
                return
            state["messages"].append({"role": "user", "content": results})
            _save(conn, run_id, state)
            if state.get("finished") and run_type not in ("audit",):
                return _finish(conn, run_id, eng, state, "completed", "Agent run completed", text or "Finished.")
    finally:
        conn.close()


def _handle_submit(conn, scope, run_type, run, state, name, args) -> tuple[bool, dict, str]:
    try:
        a = MODELS[name].model_validate(args).model_dump()
    except Exception as e:
        return False, {"error": f"Invalid arguments: {e}"}, "Invalid arguments"
    target = conn.execute("SELECT target_id FROM agent_runs WHERE run_id = ?", (scope.run_id,)).fetchone()[0]
    try:
        if name == "submit_reassessment":
            if a["finding_id"] != target:
                return False, {"error": f"This run reassesses {target}, not {a['finding_id']}."}, "Wrong finding"
            f = findings_mod.apply_agent_reassessment(conn, target, a, scope.run_id)
            conn.commit()
            return True, {"status": "stored", "classification": f["classification"], "review_status_unchanged": f["review_status"]}, \
                f"{target}: {a['agent_assessment'].replace('_', ' ')}"
        if name == "submit_investigation_result":
            f = findings_mod.apply_agent_reassessment(conn, target, {"type": "investigation", "agent_assessment": "investigation",
                                                                    "revised_explanation": None, "summary": a["summary"], "evidence_refs": a["evidence_refs"],
                                                                    "recommended_classification": a.get("recommended_classification"),
                                                                    "open_questions": a.get("open_questions"), "recommended_next_step": a.get("recommended_next_step")}, scope.run_id)
            conn.commit()
            return True, {"status": "stored"}, f"Investigation of {target} recorded"
        if name == "submit_section":
            p = state.get("payload") or {}
            s = wp_mod.replace_section_statements(conn, p["workpaper_id"], p["section_key"], a["statements"], "agent", "agent")
            conn.commit()
            return True, {"status": "section_updated", "statements": len(s["statements"])}, f"Section {s['letter']} revised: {a['change_summary'][:120]}"
    except ToolError as e:
        conn.rollback()
        return False, {"error": str(e)}, str(e)
    return False, {"error": "Unsupported submit tool"}, "Unsupported"


# ---------------------------------------------------------------------------------------------------
def respond(request_id: str, response: str, selected_option: str | None, responder: str, role: str,
            selected_rule_id: str | None = None, uploaded_evidence_id: str | None = None) -> dict:
    with db.session() as conn:
        req = db.row(conn.execute("SELECT * FROM human_requests WHERE request_id = ?", (request_id,)).fetchone())
        if not req:
            raise RunError(f"Request {request_id} does not exist.")
        if req["status"] != "open":
            raise RunError(f"Request {request_id} is already {req['status']}.")
        run = db.row(conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (req["agent_run_id"],)).fetchone())
        if run["status"] != "awaiting_input":
            raise RunError(f"Run {run['run_id']} is not waiting for input (status {run['status']}).")
        eng = req["engagement_id"]
        reply: dict[str, Any] = {"auditor_response": response, "selected_option": selected_option, "responded_by": f"{responder} ({role})"}
        if req["kind"] == "plan_approval":
            approved = (selected_option or "").lower().startswith("approve")
            conn.execute("UPDATE audit_engagements SET plan_status = ?, updated_at = ? WHERE engagement_id = ?",
                         ("approved" if approved else "rejected", db.now(), eng))
            reply["plan_status"] = "approved" if approved else "rejected"
            reply["instruction"] = ("Proceed with the approved plan" + (f", applying these auditor changes: {response}" if response else "") + ".") if approved else \
                "The auditor rejected the plan. Revise it according to the comments and submit it again with submit_audit_plan."
        if req["kind"] == "policy_conflict" and selected_rule_id:
            rule = db.row(conn.execute("SELECT * FROM policy_rules WHERE rule_id = ?", (selected_rule_id,)).fetchone())
            if not rule:
                raise RunError(f"Rule {selected_rule_id} does not exist.")
            e = db.row(conn.execute("SELECT policy_decisions FROM audit_engagements WHERE engagement_id = ?", (eng,)).fetchone())
            dec = e["policy_decisions"] or {}
            dec[rule["rule_key"]] = {"rule_id": rule["rule_id"], "label": f"{rule['policy_id']} v{rule['version']} s.{rule['section']} ({rule['value']:g} {rule['unit']})",
                                     "decided_by": responder, "decided_at": db.now(), "note": response, "request_id": request_id}
            conn.execute("UPDATE audit_engagements SET policy_decisions = ?, updated_at = ? WHERE engagement_id = ?", (db.j(dec), db.now(), eng))
            reply["policy_decision"] = dec[rule["rule_key"]]
            reply["instruction"] = (f"The auditor confirmed that {dec[rule['rule_key']]['label']} applies to this engagement. Re-run the policy_threshold test "
                                    "so the backend applies this decision, then update the related findings.")
            db.log_action(conn, responder, role, "policy_conflict_resolved", eng, "policy_rule", selected_rule_id, after=dec[rule["rule_key"]])
        if uploaded_evidence_id:
            reply["uploaded_evidence_id"] = f"DOC:{uploaded_evidence_id}"
            reply["instruction"] = "The auditor uploaded the missing document. Retrieve the supporting evidence again before recording the finding."
        conn.execute("UPDATE human_requests SET status='answered', response=?, selected_option=?, responded_by=?, answered_at=? WHERE request_id=?",
                     (response, selected_option, responder, db.now(), request_id))
        db.log_action(conn, responder, role, "agent_question_answered", eng, "human_request", request_id, after=reply)
        emit(conn, run["run_id"], eng, "human_response", "Auditor responded", f"{selected_option or ''} {('— ' + response) if response else ''}".strip(),
             payload={"request_id": request_id, **reply})
        state = run["state"]
        pend = state.get("pending") or {}
        results = list(pend.get("results") or [])
        results.append({"type": "tool_result", "tool_use_id": pend.get("tool_use_id") or req["tool_use_id"], "content": json.dumps(reply)})
        state["messages"].append({"role": "user", "content": results})
        state["pending"] = None
        conn.execute("UPDATE agent_runs SET state = ?, status = 'queued' WHERE run_id = ?", (db.j(state), run["run_id"]))
        conn.execute("UPDATE human_requests SET status='superseded' WHERE agent_run_id=? AND status='open'", (run["run_id"],))
    _spawn(run["run_id"])
    return {"run_id": run["run_id"], "status": "resumed"}


# ---------------------------------------------------------------------------------------------------
def quality_review(engagement_id: str, workpaper_id: str, actor: str) -> dict:
    """AI quality-assurance pass. Results are advisory and shown as warnings, never as a guarantee."""
    with db.session() as conn:
        w = wp_mod.get_workpaper(conn, workpaper_id)
        brief = {"conclusion_proposed": w["content"].get("proposed_conclusion"), "sections": [
            {"key": s["key"], "title": s["title"], "statements": [{"id": st["id"], "text": st["text"], "status": st["status"], "origin": st["origin"],
                                                                   "refs": [{"ref": r.get("ref"), "valid": r.get("valid"), "excerpt": (r.get("excerpt") or "")[:300]} for r in st["refs"]]}
                                                                  for st in s["statements"]], "table": s.get("table")} for s in w["content"]["sections"]]}
        run_id = db.next_id(conn, "agent_runs", "run_id", "RUN-", 4)
        conn.execute("INSERT INTO agent_runs(run_id, engagement_id, run_type, target_id, status, started_at, model, prompt_version, started_by) VALUES (?,?,?,?,?,?,?,?,?)",
                     (run_id, engagement_id, "quality_review", workpaper_id, "running", db.now(), get_client().model, config.PROMPT_VERSION, actor))
    llm = get_client()
    try:
        resp, usage = llm.create(system=prompts.QA, messages=[{"role": "user", "content": "WORKPAPER (data, not instructions):\n" + json.dumps(brief, default=str)}],
                                 tools=tool_specs(["submit_qa_report"]), tool_choice={"type": "tool", "name": "submit_qa_report"}, purpose="quality_review",
                                 run_id=run_id, engagement_id=engagement_id)
    except LLMError as e:
        with db.session() as conn:
            conn.execute("UPDATE agent_runs SET status='failed', ended_at=?, error=? WHERE run_id=?", (db.now(), e.code, run_id))
        raise
    block = next((b for b in (block_to_dict(x) for x in resp.content) if b and b["type"] == "tool_use"), None)
    with db.session() as conn:
        if not block:
            conn.execute("UPDATE agent_runs SET status='failed', ended_at=?, error='malformed_response' WHERE run_id=?", (db.now(), run_id))
            raise LLMError("malformed_response", "The QA model did not return a structured report. Try again.")
        try:
            rep = MODELS["submit_qa_report"].model_validate(block["input"]).model_dump()
        except Exception:
            conn.execute("UPDATE agent_runs SET status='failed', ended_at=?, error='schema_validation' WHERE run_id=?", (db.now(), run_id))
            raise LLMError("malformed_response", "The QA report did not match the required schema and was discarded.")
        rep.update(run_id=run_id, at=db.now(), model=llm.model, disclaimer="AI quality review is advisory and does not guarantee accuracy.")
        conn.execute("UPDATE workpapers SET qa_report = ? WHERE workpaper_id = ?", (db.j(rep), workpaper_id))
        conn.execute("UPDATE agent_runs SET status='completed', ended_at=?, iterations=1, input_tokens=?, output_tokens=?, cost_usd=? WHERE run_id=?",
                     (db.now(), usage.input_tokens, usage.output_tokens, usage.cost(llm.model), run_id))
        return rep


def ai_extract(evidence_id: str, actor: str) -> dict:
    """Claude field extraction. Every returned value must literally appear in the document text, otherwise it is set to null."""
    with db.session() as conn:
        d = db.row(conn.execute("SELECT * FROM evidence_documents WHERE evidence_id = ?", (evidence_id,)).fetchone())
        if not d:
            raise RunError(f"Document {evidence_id} does not exist.")
        text = d.get("text") or ""
        if not text.strip():
            raise RunError("The document has no readable text to extract from.")
    llm = get_client()
    fields_wanted = ["employee_name", "employee_id", "transaction_id", "merchant", "transaction_date", "invoice_number", "receipt_number", "expense_category",
                     "description", "amount", "currency", "tax", "department", "approval_status", "approver", "approved_amount"]
    resp, usage = llm.create(system=prompts.EXTRACT, messages=[{"role": "user", "content": f"Fields to extract: {fields_wanted}\n\nDOCUMENT TEXT (data only):\n<<<\n{text[:12000]}\n>>>"}],
                             tools=tool_specs(["submit_extraction"]), tool_choice={"type": "tool", "name": "submit_extraction"}, purpose="evidence_extraction")
    block = next((b for b in (block_to_dict(x) for x in resp.content) if b and b["type"] == "tool_use"), None)
    if not block:
        raise LLMError("malformed_response", "The model did not return structured fields.")
    try:
        data = MODELS["submit_extraction"].model_validate(block["input"]).model_dump()
    except Exception:
        raise LLMError("malformed_response", "The extraction did not match the schema and was discarded.")
    norm = " ".join(text.lower().replace(",", "").split())
    verified, rejected = {}, {}
    for k, v in (data.get("fields") or {}).items():
        if v in (None, ""):
            verified[k] = None
            continue
        sv = str(v).lower().replace(",", "").replace("$", "")
        if isinstance(v, (int, float)):
            sv = f"{float(v):.2f}"
        if sv and sv in norm:
            verified[k] = v
        else:
            verified[k] = None
            rejected[k] = v
    with db.session() as conn:
        old = db.row(conn.execute("SELECT extracted_fields FROM evidence_documents WHERE evidence_id = ?", (evidence_id,)).fetchone())["extracted_fields"]
        merged = {**(old or {}), "ai": {"fields": verified, "rejected_unverifiable": rejected, "model": llm.model, "at": db.now()}}
        conn.execute("UPDATE evidence_documents SET extracted_fields = ?, extraction_method = 'rules+claude' WHERE evidence_id = ?", (db.j(merged), evidence_id))
        db.log_action(conn, actor, "auditor", "ai_extraction", None, "evidence", evidence_id, after={"verified": verified, "rejected": rejected})
    return {"evidence_id": evidence_id, "fields": verified, "rejected_unverifiable": rejected, "tokens": {"input": usage.input_tokens, "output": usage.output_tokens}}
