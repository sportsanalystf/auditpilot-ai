"""SQLite persistence: schema, connections and small helpers."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_engagements (
  engagement_id TEXT PRIMARY KEY, name TEXT NOT NULL, organization TEXT, department TEXT,
  audit_type TEXT, period_start TEXT, period_end TEXT, financial_year TEXT, objective TEXT, scope TEXT,
  responsible_auditor TEXT, audit_manager TEXT, status TEXT DEFAULT 'planning', budget_allocation REAL,
  applicable_policies TEXT, policy_decisions TEXT DEFAULT '{}', audit_plan TEXT, plan_status TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS employees (employee_id TEXT PRIMARY KEY, employee_name TEXT, role TEXT, department TEXT);
CREATE TABLE IF NOT EXISTS transactions (
  transaction_id TEXT PRIMARY KEY, employee_id TEXT, employee_name TEXT, department TEXT,
  transaction_date TEXT, submission_date TEXT, expense_category TEXT, merchant TEXT, description TEXT,
  amount REAL, currency TEXT, budget_id TEXT, approval_status TEXT, receipt_id TEXT, payment_status TEXT,
  nights INTEGER, invoice_number TEXT, ledger_period TEXT, source_evidence_id TEXT, source_row INTEGER,
  data_issues TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS budgets (
  budget_id TEXT PRIMARY KEY, department TEXT, employee_id TEXT, category TEXT, allocated_amount REAL,
  period_start TEXT, period_end TEXT, source_evidence_id TEXT);
CREATE TABLE IF NOT EXISTS budget_changes (
  change_id TEXT PRIMARY KEY, from_budget_id TEXT, to_budget_id TEXT, amount REAL, change_date TEXT,
  requested_by TEXT, approved_by TEXT, finance_approved_by TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  approval_id TEXT PRIMARY KEY, transaction_id TEXT, approver TEXT, approver_role TEXT, approval_level INTEGER,
  approval_date TEXT, approval_status TEXT, approved_amount REAL, source_evidence_id TEXT, source_row INTEGER);
CREATE TABLE IF NOT EXISTS approval_authority (approver TEXT, role TEXT, department TEXT, max_amount REAL);
CREATE TABLE IF NOT EXISTS evidence_documents (
  evidence_id TEXT PRIMARY KEY, transaction_id TEXT, document_type TEXT, file_name TEXT, file_path TEXT,
  file_type TEXT, size_bytes INTEGER, sha256 TEXT, page_count INTEGER, text TEXT, pages TEXT,
  extracted_fields TEXT DEFAULT '{}', extraction_method TEXT, extraction_status TEXT, flags TEXT DEFAULT '{}',
  corrections TEXT DEFAULT '[]', uploaded_by TEXT, uploaded_at TEXT);
CREATE TABLE IF NOT EXISTS engagement_documents (
  engagement_id TEXT, evidence_id TEXT, included INTEGER DEFAULT 1, category TEXT, added_at TEXT,
  PRIMARY KEY (engagement_id, evidence_id));
CREATE TABLE IF NOT EXISTS policy_documents (
  doc_key TEXT PRIMARY KEY, doc_id TEXT, title TEXT, version TEXT, effective_from TEXT, effective_to TEXT,
  policy_type TEXT, owner TEXT, evidence_id TEXT, file_name TEXT, status TEXT DEFAULT 'active', created_at TEXT);
CREATE TABLE IF NOT EXISTS policy_chunks (
  chunk_id TEXT PRIMARY KEY, doc_key TEXT, section TEXT, section_title TEXT, page INTEGER, text TEXT,
  effective_from TEXT, effective_to TEXT);
CREATE TABLE IF NOT EXISTS policy_rules (
  rule_id TEXT PRIMARY KEY, policy_id TEXT, version TEXT, rule_key TEXT, value REAL, unit TEXT, applies_to TEXT,
  effective_from TEXT, effective_to TEXT, section TEXT, page INTEGER, description TEXT, status TEXT DEFAULT 'active',
  updated_by TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS audit_tests (
  test_run_id TEXT PRIMARY KEY, engagement_id TEXT, agent_run_id TEXT, test_type TEXT, test_name TEXT,
  parameters TEXT, population_count INTEGER, examined_count INTEGER, exceptions_count INTEGER, results TEXT,
  sampling TEXT, executed_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_findings (
  finding_id TEXT PRIMARY KEY, engagement_id TEXT, agent_run_id TEXT, transaction_ids TEXT, employee_id TEXT,
  exception_type TEXT, classification TEXT, severity TEXT, title TEXT, amount REAL, explanation TEXT,
  reason_flagged TEXT, missing_information TEXT, recommended_next_step TEXT, confidence TEXT,
  test_run_ids TEXT, evidence_refs TEXT, validation TEXT, support_status TEXT, review_status TEXT DEFAULT 'pending',
  management_response TEXT, assigned_reviewer TEXT, agent_reassessment TEXT, version INTEGER DEFAULT 1,
  origin TEXT DEFAULT 'agent', created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS finding_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id TEXT, version INTEGER, snapshot TEXT, changed_by TEXT,
  change_reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS human_reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id TEXT, engagement_id TEXT, reviewer TEXT, role TEXT,
  decision TEXT, feedback TEXT, edits TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS human_requests (
  request_id TEXT PRIMARY KEY, engagement_id TEXT, agent_run_id TEXT, tool_use_id TEXT, kind TEXT, question TEXT,
  context TEXT, options TEXT, related_transaction_ids TEXT, status TEXT DEFAULT 'open', response TEXT,
  selected_option TEXT, responded_by TEXT, created_at TEXT, answered_at TEXT);
CREATE TABLE IF NOT EXISTS workpapers (
  workpaper_id TEXT PRIMARY KEY, engagement_id TEXT, version INTEGER, status TEXT, content TEXT,
  conclusion TEXT, preparer TEXT, preparer_signed_at TEXT, reviewer TEXT, reviewer_signed_at TEXT,
  reviewer_comments TEXT, attestation INTEGER DEFAULT 0, source_run_id TEXT, locked INTEGER DEFAULT 0,
  stale INTEGER DEFAULT 0, qa_report TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS workpaper_revisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, workpaper_id TEXT, section_key TEXT, statement_id TEXT, actor TEXT,
  actor_role TEXT, action TEXT, before TEXT, after TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS agent_runs (
  run_id TEXT PRIMARY KEY, engagement_id TEXT, run_type TEXT, target_id TEXT, status TEXT, started_at TEXT,
  ended_at TEXT, iterations INTEGER DEFAULT 0, tool_calls INTEGER DEFAULT 0, input_tokens INTEGER DEFAULT 0,
  output_tokens INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, model TEXT, prompt_version TEXT, error TEXT,
  state TEXT, summary TEXT, started_by TEXT);
CREATE TABLE IF NOT EXISTS agent_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, engagement_id TEXT, event_type TEXT, title TEXT,
  detail TEXT, tool_name TEXT, payload TEXT, status TEXT, duration_ms INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS api_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, engagement_id TEXT, purpose TEXT, model TEXT,
  input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0,
  cost_usd REAL, latency_ms INTEGER, status TEXT, error TEXT,
  prompt_version TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, actor_role TEXT, action TEXT, engagement_id TEXT,
  object_type TEXT, object_id TEXT, before TEXT, after TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_events_run ON agent_events(run_id, id);
CREATE INDEX IF NOT EXISTS ix_events_eng ON agent_events(engagement_id, id);
CREATE INDEX IF NOT EXISTS ix_find_eng ON audit_findings(engagement_id);
"""

