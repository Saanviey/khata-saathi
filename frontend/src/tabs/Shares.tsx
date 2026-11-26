import type { TabProps } from "../CasePage";
import { words } from "../ui";

export function SharesTab({ c }: TabProps) {
  const s = c.shares;
  if (!s) return <p className="card">Preview the shares in the Triage tab first.</p>;
  return (
    <div className="space-y-4">
      {s.status !== "ok" && <div className="note"><b>{s.status === "incomplete" ? "Some facts are missing" : "This family's shares need a lawyer"}</b>{s.problems.map((p) => <div key={p}>{p}</div>)}</div>}
      {s.lines.map((l) => (
        <article key={l.key} className="card flex flex-wrap gap-4">
          <div className="w-20 shrink-0 text-center"><div className="font-head text-4xl font-bold text-leaf">{l.share}</div></div>
          <div className="min-w-0 flex-1 basis-60">
            <h3 className="text-lg font-bold">{l.name_hi}{l.name_en && ` · ${l.name_en}`} <span className="font-body text-sm font-normal text-ink">{words(l.relation)}{l.lives_in && `, lives in ${l.lives_in}`}</span></h3>
            <div className="mt-1 h-2 rounded bg-ink/10"><div className="h-2 rounded bg-grass" style={{ width: `${l.percent}%` }} /></div>
            <p className="mt-2 text-sm font-semibold">{l.label}</p>
            <p className="text-sm">{l.reason}</p>
            {l.flags.includes("may_end_s109") && <p className="note mt-2">May pass to another heir on death, marriage or remarriage (s.109).</p>}
            {l.must_inform && <p className="note mt-2">Left out by the rule: must be told why, privately.</p>}
          </div>
        </article>
      ))}
      <p className="note">Illustrative. {s.disclaimer} {!s.lawyer_checked && "Not yet checked by a lawyer."} Rules {s.rule_version}. Every heir is told privately about free legal aid.</p>
    </div>
  );
}
