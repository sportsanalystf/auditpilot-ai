"""Engagement scope: every tool call is restricted to the engagement's authorised data."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.database import db


class ToolError(Exception):
    """A tool could not complete. The message is shown to the agent and the auditor."""


@dataclass
class Scope:
    engagement_id: str
    department: str | None          # None means all departments
    period_start: str
    period_end: str
    financial_year: str
    name: str
    policy_decisions: dict = field(default_factory=dict)
    run_id: str | None = None
    actor: str = "agent"

    @property
    def period(self) -> tuple[str, str]:
        return (self.period_start, self.period_end)


def load_scope(conn, engagement_id: str, run_id: str | None = None, actor: str = "agent") -> Scope:
    e = db.row(conn.execute("SELECT * FROM audit_engagements WHERE engagement_id = ?", (engagement_id,)).fetchone())
    if not e:
        raise ToolError(f"Engagement {engagement_id} does not exist.")
    dept = None if (e["department"] or "").lower().startswith("all") else e["department"]
    return Scope(engagement_id, dept, e["period_start"], e["period_end"], e["financial_year"] or "", e["name"],
                 e.get("policy_decisions") or {}, run_id, actor)


def scoped_transactions(conn, scope: Scope, extra_where: str = "", params: tuple = ()) -> list[dict]:
    """The engagement population: the FY ledger rows for the engagement's department(s)."""
    sql = "SELECT * FROM transactions WHERE ledger_period = ?"
    p: list = [scope.financial_year or "FY2026"]
    if scope.department:
        sql += " AND department = ?"
        p.append(scope.department)
    if extra_where:
        sql += " AND " + extra_where
        p.extend(params)
    sql += " ORDER BY transaction_id"
    return db.rows(conn.execute(sql, p))


def get_transaction(conn, scope: Scope, transaction_id: str) -> dict:
    t = db.row(conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id.strip(),)).fetchone())
    if not t:
        raise ToolError(f"Transaction {transaction_id} does not exist in the ledger.")
    if scope.department and t["department"] != scope.department:
        raise ToolError(f"Transaction {transaction_id} belongs to {t['department']}, which is outside this engagement's scope.")
    return t


def included_document_ids(conn, scope: Scope) -> set[str]:
    return {r[0] for r in conn.execute("SELECT evidence_id FROM engagement_documents WHERE engagement_id=? AND included=1", (scope.engagement_id,))}


def money(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.2f}"
