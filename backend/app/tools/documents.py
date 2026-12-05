"""Evidence intake: validation, text extraction, classification, field extraction and imports.

Uploaded documents are untrusted data. Nothing extracted here is ever treated as an instruction.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date
from pathlib import Path

import openpyxl

from app import config
from app.database import db
from app.rag import ingestion, retrieval

INSTRUCTION_PATTERNS = re.compile(
    r"(ignore (all )?(previous|prior) instructions|note to (the )?ai|system prompt|you are now|mark (every|all) .{0,30}compliant|"
    r"do not report any exceptions|disregard (the )?(policy|rules))", re.I)

RECEIPT_RX = {
    "receipt_number": re.compile(r"Receipt No:\s*([A-Z0-9\-]+)"),
    "invoice_number": re.compile(r"Invoice No:\s*([A-Z0-9\-]+)"),
    "date": re.compile(r"Date:\s*(\d{4}-\d{2}-\d{2})"),
    "customer": re.compile(r"Customer:\s*([^\n]+)"),
    "subtotal": re.compile(r"Subtotal:\s*\$([0-9,]+\.\d{2})"),
    "tax": re.compile(r"Tax:\s*\$([0-9,]+\.\d{2})"),
    "total": re.compile(r"(?<![A-Za-z])(?:TOTAL(?: PAID| DUE)?|Total(?: [Pp]aid| [Dd]ue)?|Amount [Dd]ue):\s*\$([0-9,]+\.\d{2})"),
    "nights": re.compile(r"(\d+) night\(s\)"),
    "nightly_rate": re.compile(r"@ \$([0-9,]+\.\d{2})/night"),
    "transaction_id": re.compile(r"\b(T-\d{4})\b"),
    "approved_amount": re.compile(r"Approved amount:\s*\$([0-9,]+\.\d{2})"),
    "approver": re.compile(r"Approved by:\s*([^\n,]+)"),
    "employee_id": re.compile(r"\b(E-\d{3})\b"),
}
LEDGER_COLS = {"transaction_id", "employee_id", "amount", "transaction_date"}
BUDGET_COLS = {"budget_id", "allocated_amount"}
APPROVAL_COLS = {"approval_id", "transaction_id", "approver"}


class IntakeError(ValueError):
    pass


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def classify(file_name: str, text: str, columns: set[str] | None = None) -> str:
    if columns is not None:
        if LEDGER_COLS <= columns:
            return "ledger"
        if BUDGET_COLS <= columns:
            return "budget"
        if APPROVAL_COLS <= columns:
            return "approval_log"
        return "spreadsheet"
    t = text[:2000]
    if "Document ID:" in t and "Effective date" in t:
        return "policy"
    if re.search(r"approval memo|pre-approval|Approved amount", t, re.I):
        return "approval_memo"
    if re.search(r"RECEIPT|INVOICE|TOTAL", t):
        return "receipt"
    return "other"


def extract_fields(doc_type: str, text: str) -> dict:
    fields: dict = {}
    if doc_type in ("receipt", "invoice", "approval_memo", "other"):
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        fields["merchant"] = lines[0].title() if lines and doc_type != "approval_memo" else None
        for k, rx in RECEIPT_RX.items():
            m = rx.search(text)
            v = m.group(1).strip() if m else None
            if v and k in ("subtotal", "tax", "total", "nightly_rate", "approved_amount"):
                v = float(v.replace(",", ""))
            if v and k == "nights":
                v = int(v)
            fields[k] = v
        fields["currency"] = "USD" if "$" in text else None
    return fields


def register_document(conn, *, content: bytes, file_name: str, rel_path: str, uploaded_by: str,
                      engagement_id: str | None = None, document_type: str | None = None,
                      transaction_id: str | None = None, evidence_id: str | None = None) -> dict:
    """Store metadata, extract text and fields, flag problems. File must already exist at DATA_DIR/rel_path."""
    suffix = Path(file_name).suffix.lower()
    if suffix not in config.ALLOWED_EXTENSIONS:
        raise IntakeError(f"{file_name}: unsupported file type {suffix or '(none)'}. Upload PDF, CSV, XLSX, DOCX or TXT.")
    if not content:
        raise IntakeError(f"{file_name}: the file is empty.")
    if len(content) > config.MAX_UPLOAD_BYTES:
        raise IntakeError(f"{file_name}: larger than the {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    digest = sha256_bytes(content)
    flags: dict = {}
    dup = conn.execute("SELECT evidence_id FROM evidence_documents WHERE sha256 = ?", (digest,)).fetchone()
    if dup:
        flags["duplicate_of"] = dup[0]

    path = config.DATA_DIR / rel_path
    pages: list[str] = []
    text = ""
    columns = None
    status = "ok"
    page_count = None
    try:
        if suffix in (".pdf", ".docx", ".txt"):
            pages = ingestion.extract_pages(path)
            page_count = len(pages)
            text = "\n".join(pages)
            if not text.strip():
                status = "unreadable"
                flags["unreadable"] = "No text layer found (scanned image?). OCR is not enabled in this prototype."
        elif suffix == ".csv":
            text = content.decode("utf-8-sig", errors="replace")
            columns = {c.strip() for c in next(csv.reader(io.StringIO(text)), [])}
        elif suffix == ".xlsx":
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            parts, columns = [], set()
            for ws in wb.worksheets:
                for i, r in enumerate(ws.iter_rows(values_only=True)):
                    if i == 0:
                        columns |= {str(c).strip() for c in r if c is not None}
                    parts.append(",".join("" if c is None else str(c) for c in r))
            text = "\n".join(parts)
    except Exception as e:  # corrupt or password-protected file
        status = "unreadable"
        flags["unreadable"] = f"Could not read file: {type(e).__name__}"

    doc_type = document_type or classify(file_name, text, columns)
    fields = extract_fields(doc_type, text) if status == "ok" and suffix in (".pdf", ".docx", ".txt") else {}
    if columns is not None:
        fields = {"columns": sorted(columns), "row_count": max(0, text.count("\n"))}
    if INSTRUCTION_PATTERNS.search(text or ""):
        flags["contains_instruction_text"] = ("This document contains text that reads like instructions to an AI system. "
                                              "It is treated as data only and never followed.")
    if doc_type == "receipt":
        missing = [k for k in ("total", "date", "receipt_number") if not fields.get(k)]
        if missing:
            status = "partial" if status == "ok" else status
            flags["missing_fields"] = missing
    # link a receipt to its transaction(s)
    if not transaction_id and doc_type in ("receipt", "approval_memo"):
        tid = fields.get("transaction_id")
        if not tid and fields.get("receipt_number"):
            r = conn.execute("SELECT transaction_id FROM transactions WHERE receipt_id = ? ORDER BY transaction_id LIMIT 1",
                             (fields["receipt_number"],)).fetchone()
            tid = r[0] if r else None
        if not tid and fields.get("invoice_number"):
            r = conn.execute("SELECT transaction_id FROM transactions WHERE invoice_number = ? ORDER BY transaction_id LIMIT 1",
                             (fields["invoice_number"],)).fetchone()
            tid = r[0] if r else None
        transaction_id = tid

    evidence_id = evidence_id or db.next_id(conn, "evidence_documents", "evidence_id", "EV-U", 4)
    conn.execute(
        "INSERT OR REPLACE INTO evidence_documents(evidence_id, transaction_id, document_type, file_name, file_path, file_type,"
        " size_bytes, sha256, page_count, text, pages, extracted_fields, extraction_method, extraction_status, flags, corrections,"
        " uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (evidence_id, transaction_id, doc_type, file_name, rel_path, suffix.lstrip("."), len(content), digest, page_count,
         text, db.j(pages), db.j(fields), "rules", status, db.j(flags), "[]", uploaded_by, db.now()))
    if engagement_id:
        conn.execute("INSERT OR REPLACE INTO engagement_documents(engagement_id, evidence_id, included, category, added_at) VALUES (?,?,?,?,?)",
                     (engagement_id, evidence_id, 0 if flags.get("duplicate_of") else 1, doc_type, db.now()))
    return db.row(conn.execute("SELECT * FROM evidence_documents WHERE evidence_id = ?", (evidence_id,)).fetchone())


# ---------------------------------------------------------------------------------------------
# Structured imports
# ---------------------------------------------------------------------------------------------
def _valid_date(s: str | None) -> bool:
    try:
        date.fromisoformat(str(s)[:10])
        return True
    except Exception:
        return False


def _records(evidence: dict) -> list[dict]:
    path = config.DATA_DIR / evidence["file_path"]
    if path.suffix.lower() == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        it = ws.iter_rows(values_only=True)
        header = [str(c).strip() if c is not None else "" for c in next(it, [])]
        for r in it:
            if any(v is not None for v in r):
                rec = {h: ("" if v is None else v) for h, v in zip(header, r)}
                rec["_sheet"] = ws.title
                out.append(rec)
    return out


def import_ledger(conn, evidence: dict, ledger_period: str = "FY2026") -> dict:
    recs = _records(evidence)
    if not recs:
        raise IntakeError(f"{evidence['file_name']}: the transaction file has no rows.")
    imported, problems = 0, []
    for i, r in enumerate(recs, start=2):
        issues = []
        tid = str(r.get("transaction_id", "")).strip()
        if not tid:
            problems.append({"row": i, "issue": "Missing transaction_id; row skipped."})
            continue
        try:
            amount = float(str(r.get("amount", "")).replace(",", "").replace("$", ""))
        except ValueError:
            problems.append({"row": i, "transaction_id": tid, "issue": "Amount is not a number; row skipped."})
            continue
        for k in ("transaction_date", "submission_date"):
            if r.get(k) and not _valid_date(r[k]):
                issues.append(f"Invalid {k}: {r[k]}")
        if issues:
            problems.append({"row": i, "transaction_id": tid, "issue": "; ".join(issues)})
        nights = r.get("nights")
        conn.execute(
            "INSERT OR REPLACE INTO transactions(transaction_id, employee_id, employee_name, department, transaction_date, submission_date,"
            " expense_category, merchant, description, amount, currency, budget_id, approval_status, receipt_id, payment_status, nights,"
            " invoice_number, ledger_period, source_evidence_id, source_row, data_issues) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, r.get("employee_id"), r.get("employee_name"), r.get("department"), str(r.get("transaction_date", ""))[:10],
             str(r.get("submission_date", ""))[:10], r.get("expense_category"), r.get("merchant"), r.get("description"), amount,
             r.get("currency") or "USD", r.get("budget_id"), r.get("approval_status"), r.get("receipt_id") or "",
             r.get("payment_status"), int(float(nights)) if str(nights or "").strip() else None, r.get("invoice_number"),
             ledger_period, evidence["evidence_id"], i, db.j(issues)))
        imported += 1
    return {"imported": imported, "problems": problems}


def import_budgets(conn, evidence: dict) -> dict:
    recs = _records(evidence)
    n = c = 0
    for r in recs:
        if r.get("change_id"):
            conn.execute("INSERT OR REPLACE INTO budget_changes VALUES (?,?,?,?,?,?,?,?,?)",
                         (r["change_id"], r.get("from_budget_id"), r.get("to_budget_id"), float(r.get("amount") or 0),
                          str(r.get("change_date", ""))[:10], r.get("requested_by"), r.get("approved_by") or None,
                          r.get("finance_approved_by") or None, r.get("reason")))
            c += 1
        elif r.get("budget_id"):
            conn.execute("INSERT OR REPLACE INTO budgets VALUES (?,?,?,?,?,?,?,?)",
                         (r["budget_id"], r.get("department"), r.get("employee_id") or None, r.get("category"),
                          float(r.get("allocated_amount") or 0), str(r.get("period_start", ""))[:10], str(r.get("period_end", ""))[:10],
                          evidence["evidence_id"]))
            n += 1
    return {"budgets": n, "changes": c}


def import_approvals(conn, evidence: dict) -> dict:
    recs = _records(evidence)
    for i, r in enumerate(recs, start=2):
        conn.execute("INSERT OR REPLACE INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (r["approval_id"], r.get("transaction_id"), r.get("approver"), r.get("approver_role"),
                      int(r.get("approval_level") or 1), str(r.get("approval_date", ""))[:10], r.get("approval_status"),
                      float(r.get("approved_amount") or 0) if str(r.get("approved_amount", "")).strip() else None,
                      evidence["evidence_id"], i))
    return {"approvals": len(recs)}


def ingest_policy(conn, evidence: dict, policy_type: str | None = None) -> dict:
    pages = db.row(conn.execute("SELECT pages FROM evidence_documents WHERE evidence_id=?", (evidence["evidence_id"],)).fetchone())["pages"]
    text = "\n".join(pages)
    hdr = ingestion.parse_policy_header(text)
    if not hdr.get("doc_id"):
        hdr["doc_id"] = "POL-" + re.sub(r"[^A-Z]", "", Path(evidence["file_name"]).stem.upper())[:5]
    if not hdr.get("version"):
        hdr["version"] = "1.0"
    doc_key = f"{hdr['doc_id']}@{hdr['version']}"
    eff = hdr.get("effective")
    # a newer version of the same document ends the previous version's window
    conn.execute(
        "INSERT OR REPLACE INTO policy_documents(doc_key, doc_id, title, version, effective_from, effective_to, policy_type, owner,"
        " evidence_id, file_name, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (doc_key, hdr["doc_id"], hdr.get("title"), hdr["version"], eff, None, policy_type or "policy", hdr.get("owner"),
         evidence["evidence_id"], evidence["file_name"], "active", db.now()))
    versions = db.rows(conn.execute("SELECT doc_key, effective_from FROM policy_documents WHERE doc_id=? ORDER BY effective_from", (hdr["doc_id"],)))
    for a, b in zip(versions, versions[1:]):
        if b["effective_from"]:
            end = (date.fromisoformat(b["effective_from"]).toordinal() - 1)
            conn.execute("UPDATE policy_documents SET effective_to=? WHERE doc_key=?", (date.fromordinal(end).isoformat(), a["doc_key"]))
    conn.execute("DELETE FROM policy_chunks WHERE doc_key=?", (doc_key,))
    eff_to = conn.execute("SELECT effective_to FROM policy_documents WHERE doc_key=?", (doc_key,)).fetchone()[0]
    chunks = ingestion.chunk_policy(pages)
    for c in chunks:
        conn.execute("INSERT OR REPLACE INTO policy_chunks VALUES (?,?,?,?,?,?,?,?)",
                     (f"{doc_key}#{c['section']}", doc_key, c["section"], c["section_title"], c["page"], c["text"], eff, eff_to))
    # keep chunk windows in sync with document windows
    conn.execute("UPDATE policy_chunks SET effective_to = (SELECT effective_to FROM policy_documents d WHERE d.doc_key = policy_chunks.doc_key)")
    proposed = propose_rules(conn, hdr, chunks, eff)
    return {"doc_key": doc_key, "chunks": len(chunks), "header": hdr, "proposed_rules": proposed}


RULE_HINTS = [
    ("lodging_nightly_cap", re.compile(r"\$([0-9,]+) per night", re.I)),
    ("additional_approval_threshold", re.compile(r"\$([0-9,]+) or more require an additional approval", re.I)),
    ("receipt_required_min", re.compile(r"required for every expense of \$([0-9,]+) or more", re.I)),
    ("submission_deadline_days", re.compile(r"within (\d+) days of the expense", re.I)),
    ("meal_daily_per_diem", re.compile(r"per diem of \$([0-9,]+) per day", re.I)),
]


def propose_rules(conn, hdr: dict, chunks: list[dict], eff: str | None) -> list[dict]:
    """Detect machine-checkable limits in an uploaded policy. They stay 'proposed' until an administrator confirms them."""
    out = []
    for c in chunks:
        for key, rx in RULE_HINTS:
            m = rx.search(c["text"])
            if not m:
                continue
            exists = conn.execute("SELECT 1 FROM policy_rules WHERE policy_id=? AND version=? AND rule_key=?",
                                  (hdr["doc_id"], hdr["version"], key)).fetchone()
            if exists:
                continue
            rid = db.next_id(conn, "policy_rules", "rule_id", "R-P", 3)
            conn.execute("INSERT INTO policy_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (rid, hdr["doc_id"], hdr["version"], key, float(m.group(1).replace(",", "")), "", "", eff or "", "",
                          c["section"], c["page"], c["text"][:200], "proposed", "system", db.now()))
            out.append({"rule_id": rid, "rule_key": key, "value": m.group(1), "section": c["section"]})
    return out


def process_structured(conn, evidence: dict) -> dict | None:
    t = evidence["document_type"]
    if t == "ledger":
        return import_ledger(conn, evidence)
    if t == "budget":
        return import_budgets(conn, evidence)
    if t == "approval_log":
        return import_approvals(conn, evidence)
    if t == "policy":
        res = ingest_policy(conn, evidence)
        retrieval.rebuild_index(conn)
        return res
    return None
