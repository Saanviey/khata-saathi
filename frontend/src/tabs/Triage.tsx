import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { TabProps } from "../CasePage";
import { Problems, SimulatedTag, TierBadge, words } from "../ui";

export function TriageTab({ c, saved }: TabProps) {
  const setup = useQuery({ queryKey: ["setup"], queryFn: api.setup });
  const [answers, setAnswers] = useState<Record<string, boolean>>(c.answers);
  const preview = useMutation({ mutationFn: () => api.previewShares(c.id), onSuccess: saved });
  const submit = useMutation({ mutationFn: () => api.triage(c.id, answers), onSuccess: saved });
  if (!setup.data) return <Problems error={setup.error} />;
  const { questions, stop_check } = setup.data;
  const all = { ...questions, ...stop_check };
  const done = c.tier !== null && c.state !== "REVIEWED";
  const left = Object.keys(all).filter((k) => !(k in answers)).length;
  const why = !c.record ? "Confirm the land record first." : !c.people.length ? "Add the family first." : null;
  if (why) return <p className="card">{why}</p>;

  const ask = (k: string, text: string, n?: number) => (
    <fieldset key={k} className="rounded-xl border-2 border-ink/30 p-3" disabled={done}>
      <legend className="px-1 font-semibold">{n && `${n}. `}{text}</legend>
      <div className="flex gap-2">
        {[["No", false], ["Yes", true]].map(([label, v]) => (
          <label key={String(v)} className={`btn ${answers[k] === v ? (v ? "bg-rust text-cream" : "bg-leaf text-cream") : "bg-white"}`}>
            <input type="radio" className="sr-only" name={k} checked={answers[k] === v} onChange={() => setAnswers({ ...answers, [k]: v as boolean })} />{label as string}
          </label>
        ))}
      </div>
      {k === "objection" && c.shares?.status === "ok" && <p className="mt-2 text-sm">Default split: {c.shares.lines.map((l) => `${l.name_hi} ${l.share}`).join(" · ")}</p>}
    </fieldset>
  );

  return (
    <div className="space-y-4">
      {done && <div className="card"><TierBadge tier={c.tier} name={c.tier_name} /><p className="mt-2">{Object.entries(c.answers).filter(([, v]) => v).map(([k]) => words(k)).join(", ") || "All answers no."}</p>{c.triage_flags.map((f) => <p key={f} className="note mt-2">{words(f)}</p>)}</div>}
      {!done && c.shares === null && (
        <div className="card"><p className="mb-3">First show the family how the default rule would split the land, so they know what they would be objecting to.</p>
          <button className="btn-main" disabled={preview.isPending} onClick={() => preview.mutate()}>Preview shares</button><Problems error={preview.error} /></div>
      )}
      {c.shares && c.shares.status !== "ok" && <div className="note"><b>{c.shares.status === "incomplete" ? "Some facts are missing" : "Shares need a lawyer"}</b>{c.shares.problems.map((p) => <div key={p}>{p}</div>)}</div>}
      {c.shares && (
        <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
          <h2 className="text-xl font-bold">Five questions</h2>
          {!done && c.demo && <p className="text-sm"><SimulatedTag>DEMO HINT</SimulatedTag> {c.hint_yes.length ? `answer yes to: ${c.hint_yes.map((k) => all[k]).join(" ")}` : "answer no to everything"}</p>}
          {Object.entries(questions).map(([k, t], i) => ask(k, t, i + 1))}
          <h2 className="pt-2 text-xl font-bold">Stop-check</h2>
          {Object.entries(stop_check).map(([k, t]) => ask(k, t))}
          {!done && <button className="btn-main" disabled={submit.isPending || left > 0 || c.shares.status === "incomplete"}>{left ? `${left} left to answer` : "Submit"}</button>}
          <Problems error={submit.error} />
        </form>
      )}
    </div>
  );
}
