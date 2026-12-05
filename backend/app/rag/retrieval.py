"""Policy retrieval with metadata filtering, effective-date checks and conflict detection."""
from __future__ import annotations

import threading

from app import config
from app.database import db
from app.rag.vector_store import LocalVectorStore

_store: LocalVectorStore | None = None
_lock = threading.Lock()
INDEX_FILE = config.INDEX_DIR / "policy_index.pkl"


def rebuild_index(conn) -> int:
    global _store
    chunks = db.rows(conn.execute(
        "SELECT c.*, d.title, d.doc_id, d.version, d.policy_type, d.file_name, d.evidence_id FROM policy_chunks c "
        "JOIN policy_documents d ON d.doc_key = c.doc_key WHERE d.status = 'active'"))
    with _lock:
        s = LocalVectorStore()
        if chunks:
            s.build(chunks)
            s.save(INDEX_FILE)
        _store = s
    return len(chunks)


def get_store(conn) -> LocalVectorStore:
    global _store
    if _store is None:
        if INDEX_FILE.exists():
            try:
                _store = LocalVectorStore.load(INDEX_FILE)
                return _store
            except Exception:
                pass
        rebuild_index(conn)
    return _store


def in_effect(eff_from: str | None, eff_to: str | None, start: str, end: str) -> bool:
    """True when the policy window overlaps the audit period."""
    if eff_from and eff_from > end:
        return False
    if eff_to and eff_to < start:
        return False
    return True


def applicable_rules(conn, rule_key: str, on_date: str | None = None, period: tuple[str, str] | None = None) -> list[dict]:
    rs = db.rows(conn.execute("SELECT * FROM policy_rules WHERE rule_key = ? AND status = 'active'", (rule_key,)))
    out = []
    for r in rs:
        if on_date and not in_effect(r["effective_from"], r["effective_to"] or None, on_date, on_date):
            continue
        if period and not in_effect(r["effective_from"], r["effective_to"] or None, *period):
            continue
        out.append(r)
    return out


def rule_conflicts(conn, period: tuple[str, str]) -> list[dict]:
    """Rules with the same key, different values, and overlapping windows inside the audit period."""
    keys = [r[0] for r in conn.execute("SELECT DISTINCT rule_key FROM policy_rules WHERE status='active'")]
    out = []
    for k in keys:
        rs = applicable_rules(conn, k, period=period)
        vals = {(r["value"], r["applies_to"]) for r in rs}
        if len(rs) > 1 and len(vals) > 1:
            out.append({"rule_key": k, "rules": rs})
    return out


def search_policy(conn, query: str, document_type: str | None = None, audit_period: tuple[str, str] | None = None,
                  top_k: int = 5) -> dict:
    store = get_store(conn)
    hits = []
    for pos, score, dense, kw in store.search(query, k=max(top_k * 3, 12)):
        m = store.meta[pos]
        if document_type and document_type.lower() not in (m.get("policy_type") or "").lower() and document_type.lower() not in (m.get("title") or "").lower():
            continue
        effective = in_effect(m.get("effective_from"), m.get("effective_to"), *audit_period) if audit_period else True
        hits.append({
            "evidence_id": f"POL:{m['chunk_id']}",
            "document": m.get("title"),
            "document_id": m.get("doc_id"),
            "version": m.get("version"),
            "file_name": m.get("file_name"),
            "section": m["section"],
            "section_title": m["section_title"],
            "page": m["page"],
            "effective_from": m.get("effective_from"),
            "effective_to": m.get("effective_to") or None,
            "in_effect_for_audit_period": effective,
            "excerpt": m["text"],
            "relevance": round(score, 3),
            "semantic_score": round(dense, 3),
            "keyword_score": round(kw, 3),
        })
    hits.sort(key=lambda h: (not h["in_effect_for_audit_period"], -h["relevance"]))
    hits = hits[:top_k]
    conflicts = []
    if audit_period:
        for c in rule_conflicts(conn, audit_period):
            sections = {(r["policy_id"], r["section"]) for r in c["rules"]}
            relevant = any((h["document_id"], h["section"]) in sections for h in hits) or c["rule_key"].split("_")[0] in query.lower()
            if relevant:
                conflicts.append({
                    "rule_key": c["rule_key"],
                    "message": "More than one policy in force during the audit period sets a different value for this rule. "
                               "The auditor must confirm which applies.",
                    "sources": [{"rule_id": r["rule_id"], "policy_id": r["policy_id"], "version": r["version"], "value": r["value"],
                                 "unit": r["unit"], "section": r["section"], "page": r["page"], "effective_from": r["effective_from"],
                                 "effective_to": r["effective_to"] or None, "evidence_id": f"RULE:{r['rule_id']}"} for r in c["rules"]],
                })
    excluded = [h for h in hits if not h["in_effect_for_audit_period"]]
    return {"query": query, "audit_period": list(audit_period) if audit_period else None, "results": hits,
            "policy_conflicts": conflicts,
            "note": (f"{len(excluded)} result(s) are not in effect for the audit period and must not be applied to it."
                     if excluded else "All results are in effect for the audit period.")}
