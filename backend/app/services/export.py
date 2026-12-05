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
