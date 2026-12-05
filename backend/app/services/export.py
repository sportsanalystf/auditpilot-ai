"""Workpaper and audit report export to DOCX and PDF."""
from __future__ import annotations

import html
from pathlib import Path

import pymupdf
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from app import config
from app.database import db
from app.tools.workpaper import CONCLUSIONS

STATUS_LABEL = {"supported": "Supported", "partially_supported": "Partially supported", "unsupported": "Unsupported", "conflicting": "Conflicting evidence",
                "requires_review": "Requires auditor review", "auditor_attested": "Auditor attested"}


def _context(conn, workpaper_id: str) -> dict:
    w = db.row(conn.execute("SELECT * FROM workpapers WHERE workpaper_id = ?", (workpaper_id,)).fetchone())
    e = db.row(conn.execute("SELECT * FROM audit_engagements WHERE engagement_id = ?", (w["engagement_id"],)).fetchone())
    revs = db.rows(conn.execute("SELECT * FROM workpaper_revisions WHERE workpaper_id = ? ORDER BY id", (workpaper_id,)))
    fs = db.rows(conn.execute("SELECT * FROM audit_findings WHERE engagement_id = ? ORDER BY finding_id", (w["engagement_id"],)))
    return {"w": w, "e": e, "revs": revs, "findings": fs}


def _banner(w: dict) -> str:
    if w["status"] == "approved":
        return f"APPROVED — prepared by {w['preparer']}, approved by {w['reviewer']} on {str(w['reviewer_signed_at'])[:10]}. Locked."
    if w["status"] == "preparer_signed":
        return f"SIGNED BY PREPARER ({w['preparer']}) — awaiting audit manager approval."
    return "DRAFT — prepared with AI assistance. Not reviewed or approved. Statements marked [AI] were drafted by the agent."


def _ref_text(r: dict) -> str:
    parts = [r.get("source_document") or r.get("ref")]
    if r.get("page"):
        parts.append(f"p.{r['page']}")
    if r.get("section"):
        parts.append(str(r["section"]))
    if r.get("row"):
        parts.append(f"row {r['row']}")
    if r.get("transaction_id"):
        parts.append(r["transaction_id"])
    return ", ".join(str(p) for p in parts if p) + ("" if r.get("valid", True) else " [UNVERIFIED]")


def to_docx(conn, workpaper_id: str, kind: str = "workpaper") -> Path:
    c = _context(conn, workpaper_id)
    w, e = c["w"], c["e"]
    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    d.add_heading(("Audit Report: " if kind == "report" else "Audit Workpaper: ") + e["name"], level=1)
    p = d.add_paragraph(_banner(w))
    p.runs[0].font.color.rgb = RGBColor(0xA3, 0x24, 0x1C) if w["status"] != "approved" else RGBColor(0x23, 0x70, 0x4A)
    p.runs[0].bold = True
    meta = d.add_table(rows=0, cols=4)
    meta.style = "Light Grid Accent 1"
    for a, b, c2, d2 in [("Organization", e["organization"], "Department", e["department"]), ("Audit period", f"{e['period_start']} to {e['period_end']}", "Workpaper", w["workpaper_id"]),
                         ("Auditor", e["responsible_auditor"], "Reviewer", e["audit_manager"]), ("Status", w["status"], "Conclusion", CONCLUSIONS.get(w["conclusion"] or "", "Not selected"))]:
        cells = meta.add_row().cells
        for i, v in enumerate((a, b, c2, d2)):
            cells[i].text = str(v or "")
    for s in w["content"]["sections"]:
        if kind == "report" and s["key"] in ("population_sampling", "evidence_reviewed") and False:
            continue
        d.add_heading(f"{s['letter']}. {s['title']}" + ("  (accepted)" if s.get("accepted") else ""), level=2)
        for stt in s["statements"]:
            para = d.add_paragraph(style="List Bullet")
            tag = "[AI] " if stt.get("ai_generated") else ("[Auditor] " if stt["origin"] == "auditor" else "")
            para.add_run(tag + stt["text"])
            label = STATUS_LABEL.get(stt["status"], stt["status"])
            r = para.add_run(f"  — {label}")
            r.italic = True
            r.font.size = Pt(9)
            for ref in stt.get("refs") or []:
                rp = d.add_paragraph(f"Source: {_ref_text(ref)}")
                rp.paragraph_format.left_indent = Pt(28)
                rp.runs[0].font.size = Pt(8.5)
                rp.runs[0].font.color.rgb = RGBColor(0x4A, 0x55, 0x68)
            if stt.get("resolution"):
                rp = d.add_paragraph(f"Resolution by {stt['resolution']['by']}: {stt['resolution']['note']}")
                rp.paragraph_format.left_indent = Pt(28)
                rp.runs[0].font.size = Pt(8.5)
        t = s.get("table")
        if t and t.get("rows"):
            tbl = d.add_table(rows=1, cols=len(t["columns"]))
            tbl.style = "Light List Accent 1"
            for i, col in enumerate(t["columns"]):
                tbl.rows[0].cells[i].text = col
            for row in t["rows"][:200]:
                cells = tbl.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = str(v)
    d.add_heading("Revision history", level=2)
    for r in c["revs"][-40:]:
        d.add_paragraph(f"{r['created_at']}  {r['actor']} ({r['actor_role']}): {r['action']} {r['section_key'] or ''} {r['statement_id'] or ''}", style="List Bullet")
    foot = d.add_paragraph("Fictional data for an academic prototype. AuditPilot AI does not perform a certified or complete financial audit.")
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    out = config.EXPORT_DIR / f"{w['workpaper_id']}_{kind}.docx"
    out.parent.mkdir(parents=True, exist_ok=True)
    d.save(out)
    return out


