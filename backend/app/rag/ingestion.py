"""Text extraction and section-aware chunking for policy documents."""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf
from docx import Document

HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\s+([A-Z][A-Za-z&,'()/\- ]{2,80})$")
HEADER_FIELDS = {
    "doc_id": re.compile(r"Document ID:\s*([A-Z]{2,5}-[A-Z0-9]{2,8})"),
    "version": re.compile(r"Version:\s*([0-9]+(?:\.[0-9]+)*)"),
    "effective": re.compile(r"Effective date:\s*(\d{4}-\d{2}-\d{2})"),
    "owner": re.compile(r"Owner:\s*([^\n]+)"),
}


def extract_pages(path: Path) -> list[str]:
    """Return the text of each page (DOCX and TXT count as a single page)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with pymupdf.open(path) as doc:
            return [p.get_text() for p in doc]
    if suffix == ".docx":
        d = Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for r in t.rows:
                parts.append(" | ".join(c.text for c in r.cells))
        return ["\n".join(parts)]
    if suffix == ".txt":
        return [path.read_text(errors="replace")]
    raise ValueError(f"Unsupported document type for text extraction: {suffix}")


def parse_policy_header(text: str) -> dict:
    out = {}
    for k, rx in HEADER_FIELDS.items():
        m = rx.search(text)
        out[k] = m.group(1).strip() if m else None
    first = text.strip().splitlines()[0] if text.strip() else ""
    out["title"] = first.split("|")[-1].strip() if "|" in first else first.strip()[:120]
    return out


def chunk_policy(pages: list[str]) -> list[dict]:
    """Split a policy into one chunk per numbered section, keeping the page it starts on."""
    chunks: list[dict] = []
    current = None
    for pno, text in enumerate(pages, start=1):
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("Document ID:") or "Page " in line and " of " in line and "Fictional" in line:
                continue
            if "|" in line and pno and line.endswith(("Policy", "Guidelines", "Requirements")):
                continue
            m = HEADING.match(line)
            if m:
                if current:
                    chunks.append(current)
                current = {"section": m.group(1), "section_title": m.group(2).strip(), "page": pno, "text": ""}
            elif current is not None:
                current["text"] += (" " if current["text"] else "") + line
    if current:
        chunks.append(current)
    if not chunks:  # unstructured document: one chunk per page
        chunks = [{"section": str(i), "section_title": f"Page {i}", "page": i, "text": " ".join(t.split())}
                  for i, t in enumerate(pages, start=1) if t.strip()]
    return [c for c in chunks if c["text"].strip()]