_lock = threading.RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def session():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(api_usage)")}
    for c in ("cache_read_tokens", "cache_write_tokens"):  # databases created before prompt caching was added
        if c not in cols:
            conn.execute(f"ALTER TABLE api_usage ADD COLUMN {c} INTEGER DEFAULT 0")
    conn.commit()


def row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k, v in list(d.items()):
        if isinstance(v, str) and v[:1] in "[{" and k not in ("text", "description", "explanation", "detail", "feedback"):
            try:
                d[k] = json.loads(v)
            except Exception:
                pass
    return d


def rows(rs: Iterable[sqlite3.Row]) -> list[dict]:
    return [row(r) for r in rs]


def j(v: Any) -> str:
    return json.dumps(v, default=str)


def next_id(conn: sqlite3.Connection, table: str, col: str, prefix: str, width: int = 4) -> str:
    with _lock:
        r = conn.execute(f"SELECT {col} FROM {table} WHERE {col} LIKE ? ORDER BY {col} DESC LIMIT 1", (prefix + "%",)).fetchone()
        n = int(r[0][len(prefix):]) + 1 if r and r[0][len(prefix):].isdigit() else 1
        return f"{prefix}{n:0{width}d}"


def log_action(conn, actor: str, role: str, action: str, engagement_id: str | None, object_type: str,
               object_id: str | None, before: Any = None, after: Any = None) -> None:
    conn.execute(
        "INSERT INTO audit_log(actor, actor_role, action, engagement_id, object_type, object_id, before, after, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (actor, role, action, engagement_id, object_type, object_id,
         j(before) if before is not None else None, j(after) if after is not None else None, now()))
