import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, Briefcase, ClipboardCheck, Settings, ShieldCheck, UserCheck } from "lucide-react";
import { Role, setSession } from "../lib/api";
import { Button, cx, inputCls } from "../components/ui";

const PERSONAS: { role: Role; name: string; title: string; icon: any; can: string }[] = [
  { role: "auditor", name: "Jordan Ellis", title: "Auditor", icon: ClipboardCheck, can: "Runs the AI audit, answers agent questions, reviews findings, edits and signs the workpaper as preparer." },
  { role: "audit_manager", name: "Priya Natarajan", title: "Audit Manager", icon: UserCheck, can: "Reviews findings, approves or returns signed workpapers. Approval locks the workpaper." },
  { role: "finance_manager", name: "Dana Whitaker", title: "Finance Manager", icon: Briefcase, can: "Uploads supporting documents, corrects extracted fields and adds management responses." },
  { role: "administrator", name: "Riley Santos", title: "Administrator", icon: Settings, can: "Manages policy documents and structured policy rules, and resets the demo data." },
];

export default function Login() {
  const nav = useNavigate();
  const loc = useLocation() as any;
  const [role, setRole] = useState<Role>("auditor");
  const p = PERSONAS.find((x) => x.role === role)!;
  const [name, setName] = useState(p.name);

  const go = () => { setSession({ name: name.trim() || p.name, role }); nav(loc.state?.from || "/", { replace: true }); };

  return (
    <div className="min-h-full grid lg:grid-cols-[1fr_520px] bg-canvas">
      <div className="hidden lg:flex flex-col justify-between bg-ink text-white p-12">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-lg bg-white grid place-items-center"><ShieldCheck className="h-5 w-5 text-ink" /></div>
          <span className="text-lg font-semibold">AuditPilot AI</span>
        </div>
        <div className="max-w-lg">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight">The agent performs the audit procedures. Then it drafts the workpaper. You decide.</h1>
          <p className="mt-4 text-slate-300 leading-relaxed">Claude plans the audit, retrieves policy, runs deterministic tests, gathers evidence and drafts a cited workpaper.
            It stops to ask when evidence is missing or policies conflict, and nothing is final until an auditor signs and a manager approves.</p>
          <ol className="mt-8 grid grid-cols-2 gap-3 text-sm">
            {["Plan & approve scope", "Retrieve policy (RAG)", "Run audit tests in code", "Gather & validate evidence", "Record findings for review", "Draft cited workpaper", "Auditor signs", "Manager approves & locks"].map((s, i) => (
              <li key={s} className="flex items-center gap-2 text-slate-200"><span className="h-5 w-5 rounded-full bg-white/10 text-[11px] grid place-items-center">{i + 1}</span>{s}</li>
            ))}
          </ol>
        </div>
        <p className="text-xs text-slate-400">Prototype for DS 5320 · All people, departments and transactions are fictional.</p>
      </div>

      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <div className="lg:hidden flex items-center gap-2 mb-6"><ShieldCheck className="h-6 w-6" /><span className="font-semibold text-lg">AuditPilot AI</span></div>
          <h2 className="text-xl font-semibold">Sign in to the demo</h2>
          <p className="text-sm text-ink-3 mt-1">Pick a demo role. This is a role switcher for the prototype, not real authentication.</p>
          <div className="mt-5 space-y-2" role="radiogroup">
            {PERSONAS.map((x) => (
              <button key={x.role} role="radio" aria-checked={role === x.role} onClick={() => { setRole(x.role); setName(x.name); }}
                className={cx("w-full text-left rounded-lg border p-3 flex gap-3 transition bg-white",
                  role === x.role ? "border-ink ring-1 ring-ink" : "border-line hover:border-ink-3/40")}>
                <x.icon className="h-5 w-5 mt-0.5 text-ink-2 shrink-0" />
                <div className="min-w-0">
                  <div className="text-sm font-medium">{x.title} <span className="text-ink-3 font-normal">· {x.name}</span></div>
                  <div className="text-xs text-ink-3 mt-0.5 leading-relaxed">{x.can}</div>
                </div>
              </button>
            ))}
          </div>
          <label className="block mt-4">
            <span className="text-xs font-medium text-ink-2">Display name (used in sign-offs and the audit log)</span>
            <input className={cx(inputCls, "mt-1")} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} />
          </label>
          <Button variant="primary" className="w-full mt-5 h-10" onClick={go}>Continue as {p.title} <ArrowRight className="h-4 w-4" /></Button>
        </div>
      </div>
    </div>
  );
}
