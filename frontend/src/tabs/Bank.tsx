import { useMutation } from "@tanstack/react-query";
import { api, type CaseView } from "../api";
import type { TabProps } from "../CasePage";
import { Problems, rupees, SimulatedTag } from "../ui";

export function BankTab({ c, saved }: TabProps) {
  const run = useMutation({ mutationFn: (f: () => Promise<CaseView>) => f(), onSuccess: saved });
  const b = c.bank;
  if (!b) return <p className="card">The bank file comes after the mutation is complete (Tracking tab).</p>;
  const v = c.value;
  const busy = run.isPending;
  return (
    <div className="space-y-4">
      <section className="card space-y-3">
        <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold">1. Value the land</h2><SimulatedTag>MADE-UP SALES</SimulatedTag></div>
        {!v.missing.length && (
          <>
            <div className="font-head text-4xl font-bold text-leaf">{v.base_only ? <>{rupees(v.base)} <span className="text-lg">base only</span></> : `${rupees(v.low)} – ${rupees(v.high)}`}</div>
            <p>Confidence <b>{v.label}</b> · {v.base_only ? `only ${v.n} nearby sale${v.n === 1 ? "" : "s"}` : `${v.points}/10 points`} · safe loan about <b>{rupees(v.lendable_once_pledgeable)}</b> {v.pledgeable ? "(pledgeable now)" : ""}</p>
            <ul className="list-disc pl-5 text-sm">{v.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          </>
        )}
        {c.state === "MUTATED" ? <button className="btn-main" disabled={busy} onClick={() => run.mutate(() => api.saveValue(c.id))}>Save this valuation</button> : <p className="text-sm font-semibold">✓ Saved</p>}
      </section>
      <section className="card space-y-2">
        <h2 className="text-xl font-bold">2. The bank's list <span className="text-sm font-normal">[TO VALIDATE with a branch]</span></h2>
        {b.checklist.map((x) => (
          <div key={x.item} className={`rounded-lg border-2 px-3 py-1 text-sm ${x.ok ? "border-grass bg-white" : "border-rust bg-blush"}`}>
            <b>{x.ok ? "✓" : "✗"}</b> {x.item}{!x.ok && <> · missing: {x.missing.join(", ")}</>}
          </div>
        ))}
      </section>
      <section className="card space-y-3">
        <h2 className="text-xl font-bold">3. One file for the bank</h2>
        <p className="text-sm">Record summary, papers with fingerprints, timeline, value range. {b.disclaimer}</p>
        {c.state === "VALUED" && <button className="btn-main" disabled={busy || b.checklist.some((x) => !x.ok)} onClick={() => run.mutate(() => api.makeDossier(c.id))}>Make the bank file</button>}
        {b.dossier && <a className="btn inline-block bg-white" href={`/api/cases/${c.id}/dossier`} target="_blank" rel="noreferrer">Open the bank file (PDF)</a>}
        {c.state === "DOSSIER_READY" && (b.reference ? (
          <p className="font-head text-xl font-bold text-leaf">✓ Received by the bank: {b.reference} <SimulatedTag /></p>
        ) : <div className="flex items-center gap-2"><button className="btn-main" disabled={busy} onClick={() => run.mutate(() => api.sendToBank(c.id))}>Send to the bank</button><SimulatedTag /></div>)}
      </section>
      <Problems error={run.error} />
    </div>
  );
}