CSS = """
body { font-family: sans-serif; font-size: 9.5pt; color: #14213D; }
h1 { font-size: 15pt; margin: 0 0 4pt 0; } h2 { font-size: 11.5pt; margin: 12pt 0 4pt 0; border-bottom: 1px solid #CBD3DE; }
.banner { color: #A3241C; font-weight: bold; margin: 4pt 0 8pt 0; } .ok { color: #23704A; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0; } td, th { border: 1px solid #CBD3DE; padding: 2pt 4pt; font-size: 8pt; text-align: left; vertical-align: top; }
th { background-color: #E7ECF2; } .st { margin: 3pt 0; } .src { font-size: 7.5pt; color: #4A5568; margin-left: 14pt; }
.tag { font-weight: bold; color: #B8461B; } .status { font-style: italic; font-size: 7.5pt; color: #4A5568; } .foot { font-size: 7pt; color: #6B7688; margin-top: 12pt; }
"""


def to_pdf(conn, workpaper_id: str, kind: str = "workpaper") -> Path:
    c = _context(conn, workpaper_id)
    w, e = c["w"], c["e"]
    h = html.escape
    parts = [f"<h1>{'Audit Report' if kind == 'report' else 'Audit Workpaper'}: {h(e['name'])}</h1>",
             f"<p class='banner {'ok' if w['status'] == 'approved' else ''}'>{h(_banner(w))}</p>",
             "<table>" + "".join(f"<tr><th>{a}</th><td>{h(str(b or ''))}</td><th>{c2}</th><td>{h(str(d2 or ''))}</td></tr>" for a, b, c2, d2 in [
                 ("Organization", e["organization"], "Department", e["department"]), ("Audit period", f"{e['period_start']} to {e['period_end']}", "Workpaper", w["workpaper_id"]),
                 ("Auditor", e["responsible_auditor"], "Reviewer", e["audit_manager"]), ("Status", w["status"], "Conclusion", CONCLUSIONS.get(w["conclusion"] or "", "Not selected"))]) + "</table>"]
    for s in w["content"]["sections"]:
        parts.append(f"<h2>{s['letter']}. {h(s['title'])}{' (accepted)' if s.get('accepted') else ''}</h2>")
        for st in s["statements"]:
            tag = "<span class='tag'>[AI]</span> " if st.get("ai_generated") else ("<span class='tag'>[Auditor]</span> " if st["origin"] == "auditor" else "")
            parts.append(f"<p class='st'>{tag}{h(st['text'])} <span class='status'>— {h(STATUS_LABEL.get(st['status'], st['status']))}</span></p>")
            for ref in st.get("refs") or []:
                parts.append(f"<p class='src'>Source: {h(_ref_text(ref))}</p>")
            if st.get("resolution"):
                parts.append(f"<p class='src'>Resolution by {h(st['resolution']['by'])}: {h(st['resolution']['note'])}</p>")
        t = s.get("table")
        if t and t.get("rows"):
            parts.append("<table><tr>" + "".join(f"<th>{h(col)}</th>" for col in t["columns"]) + "</tr>" +
                         "".join("<tr>" + "".join(f"<td>{h(str(v))}</td>" for v in row) + "</tr>" for row in t["rows"][:200]) + "</table>")
    parts.append("<h2>Revision history</h2>" + "".join(f"<p class='src'>{h(r['created_at'])} {h(r['actor'] or '')} ({h(r['actor_role'] or '')}): {h(r['action'])} {h(r['section_key'] or '')} {h(r['statement_id'] or '')}</p>" for r in c["revs"][-40:]))
    parts.append("<p class='foot'>Fictional data for an academic prototype. AuditPilot AI does not perform a certified or complete financial audit.</p>")
    out = config.EXPORT_DIR / f"{w['workpaper_id']}_{kind}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    story = pymupdf.Story(html="<body>" + "".join(parts) + "</body>", user_css=CSS)
    writer = pymupdf.DocumentWriter(str(out))
    box = pymupdf.paper_rect("letter")
    where = box + (48, 48, -48, -48)
    more = True
    while more:
        dev = writer.begin_page(box)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return out


