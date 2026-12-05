import React from "react";

/** Renders the light markdown Claude tends to write (**bold**, `code`, "- " bullets, "#" headings) as plain React elements.
 *  No HTML is ever injected: text is split into tokens and rendered as React text nodes. */
function inline(text: string, key: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m: RegExpExecArray | null, i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    out.push(t.startsWith("**") ? <strong key={`${key}-${i++}`} className="font-semibold">{t.slice(2, -2)}</strong>
      : <code key={`${key}-${i++}`} className="font-mono text-[0.92em] bg-canvas rounded px-1">{t.slice(1, -1)}</code>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Md({ text, className }: { text?: string | null; className?: string }) {
  if (!text) return null;
  const lines = text.replace(/\r/g, "").split("\n");
  const blocks: React.ReactNode[] = [];
  let list: string[] = [];
  const flush = (k: number) => {
    if (list.length) blocks.push(<ul key={`ul${k}`} className="list-disc ml-5 space-y-0.5">{list.map((l, j) => <li key={j}>{inline(l, `l${k}-${j}`)}</li>)}</ul>);
    list = [];
  };
  lines.forEach((raw, k) => {
    const line = raw.trimEnd();
    const b = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (b) { list.push(b[1]); return; }
    flush(k);
    if (!line.trim()) { blocks.push(<div key={`sp${k}`} className="h-1.5" />); return; }
    const h = line.match(/^#{1,4}\s+(.*)$/);
    blocks.push(h ? <div key={k} className="font-semibold mt-1">{inline(h[1], `h${k}`)}</div> : <div key={k}>{inline(line, `p${k}`)}</div>);
  });
  flush(lines.length);
  return <div className={className}>{blocks}</div>;
}
