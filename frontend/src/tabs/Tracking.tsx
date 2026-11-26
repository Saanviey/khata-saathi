import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CaseView } from "../api";
import type { TabProps } from "../CasePage";
import { Field, Problems, SimulatedTag } from "../ui";

const MARK = { ok: "✓", wrong: "✗", missing: "✗ missing", unsure: "?" } as const;

export function TrackingTab({ c, saved }: TabProps) {
  const run = useMutation({ mutationFn: (f: () => Promise<CaseView>) => f(), onSuccess: saved });
  const [who, setWho] = useState("");
  const t = c.tracking;
  if (!t) return <p className="card">Tracking starts once the application is filed.</p>;
  const busy = run.isPending;
  const heirs = c.prepare?.heirs.filter((h) => h.share) ?? [];
  return (
    <div className="space-y-4">
      <section className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2"><h2 className="text-xl font-bold">Tracking {c.prepare?.application_no}</h2><SimulatedTag>SIMULATED · 1 SECOND = 1 DAY</SimulatedTag></div>
          {t.started && <span className="font-head text-3xl font-bold text-leaf">Day {t.day}</span>}
        </div>
        {!t.started ? (
          <button className="btn-main" disabled={busy} onClick={() => run.mutate(() => api.clock(c.id, "start"))}>Start tracking</button>
        ) : (
          <>
            <ol className="space-y-2">
              {t.stages.map((s) => {
                const ran = s.started_day === null ? 0 : (s.done_day ?? t.day) - s.started_day;
                const pct = Math.min(100, (100 * ran) / Math.max(s.expected, ran || 1));
                return (
                  <li key={s.id} className={`rounded-xl border-2 p-3 ${s.late_by && !s.done_day ? "border-rust bg-blush" : "border-ink/25 bg-white"}`}>
                    <div className="flex flex-wrap justify-between gap-2 text-sm">
                      <b>{s.name} · {s.hindi}</b>
                      <span>{s.done_day !== null ? `✓ done on day ${s.done_day}` : s.started_day !== null ? `day ${ran} of a normal ${s.expected}` : `normally ${s.expected} days [TO VALIDATE]`}{s.late_by > 0 && <b className="text-rust"> · late by {s.late_by} days</b>}</span>
                    </div>
                    <div className="mt-1 h-2 rounded bg-ink/10"><div className={`h-2 rounded ${s.late_by ? "bg-rust" : "bg-grass"}`} style={{ width: `${pct}%` }} /></div>
                  </li>
                );
              })}
            </ol>
            {c.state === "IN_PROCESS" && t.day < t.total_days && (
              <div className="flex flex-wrap gap-2">
                <button className="btn-small" disabled={busy} onClick={() => run.mutate(() => api.clock(c.id, t.paused ? "resume" : "pause"))}>{t.paused ? "▶ Resume" : "❚❚ Pause"}</button>
                <button className="btn-small" disabled={busy || t.day >= t.total_days} onClick={() => run.mutate(() => api.clock(c.id, "skip"))}>Skip to the next stage</button>
              </div>
            )}
            <p className="text-xs">In real use the operator logs each stage; here a script plays the tehsil, with one delay.</p>
          </>
        )}
      </section>

      {t.letters.map((l) => (
        <section key={l.id} className="card space-y-2 border-rust">
          <h2 className="text-xl font-bold text-rust">⚠ {l.stage} is late by {l.days_late} day{l.days_late === 1 ? "" : "s"}{l.sent && " (when the letter was sent)"}</h2>
          <p className="text-sm">A follow-up letter to the tehsildar is drafted. The family decides whether it is sent.</p>
          <a className="btn-small inline-block bg-white" href={`/api/cases/${c.id}/letters/${l.id}`} target="_blank" rel="noreferrer">Read the letter (PDF)</a>
          {l.sent ? <p className="text-sm font-semibold">✓ Sent, as {l.decided_by} decided <SimulatedTag /></p> : (
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); run.mutate(() => api.sendLetter(c.id, l.id, who)); }}>
              <Field label="Who in the family says send it"><select className="field" value={who} onChange={(e) => setWho(e.target.value)} required><option value="">Choose</option>{heirs.map((h) => <option key={h.key} value={h.key}>{h.name}</option>)}</select></Field>
              <button className="btn">Send the letter</button>
            </form>
          )}
        </section>
      ))}

      {t.new_record && (
        <section className="card space-y-3">
          <h2 className="text-xl font-bold">Order passed: the new khatauni</h2>
          <p className="text-sm">Before trusting it, both readers read it and every line is checked against what was filed.</p>
          <img src={`/api/cases/${c.id}/new-record/photo?${t.new_record.photo_version}`} alt="The new khatauni" className="w-full max-w-2xl rounded-lg border-2 border-ink/25" />
          {c.state === "IN_PROCESS" && <button className="btn-main" disabled={busy} onClick={() => run.mutate(() => api.readNewRecord(c.id))}>{busy ? "Reading…" : t.new_record.check ? "Read and check again" : "Read and check it"}</button>}
          {t.new_record.check && (
            <ul className="space-y-1">
              {t.new_record.check.map((x, i) => (
                <li key={i} className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border-2 px-3 py-1 text-sm ${x.result === "ok" ? "border-grass bg-white" : x.result === "unsure" ? "border-sun bg-sun/40" : "border-rust bg-blush"}`}>
                  <span><b>{MARK[x.result]}</b> {x.what}{x.saw && x.result !== "ok" && <> · read: <b>{x.saw}</b></>}</span>
                  {x.result === "unsure" && c.state === "IN_PROCESS" && <button className="btn-small" disabled={busy} onClick={() => run.mutate(() => api.confirmLine(c.id, i))}>I checked the paper: it's right</button>}
                </li>
              ))}
            </ul>
          )}
          {["MUTATED", "VALUED", "DOSSIER_READY"].includes(c.state) && <p className="font-head text-2xl font-bold text-leaf">✓ Mutation complete: the record now names the heirs. Next: the Bank tab.</p>}
          {t.new_record.check?.some((x) => x.result === "wrong" || x.result === "missing") && c.state === "IN_PROCESS" && (
            <p className="note">This record doesn't match what was filed. Ask the tehsil to correct it.</p>
          )}
          {c.state === "IN_PROCESS" && (
            <div className="flex flex-wrap items-center gap-2 text-sm"><SimulatedTag>DEMO</SimulatedTag>
              <button className="btn-small bg-white" disabled={busy} onClick={() => run.mutate(() => api.reissue(c.id, true))}>Tehsil issues it with a clerk's mistake</button>
              <button className="btn-small bg-white" disabled={busy} onClick={() => run.mutate(() => api.reissue(c.id, false))}>Tehsil issues the correct one</button>
            </div>
          )}
        </section>
      )}
      <Problems error={run.error} />
    </div>
  );
}