def render_page_png(conn, evidence_id: str, page: int, highlight: str | None = None, zoom: float = 1.6) -> bytes:
    d = db.row(conn.execute("SELECT * FROM evidence_documents WHERE evidence_id = ?", (evidence_id,)).fetchone())
    if not d or d["file_type"] != "pdf":
        raise ValueError("Page preview is available for PDF documents only.")
    with pymupdf.open(config.DATA_DIR / d["file_path"]) as doc:
        if not (1 <= page <= len(doc)):
            raise ValueError(f"Page {page} does not exist.")
        pg = doc[page - 1]
        if highlight:
            needle = " ".join(highlight.split())[:120]
            hits = pg.search_for(needle) or pg.search_for(needle[:60])
            for r in hits[:6]:
                a = pg.add_highlight_annot(r)
                a.set_colors(stroke=(1, 0.85, 0.2))
                a.update()
        return pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


# ---------------------------------------------------------------------------------------------- Excel workpaper
# Audit firms keep testing workpapers in Excel: a lead schedule that ties to the books, a testing grid with
# tickmarks per attribute, a document-request (PBC) list and review notes. This export produces that layout
# from the same stored records the Word/PDF export uses. Nothing in it is generated by the model at export time.

GRID_TESTS = [  # (test_type, column header, what the attribute checks)
    ("missing_documentation", "Receipt on file", "Itemized receipt or invoice exists for the claim"),
    ("amount_reconciliation", "Agrees to receipt", "Ledger amount equals the receipt total"),
    ("approval_verification", "Approved", "Required approvals exist, by an authorized approver, for the claimed amount"),
    ("policy_threshold", "Within policy cap", "Lodging and meal rates are within the governing policy caps"),
    ("period_compliance", "In period / on time", "Expense falls in the audit period and was submitted within 60 days"),
    ("category_compliance", "Allowable category", "Category is permitted and items are reimbursable"),
    ("duplicate_detection", "Not a duplicate", "No other claim for the same invoice or trip leg"),
    ("budget_compliance", "Within budget", "Individual and category budget allocations are not exceeded"),
    ("identifier_consistency", "Claimant matches", "Employee ID, name and department agree with the HR record"),
    ("unusual_expenditure", "No split / outlier", "No purchases split below the approval threshold; no statistical outliers"),
]
TICK_LEGEND = [("✓", "Attribute tested; no exception"), ("✗", "Exception noted (see Findings)"),
               ("⚠", "Potential exception or evidence gap; needs follow-up"), ("C", "Flagged by the test, cleared on investigation (see Findings)"),
               ("n/t", "Not tested in this engagement")]
CLASS_LABEL = {"verified_exception": "Verified exception", "potential_exception": "Potential exception", "insufficient_evidence": "Insufficient evidence",
               "conflicting_evidence": "Conflicting evidence", "no_exception": "No exception", "requires_auditor_judgment": "Requires auditor judgement"}


def _latest_tests(conn, engagement_id: str) -> dict:
    """The most recent stored run of each audit test (a re-run after a policy decision supersedes the first)."""
    out = {}
    for t in db.rows(conn.execute("SELECT * FROM audit_tests WHERE engagement_id = ? ORDER BY created_at, test_run_id", (engagement_id,))):
        out[t["test_type"]] = t
    return out


def testing_grid(conn, engagement_id: str, findings: list[dict]) -> list[dict]:
    """Per-transaction attribute results with tickmarks, derived from stored test results and findings."""
    from app.tools.context import load_scope, scoped_transactions
    tests = _latest_tests(conn, engagement_id)
    txns = scoped_transactions(conn, load_scope(conn, engagement_id, actor="export"))
    by_txn: dict[str, list[dict]] = {}
    for f in findings:
        for tid in f.get("transaction_ids") or []:
            by_txn.setdefault(tid, []).append(f)
    grid = []
    for t in txns:
        tid = t["transaction_id"]
        fs = by_txn.get(tid, [])
        cleared = bool(fs) and all(f["classification"] == "no_exception" for f in fs)
        marks, notes = {}, []
        for test_type, header, _ in GRID_TESTS:
            run = tests.get(test_type)
            if not run:
                marks[header] = "n/t"
                continue
            exc = [x for x in (run["results"] or {}).get("exceptions", []) if tid in (x.get("transaction_ids") or [])]
            if not exc:
                marks[header] = "✓"
            elif cleared:
                marks[header] = "C"
            elif any(x.get("classification_hint") == "exception" for x in exc):
                marks[header] = "✗"
            else:
                marks[header] = "⚠"
            for x in exc:
                notes.append(f"{header}: {x.get('actual')}")
        refs = []
        for f in fs:
            r = f"{f['finding_id']} {CLASS_LABEL.get(f['classification'], f['classification'])}"
            if f.get("review_status") and f["review_status"] != "pending":
                r += f" ({'auditor ' + f['review_status']})"
            refs.append(r)
        grid.append({"transaction_id": tid, "date": t["transaction_date"], "employee": t["employee_name"], "category": t["expense_category"],
                     "merchant": t["merchant"], "amount": t["amount"], "marks": marks, "findings": "; ".join(refs), "notes": " | ".join(notes),
                     "ledger_ref": f"{t.get('source_evidence_id') or 'EV-L001'} row {t.get('source_row')}"})
    return grid


def document_requests(conn, engagement_id: str, findings: list[dict]) -> list[dict]:
    """The document request list (PBC list): evidence the agent or the auditor asked for, and its status."""
    out = []
    for r in db.rows(conn.execute("SELECT * FROM human_requests WHERE engagement_id = ? AND kind = 'missing_evidence' ORDER BY created_at", (engagement_id,))):
        sel = (r.get("selected_option") or "").lower()
        status = "Open" if r["status"] == "open" else ("Received" if "upload" in sel or "receiv" in sel else "Closed without document")
        out.append({"id": r["request_id"], "transactions": ", ".join(r.get("related_transaction_ids") or []), "requested": r["question"],
                    "raised_by": "AuditPilot agent", "raised_at": str(r["created_at"])[:10], "status": status,
                    "resolution": ". ".join(x.rstrip(".") for x in [r.get("selected_option"), r.get("response")] if x) + (f" ({r['responded_by']})" if r.get("responded_by") else "")})
    seen = {tuple(sorted((x["transactions"] or "").split(", "))) for x in out}
    for f in findings:
        tids = f.get("transaction_ids") or []
        needs = f["classification"] in ("insufficient_evidence", "conflicting_evidence") or f.get("support_status") in ("insufficient", "needs_evidence") \
            or f.get("review_status") in ("needs_evidence", "rejected")
        if not needs or tuple(sorted(tids)) in seen and f["classification"] != "conflicting_evidence":
            continue
        ask = f.get("missing_information") or f.get("recommended_next_step") or "Supporting documentation"
        if f.get("review_status") == "rejected":
            ask = f"{f.get('recommended_next_step') or 'Document supporting the auditor’s rejection'} (auditor rejected the finding; the agent could not verify the stated reason)"
        out.append({"id": f"DR-{f['finding_id']}", "transactions": ", ".join(tids), "requested": ask, "raised_by": "From finding " + f["finding_id"],
                    "raised_at": str(f.get("updated_at") or f.get("created_at") or "")[:10], "status": "Open", "resolution": ""})
    return out


def to_xlsx(conn, workpaper_id: str) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.comments import Comment
    from openpyxl.utils import get_column_letter

    from app.tools.context import load_scope
    from app.tools.evidence import reconcile_budget

    c = _context(conn, workpaper_id)
    w, e, findings = c["w"], c["e"], c["findings"]
    eid = e["engagement_id"]
    content = w["content"] if isinstance(w["content"], dict) else {}
    wb = Workbook()
    navy, grey = "1F2A44", "F2F4F7"
    H = Font(bold=True, color="FFFFFF")
    HF = PatternFill("solid", fgColor=navy)
    B = Font(bold=True)
    thin = Side(style="thin", color="D0D5DD")
    box = Border(top=thin, bottom=thin, left=thin, right=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    money = '#,##0.00;[Red](#,##0.00)'
    ref = lambda s: f"{w['workpaper_id']}.{s}"  # noqa: E731

    def header(ws, row: int, cols: list[str]):
        for i, h in enumerate(cols, 1):
            cell = ws.cell(row=row, column=i, value=h)
            cell.font, cell.fill, cell.alignment, cell.border = H, HF, Alignment(wrap_text=True, vertical="center"), box

    def title(ws, text: str, sub: str):
        ws["A1"] = text
        ws["A1"].font = Font(bold=True, size=14, color=navy)
        ws["A2"] = sub
        ws["A2"].font = Font(italic=True, color="667085")
        ws["A3"] = _banner(w)
        ws["A3"].font = Font(bold=True, color="23704A" if w["status"] == "approved" else "A3241C")

    def widths(ws, ws_widths: list[int]):
        for i, wd in enumerate(ws_widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = wd

    # ---- 1. Cover
    ws = wb.active
    ws.title = "Cover"
    title(ws, f"Audit Workpaper: {e['name']}", f"Workpaper {w['workpaper_id']} (version {w['version']}). Index of tabs below.")
    meta = [("Organization", e["organization"]), ("Department", e["department"]), ("Engagement", eid), ("Audit type", e.get("audit_type")),
            ("Audit period", f"{e['period_start']} to {e['period_end']}"), ("Objective", e.get("objective")),
            ("Prepared by", w.get("preparer") or e["responsible_auditor"]), ("Preparer signed", str(w.get("preparer_signed_at") or "")[:19] or "Not signed"),
            ("Reviewed by", w.get("reviewer") or e["audit_manager"]), ("Reviewer signed", str(w.get("reviewer_signed_at") or "")[:19] or "Not signed"),
            ("Status", w["status"]), ("Conclusion", CONCLUSIONS.get(w.get("conclusion") or "", "Not selected"))]
    for i, (k, v) in enumerate(meta, 5):
        ws.cell(row=i, column=1, value=k).font = B
        ws.cell(row=i, column=2, value=str(v or "")).alignment = wrap
    r = 5 + len(meta) + 1
    ws.cell(row=r, column=1, value="Tab index").font = Font(bold=True, size=12, color=navy)
    tabs = [("Lead", "Lead schedule: budget reconciliation that ties the population to the ledger and budget schedule"),
            ("Testing", "Attribute testing grid: every transaction in scope against each audit attribute, with tickmarks"),
            ("Findings", "Exceptions and findings, with classification, risk, auditor review and evidence"),
            ("Doc requests", "Document request list (PBC): evidence requested from the department and its status"),
            ("Workpaper", "Narrative workpaper sections A–M, one row per statement, with origin and support status"),
            ("Review notes", "Reviewer decisions, sign-offs and every edit to the draft"),
            ("Sources", "Evidence index: every source cited in this workpaper")]
    for i, (k, v) in enumerate(tabs, r + 1):
        ws.cell(row=i, column=1, value=f"{ref(k[:3].upper())}  {k}").font = B
        ws.cell(row=i, column=2, value=v)
    r = r + len(tabs) + 2
    ws.cell(row=r, column=1, value="Tickmark legend").font = Font(bold=True, size=12, color=navy)
    for i, (k, v) in enumerate(TICK_LEGEND, r + 1):
        ws.cell(row=i, column=1, value=k).alignment = Alignment(horizontal="center")
        ws.cell(row=i, column=2, value=v)
    r = r + len(TICK_LEGEND) + 2
    ws.cell(row=r, column=1, value="AI assistance").font = Font(bold=True, size=12, color=navy)
    ws.cell(row=r + 1, column=2, value=content.get("ai_draft_notice") or "Narrative statements marked 'AI' were drafted by the AuditPilot agent and reviewed by the auditor. "
            "All amounts and test results were computed by deterministic code, not by the model.").alignment = wrap
    ws.cell(row=r + 2, column=2, value="Prototype output on fictional data. Not a certified audit product.").font = Font(italic=True, color="667085")
    widths(ws, [24, 110])

    # ---- 2. Lead schedule
    ws = wb.create_sheet("Lead")
    scope = load_scope(conn, eid, actor="export")
    title(ws, "Lead schedule: budget reconciliation", f"{ref('LEA')}. Ledger EV-L001 and budget schedule EV-B001. Formulas recompute the derived columns.")
    cols = ["Budget", "Approved budget (after approved reallocations)", "Submitted", "Approved", "Reimbursed", "Remaining", "Over budget", "Utilization", "Transactions", "Source"]
    header(ws, 5, cols)
    rows = reconcile_budget(conn, scope, group_by="budget")["rows"]
    first = 6
    for i, x in enumerate(rows, first):
        ws.cell(row=i, column=1, value=x["group"])
        ws.cell(row=i, column=2, value=x.get("approved_budget"))
        ws.cell(row=i, column=3, value=x["total_submitted"])
        ws.cell(row=i, column=4, value=x["total_approved"])
        ws.cell(row=i, column=5, value=x["total_reimbursed"])
        ws.cell(row=i, column=6, value=f"=IF(B{i}=\"\",\"\",B{i}-C{i})")
        ws.cell(row=i, column=7, value=f"=IF(B{i}=\"\",\"\",MAX(0,C{i}-B{i}))")
        ws.cell(row=i, column=8, value=f"=IF(OR(B{i}=\"\",B{i}=0),\"\",C{i}/B{i})")
        ws.cell(row=i, column=9, value=x["transactions"])
        ws.cell(row=i, column=10, value=f"BUD:{x['group']}")
    last = first + len(rows) - 1
    tot = last + 1
    ws.cell(row=tot, column=1, value="Total").font = B
    for col in "BCDEFGI":
        ci = ord(col) - 64
        ws.cell(row=tot, column=ci, value=f"=SUM({col}{first}:{col}{last})").font = B
    ws.cell(row=tot, column=8, value=f"=IF(B{tot}=0,\"\",C{tot}/B{tot})").font = B
    ws.cell(row=tot + 1, column=1, value="Ledger population total (EV-L001)")
    from app.tools.context import scoped_transactions
    ledger_total = round(sum(t["amount"] for t in scoped_transactions(conn, scope)), 2)  # independent of the grouping above
    ws.cell(row=tot + 1, column=3, value=ledger_total)
    ws.cell(row=tot + 1, column=4, value=f"=IF(ROUND(C{tot}-C{tot + 1},2)=0,\"✓ agrees\",\"✗ difference\")")
    r = tot + 3
    ws.cell(row=r, column=1, value="Individual allocations").font = Font(bold=True, size=12, color=navy)
    header(ws, r + 1, ["Employee", "Allocation", "Submitted", "Approved", "Reimbursed", "Remaining", "Over budget", "Utilization", "Transactions", "Source"])
    erows = reconcile_budget(conn, scope, group_by="employee")["rows"]
    f2 = r + 2
    for i, x in enumerate(erows, f2):
        ws.cell(row=i, column=1, value=f"{x['group']} {x['employee_name']}")
        ws.cell(row=i, column=2, value=x.get("approved_budget"))
        ws.cell(row=i, column=3, value=x["total_submitted"])
        ws.cell(row=i, column=4, value=x["total_approved"])
        ws.cell(row=i, column=5, value=x["total_reimbursed"])
        ws.cell(row=i, column=6, value=f"=IF(B{i}=\"\",\"\",B{i}-C{i})")
        ws.cell(row=i, column=7, value=f"=IF(B{i}=\"\",\"\",MAX(0,C{i}-B{i}))")
        ws.cell(row=i, column=8, value=f"=IF(OR(B{i}=\"\",B{i}=0),\"\",C{i}/B{i})")
        ws.cell(row=i, column=9, value=x["transactions"])
        ws.cell(row=i, column=10, value=f"BUD:{x['budget_id']}" if x.get("budget_id") else "")
    l2 = f2 + len(erows) - 1
    for row in ws.iter_rows(min_row=first, max_row=l2, min_col=2, max_col=7):
        for cell in row:
            cell.number_format = money
    for rr in list(range(first, tot + 1)) + list(range(f2, l2 + 1)):
        ws.cell(row=rr, column=8).number_format = "0.0%"
    ws.cell(row=tot + 1, column=3).number_format = money
    widths(ws, [28, 18, 14, 14, 14, 14, 14, 12, 13, 16])
    ws.freeze_panes = "B6"

    # ---- 3. Testing grid
    ws = wb.create_sheet("Testing")
    tests = _latest_tests(conn, eid)
    grid = testing_grid(conn, eid, findings)
    title(ws, "Attribute testing grid", f"{ref('TES')}. Population: {len(grid)} transactions, 100% tested (no sampling). Tickmarks are derived from the stored test results.")
    attr_headers = [h for _, h, _ in GRID_TESTS]
    cols = ["Transaction", "Date", "Employee", "Category", "Merchant", "Amount"] + attr_headers + ["Finding(s)", "Exception detail", "Ledger ref"]
    header(ws, 5, cols)
    ws.row_dimensions[5].height = 42
    fills = {"✗": PatternFill("solid", fgColor="FDE2E1"), "⚠": PatternFill("solid", fgColor="FEF0C7"), "C": PatternFill("solid", fgColor="E0EAFF"),
             "n/t": PatternFill("solid", fgColor=grey)}
    for i, g in enumerate(grid, 6):
        vals = [g["transaction_id"], g["date"], g["employee"], g["category"], g["merchant"], g["amount"]] + [g["marks"][h] for h in attr_headers] + \
            [g["findings"], g["notes"], g["ledger_ref"]]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = box
            if 7 <= j < 7 + len(attr_headers):
                cell.alignment = Alignment(horizontal="center", vertical="top")
                if v in fills:
                    cell.fill = fills[v]
            else:
                cell.alignment = wrap
        ws.cell(row=i, column=6).number_format = money
    end = 5 + len(grid)
    ws.cell(row=end + 1, column=5, value="Exceptions (✗ or ⚠)").font = B
    ws.cell(row=end + 1, column=6, value=f"=SUM(F6:F{end})").number_format = money
    ws.cell(row=end + 2, column=5, value="Test run").font = B
    for k, (tt, h, desc) in enumerate(GRID_TESTS):
        ci = 7 + k
        col = get_column_letter(ci)
        cell = ws.cell(row=end + 1, column=ci, value=f'=COUNTIF({col}6:{col}{end},"✗")+COUNTIF({col}6:{col}{end},"⚠")')
        cell.font, cell.alignment = B, Alignment(horizontal="center")
        ws.cell(row=end + 2, column=ci, value=(tests.get(tt) or {}).get("test_run_id", "not run")).alignment = Alignment(horizontal="center")
        ws.cell(row=5, column=ci).comment = Comment(f"{desc}. Test: {tt}.", "AuditPilot")
    ws.cell(row=end + 1, column=5).alignment = ws.cell(row=end + 2, column=5).alignment = Alignment(horizontal="right")
    ws.cell(row=end + 1, column=6).value = None
    ws.cell(row=end + 4, column=1, value="Attribute definitions").font = B
    for k, (tt, h, desc) in enumerate(GRID_TESTS, end + 5):
        ws.cell(row=k, column=1, value=h)
        ws.cell(row=k, column=3, value=desc)
    widths(ws, [12, 11, 22, 18, 22, 11] + [11] * len(attr_headers) + [38, 60, 16])
    ws.freeze_panes = "B6"
    ws.auto_filter.ref = f"A5:{get_column_letter(len(cols))}{end}"

    # ---- 4. Findings
    ws = wb.create_sheet("Findings")
    title(ws, "Exceptions and findings", f"{ref('FIN')}. Classification and risk proposed by the agent; review decision by the auditor.")
    cols = ["Finding", "Transaction(s)", "Title", "Classification", "Risk", "Amount", "Support", "Auditor review", "Explanation", "Next step", "Evidence"]
    header(ws, 5, cols)
    for i, f in enumerate(findings, 6):
        ev = "; ".join(_ref_text(x) if isinstance(x, dict) else str(x) for x in (f.get("evidence_refs") or []))
        vals = [f["finding_id"], ", ".join(f.get("transaction_ids") or []), f.get("title"), CLASS_LABEL.get(f["classification"], f["classification"]),
                f.get("severity"), f.get("amount"), f.get("support_status"), f.get("review_status"), f.get("explanation"), f.get("recommended_next_step"), ev]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border, cell.alignment = box, wrap
        ws.cell(row=i, column=6).number_format = money
    end = 5 + len(findings)
    ws.cell(row=end + 1, column=5, value="Total").font = B
    ws.cell(row=end + 1, column=6, value=f"=SUM(F6:F{end})").number_format = money
    widths(ws, [9, 16, 34, 18, 9, 12, 12, 13, 60, 36, 44])
    ws.freeze_panes = "B6"

    # ---- 5. Document requests (PBC)
    ws = wb.create_sheet("Doc requests")
    reqs = document_requests(conn, eid, findings)
    title(ws, "Document request list (PBC)", f"{ref('DOC')}. Evidence requested from the department during fieldwork.")
    header(ws, 5, ["Request", "Transaction(s)", "Document requested", "Raised by", "Raised", "Status", "Resolution"])
    for i, x in enumerate(reqs, 6):
        for j, k in enumerate(["id", "transactions", "requested", "raised_by", "raised_at", "status", "resolution"], 1):
            cell = ws.cell(row=i, column=j, value=x[k])
            cell.border, cell.alignment = box, wrap
            if k == "status":
                cell.fill = PatternFill("solid", fgColor="D1FADF" if x[k] == "Received" else "FEF0C7" if x[k] == "Open" else grey)
    if not reqs:
        ws.cell(row=6, column=1, value="No documents were requested.")
    widths(ws, [16, 16, 60, 20, 12, 22, 50])

    # ---- 6. Workpaper narrative
    ws = wb.create_sheet("Workpaper")
    title(ws, "Workpaper narrative (sections A–M)", f"{ref('WP')}. One row per statement. Origin shows who wrote it; support shows whether the backend verified its sources.")
    header(ws, 5, ["Section", "Statement", "Text", "Origin", "Support", "Sources", "Section accepted by"])
    i = 6
    for s in content.get("sections", []):
        for stt in s.get("statements", []):
            origin = "AI (agent)" if stt.get("ai_generated") else ("Auditor" if stt.get("origin") == "auditor" else "System (computed)")
            if stt.get("edited"):
                origin += ", edited by auditor"
            src = "; ".join(_ref_text(x) for x in stt.get("refs") or [])
            if stt.get("resolution"):
                src += f" | Resolved by {stt['resolution'].get('by')}: {stt['resolution'].get('note')}"
            vals = [f"{s['letter']}. {s['title']}", stt.get("id"), stt.get("text"), origin, STATUS_LABEL.get(stt.get("status"), stt.get("status")), src,
                    s.get("accepted_by") or ("" if not s.get("accepted") else "accepted")]
            for j, v in enumerate(vals, 1):
                cell = ws.cell(row=i, column=j, value=v)
                cell.border, cell.alignment = box, wrap
            i += 1
    widths(ws, [24, 9, 80, 20, 20, 50, 18])
    ws.freeze_panes = "C6"

    # ---- 7. Review notes
    ws = wb.create_sheet("Review notes")
    title(ws, "Review notes and sign-off trail", f"{ref('REV')}. Every human decision and edit, in order.")
    header(ws, 5, ["When", "Who", "Role", "On", "Action", "Note"])
    notes = []
    for rv in db.rows(conn.execute("SELECT * FROM human_reviews WHERE engagement_id = ? ORDER BY created_at", (eid,))):
        notes.append((rv["created_at"], rv["reviewer"], rv["role"], rv["finding_id"], f"Finding {rv['decision']}", rv.get("feedback") or ""))
    for f in findings:
        ra = f.get("agent_reassessment")
        if isinstance(ra, dict):
            notes.append((f.get("updated_at") or "", "AuditPilot agent", "agent", f["finding_id"], f"Reassessment: {ra.get('agent_assessment')}",
                          ra.get("explanation_of_previous_error") or ra.get("summary") or ""))
    for rv in c["revs"]:
        if rv["actor"] == "agent" and rv["action"] == "generated":
            continue
        after = rv.get("after")
        note = after.get("note") if isinstance(after, dict) else (after if isinstance(after, str) else "")
        notes.append((rv["created_at"], rv["actor"], rv.get("actor_role") or "", rv.get("statement_id") or rv.get("section_key") or "", rv["action"].replace("_", " "), note or ""))
    if w.get("preparer_signed_at"):
        notes.append((w["preparer_signed_at"], w["preparer"], "auditor", w["workpaper_id"], "Signed as preparer", "Attestation confirmed" if w.get("attestation") else ""))
    if w.get("reviewer_signed_at"):
        notes.append((w["reviewer_signed_at"], w["reviewer"], "audit_manager", w["workpaper_id"], "Approved and locked", w.get("reviewer_comments") or ""))
    notes.sort(key=lambda x: str(x[0]))
    for i, n in enumerate(notes, 6):
        for j, v in enumerate([str(n[0])[:19].replace("T", " "), *n[1:]], 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border, cell.alignment = box, wrap
    widths(ws, [19, 18, 14, 20, 26, 80])

    # ---- 8. Sources
    ws = wb.create_sheet("Sources")
    title(ws, "Evidence index", f"{ref('SRC')}. Every source cited by a statement or finding, resolved by the backend.")
    header(ws, 5, ["Reference", "Cited by", "Resolved to", "Verified"])
    seen: dict[str, dict] = {}
    for s in content.get("sections", []):
        for stt in s.get("statements", []):
            for x in stt.get("refs") or []:
                k = x.get("ref") or _ref_text(x)
                d = seen.setdefault(k, {"by": [], "text": _ref_text(x), "valid": x.get("valid", True)})
                d["by"].append(stt.get("id"))
    for f in findings:
        for x in f.get("evidence_refs") or []:
            if isinstance(x, dict):
                k = x.get("ref") or _ref_text(x)
                d = seen.setdefault(k, {"by": [], "text": _ref_text(x), "valid": x.get("valid", True)})
                d["by"].append(f["finding_id"])
    for i, (k, d) in enumerate(sorted(seen.items()), 6):
        by = sorted(set(d["by"]))
        vals = [k, ", ".join(by[:12]) + (f" (+{len(by) - 12} more)" if len(by) > 12 else ""), d["text"], "Yes" if d["valid"] else "NO"]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border, cell.alignment = box, wrap
    widths(ws, [30, 40, 60, 10])

    for sh in wb.worksheets:
        sh.sheet_view.showGridLines = False
        sh.page_setup.orientation = "landscape"
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.page_setup.fitToWidth = 1
        sh.page_setup.fitToHeight = 0
        sh.oddFooter.left.text = f"{w['workpaper_id']} · &A"
        sh.oddFooter.right.text = "Page &P of &N"
    out = config.EXPORT_DIR / f"{w['workpaper_id']}_workpaper.xlsx"
    wb.save(out)
    return out
