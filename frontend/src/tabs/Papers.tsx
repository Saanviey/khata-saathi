import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CaseView, type Problem } from "../api";
import type { TabProps } from "../CasePage";
import { Field, Problems, SimulatedTag, words } from "../ui";

const KIND_NAMES: Record<string, string> = {
  death_cert: "Death certificate", family_register: "Family register", aadhaar: "Aadhaar (last 4 digits only)", dues_receipt: "Land revenue receipt",
};

function AddPaper({ c, saved }: TabProps) {
  const [kind, setKind] = useState("death_cert");
  const [f, setF] = useState<Record<string, string>>({});
  const add = useMutation({
    mutationFn: () => {
      const data: Record<string, unknown> =
        kind === "family_register" ? { members: (f.members ?? "").split("\n").filter(Boolean).map((l) => { const [name, relation] = l.split(",").map((x) => x.trim()); return { name, relation: relation ?? "" }; }) } : f;
      return api.addPaper(c.id, kind, data);
    },
    onSuccess: (n) => { setF({}); saved(n); },
  });
  const input = (k: string, label: string, type = "text") => (
    <Field key={k} label={label}><input className="field" type={type} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} required /></Field>
  );
  return (
    <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <h3 className="text-lg font-bold">Add a paper</h3>
      <Field label="Paper"><select className="field" value={kind} onChange={(e) => { setKind(e.target.value); setF({}); }}>{Object.entries(KIND_NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
      <div className="grid gap-3 sm:grid-cols-3">
        {kind === "death_cert" && [input("name", "Name on it"), input("father_name", "Father's name on it"), input("date_of_death", "Date of death", "date")]}
        {kind === "dues_receipt" && [input("receipt_no", "Receipt number"), input("paid_on", "Paid on", "date")]}
        {kind === "aadhaar" && [
          <Field key="p" label="Whose"><select className="field" value={f.person_key ?? ""} onChange={(e) => setF({ ...f, person_key: e.target.value })} required><option value="">Choose</option>{c.people.map((p) => <option key={p.key} value={p.key}>{p.name_hi}</option>)}</select></Field>,
          input("name", "Name on the card"), input("last4", "Last 4 digits"),
        ]}
      </div>
      {kind === "family_register" && <Field label="One person a line: name, relation (wife, son, daughter…)"><textarea className="field" rows={5} value={f.members ?? ""} onChange={(e) => setF({ ...f, members: e.target.value })} required /></Field>}
      <button className="btn">Add paper</button>
      <Problems error={add.error} />
    </form>
  );
}


function ProblemCard({ c, p, saved }: { c: CaseView; p: Problem; saved: TabProps["saved"] }) {
  const fix = useMutation({ mutationFn: () => api.markFixed(c.id, p.id), onSuccess: saved });
  const done = p.status === "fixed";
  return (
    <div className={`rounded-xl border-2 p-3 ${done ? "border-ink/25 bg-white" : "border-ink bg-sun"}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <b>{words(p.type === "missing_paper" ? "missing paper" : p.type)}</b>
        <span className="text-xs">{done ? "✓ fixed" : p.note}</span>
      </div>
      {p.a && <p className="text-sm">{paper(p.papers[0])}: <b>{p.a}</b>{p.b && <> · {paper(p.papers[1])}: <b>{p.b}</b></>}</p>}
      <p className="mt-1 text-sm">Fix: {p.fix}</p>
      {!done && (
        <div className="mt-2 flex flex-wrap gap-2">
          {p.fix_type === "affidavit" && <a className="btn-small bg-white" href={`/api/cases/${c.id}/problems/${p.id}/affidavit`} target="_blank" rel="noreferrer">Make affidavit (PDF)</a>}
          {p.fix_type !== "get_paper" && <button className="btn-small" disabled={fix.isPending} onClick={() => fix.mutate()}>Mark fixed</button>}
          {p.fix_type === "get_paper" && <span className="text-xs">Add the paper below, then check again.</span>}
        </div>
      )}
      <Problems error={fix.error} />
    </div>
  );
}

const paper = (k: string) => ({ death_cert: "death certificate", aadhaar: "Aadhaar", family_register: "family register", khatauni: "khatauni", application: "application", family: "family" } as Record<string, string>)[k] ?? words(k);
const ANSWERS: Record<string, string> = { approved: "✓ approved", informed: "✓ informed", objected: "✗ objected", pending: "waiting" };

export function PapersTab(props: TabProps) {
  const { c, saved } = props;
  const run = useMutation({ mutationFn: (f: () => Promise<CaseView>) => f(), onSuccess: saved });
  const [channel, setChannel] = useState("online");
  const [approver, setApprover] = useState("");
  const p = c.prepare;
  if (!p) return <p className="card">Papers come after triage, once the case is routine (Tier 1) or agreed.</p>;
  if (["SETTLEMENT_OPTIONS", "SETTLEMENT_DRAFT", "SETTLEMENT_CONSENT", "REGISTRATION"].includes(c.state)) return <Settlement {...props} />;
  if (["REFERRED_MEDIATION", "REFERRED_LAWYER"].includes(c.state)) return <Referral {...props} />;
  const editing = ["PREPARING", "BLOCKED_MISMATCH"].includes(c.state);
  const open = p.problems.filter((x) => x.status === "open");
  const busy = run.isPending;
  return (
    <div className="space-y-4">
      {p.application_no && (
        <div className="card bg-leaf text-cream"><div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold text-cream">Filed {p.filing_channel === "online" ? "online" : "at the tehsil"}</h2><SimulatedTag /></div>
          <p className="font-head text-3xl">{p.application_no}</p><p className="text-sm">Follow it in the Tracking tab.</p></div>
      )}
      <section className="card space-y-3">
        <h2 className="text-xl font-bold">1. Papers</h2>
        <ul className="grid gap-1 sm:grid-cols-2">{p.checklist.map((x) => <li key={x.item} className="text-sm">{x.have ? "✓" : "○"} {x.item}</li>)}</ul>
        {editing && p.demo && (
          <div className="flex flex-wrap gap-2"><SimulatedTag>DEMO</SimulatedTag>
            <button className="btn-small" disabled={busy} onClick={() => run.mutate(() => api.demoPapers(c.id))}>Load Ram Pal's papers</button>
            <button className="btn-small" disabled={busy} onClick={() => run.mutate(() => api.demoPapers(c.id, true))}>Add the family register</button>
          </div>
        )}
      </section>
      {editing && <AddPaper {...props} />}
      <section className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-bold">2. Check for mistakes</h2>
          {editing && <button className="btn-main" disabled={busy} onClick={() => run.mutate(() => api.runChecks(c.id))}>{p.checked ? "Check again" : "Check papers"}</button>}
        </div>
        <p className="text-sm">Names, father's name, missing heirs, ID names, plots and dates, across every paper.</p>
        {p.checked && !p.problems.length && <p className="font-semibold text-leaf">No mistakes found.</p>}
        {!p.checked && editing && <p className="text-sm">Not checked since the last change.</p>}
        {p.problems.map((x) => <ProblemCard key={x.id} c={c} p={x} saved={saved} />)}
      </section>
      <section className="card space-y-3">
        <h2 className="text-xl font-bold">3. Draft and the family's yes</h2>
        {c.state === "PREPARING" && (
          <button className="btn-main" disabled={busy || !p.checked || open.length > 0} onClick={() => run.mutate(() => api.askFamily(c.id))}>
            {!p.checked ? "Check the papers first" : open.length ? `${open.length} mistake${open.length > 1 ? "s" : ""} to fix first` : "Make the draft and ask the family"}
          </button>
        )}
        {p.draft && (
          <p className="text-sm"><a className="underline" href={`/api/cases/${c.id}/draft`} target="_blank" rel="noreferrer">Open the application (PDF)</a> · fingerprint <code>{p.draft.fingerprint.slice(0, 12)}</code> · fixed template, no AI wording</p>
        )}
        {p.heirs.length > 0 && p.draft && c.state !== "PREPARING" && <HeirAnswers c={c} run={run} />}
      </section>
      {c.state === "AWAITING_APPROVAL" && (
        <section className="card space-y-3">
          <h2 className="text-xl font-bold">4. Approval, then file</h2>
          {p.approved_by.length ? <p className="text-sm">Approved by <b>{p.approved_by.join(", ")}</b> for this exact draft.</p> : (
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); run.mutate(() => api.approve(c.id, approver)); }}>
              <Field label="Who in the family says yes"><select className="field" value={approver} onChange={(e) => setApprover(e.target.value)} required><option value="">Choose</option>{p.heirs.filter((h) => h.share).map((h) => <option key={h.key} value={h.key}>{h.name}</option>)}</select></Field>
              <button className="btn">Record approval</button>
            </form>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <Field label="File"><select className="field" value={channel} onChange={(e) => setChannel(e.target.value)}><option value="online">Online</option><option value="tehsil">At the tehsil</option></select></Field>
            <button className="btn-main" disabled={busy || !p.approved_by.length} onClick={() => run.mutate(() => api.file(c.id, channel))}>File application</button>
            <SimulatedTag />
          </div>
        </section>
      )}
      <Problems error={run.error} />
    </div>
  );
}

type Run = ReturnType<typeof useMutation<CaseView, Error, () => Promise<CaseView>>>;

/** Each heir gets a private link (by SIMULATED WhatsApp). The list updates by itself as they answer. */
function HeirAnswers({ c, run }: { c: CaseView; run: Run }) {
  const p = c.prepare!;
  const asking = ["CONSENT_PENDING", "SETTLEMENT_CONSENT"].includes(c.state);
  const link = (t: string) => `${location.origin}/#/h/${t}`;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2"><b className="text-sm">Each heir's answer {asking && "· updates by itself"}</b><SimulatedTag>LINKS SENT BY SIMULATED WHATSAPP</SimulatedTag></div>
      {p.heirs.map((h) => (
        <div key={h.key} className="space-y-2 rounded-xl border-2 border-ink/25 bg-white p-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span><b>{h.name}</b> {h.share ? "· has a share" : "· left out by the rule: told privately"}</span>
            <b>{ANSWERS[h.answer] ?? h.answer}</b>
          </div>
          {asking && h.answer === "pending" && h.link && (
            <div className="rounded-lg bg-grass/25 p-2">
              <div className="text-xs">WhatsApp to {h.name}: "Khata Saathi: please read and answer about Ram Pal's land. Your private link:"</div>
              <div className="flex flex-wrap items-center gap-2"><a className="underline break-all" href={link(h.link)} target="_blank" rel="noreferrer">Open {h.name}'s link</a>
                <button type="button" className="text-xs underline" onClick={() => navigator.clipboard?.writeText(link(h.link!))}>copy link</button></div>
              <details className="mt-1 text-xs"><summary className="cursor-pointer">No phone? Record their answer for them</summary>
                <div className="mt-1 flex gap-2">
                  <button className="btn-small" disabled={run.isPending} onClick={() => run.mutate(() => api.answer(c.id, h.key, h.share ? "approved" : "informed"))}>{h.share ? "They agree" : "They have been told"}</button>
                  <button className="btn-small bg-rust text-cream" disabled={run.isPending} onClick={() => confirm(`${h.name} objects? Nothing will be filed.`) && run.mutate(() => api.answer(c.id, h.key, "objected"))}>They object</button>
                </div>
              </details>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function Settlement({ c, saved }: TabProps) {
  const p = c.prepare!;
  const s = p.settlement;
  const run = useMutation({ mutationFn: (f: () => Promise<CaseView>) => f(), onSuccess: saved });
  const [option, setOption] = useState("default");
  const [plan, setPlan] = useState<Record<string, string>>({});
  const [deed, setDeed] = useState("");
  const heirs = c.people.filter((x) => c.shares?.lines.find((l) => l.key === x.key && l.share !== "0"));
  return (
    <div className="space-y-4">
      <section className="card space-y-3">
        <h2 className="text-xl font-bold">Tier 2 · Family settlement</h2>
        <p className="text-sm">The family wants a different split, or already farms separate parts. Everyone must agree, and the settlement is registered. Then it joins the routine path.</p>
        {c.state === "SETTLEMENT_OPTIONS" ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run.mutate(() => api.chooseSettlement(c.id, option, option === "plots" ? plan : null)); }}>
            {Object.entries(s.options).map(([k, v]) => (
              <label key={k} className="flex items-start gap-2"><input type="radio" name="option" checked={option === k} onChange={() => setOption(k)} /> <span>{v}</span></label>
            ))}
            {option === "plots" && c.record?.plots.map((pl) => (
              <Field key={pl.khasra_no} label={`Plot ${pl.khasra_no} (${pl.area_ha} ha) goes to`}>
                <select className="field" value={plan[pl.khasra_no] ?? ""} onChange={(e) => setPlan({ ...plan, [pl.khasra_no]: e.target.value })} required>
                  <option value="">Choose</option>{heirs.map((h) => <option key={h.key} value={h.key}>{h.name_hi}</option>)}
                </select>
              </Field>
            ))}
            <p className="note">Costs [TO VALIDATE]: stamp duty about ₹{s.costs.stamp_duty_rupees.toLocaleString("en-IN")}, registration fee about ₹{s.costs.registration_fee_rupees.toLocaleString("en-IN")}. {s.costs.stamp_duty_note}.</p>
            <button className="btn-main">Choose this</button>
          </form>
        ) : <p className="text-sm">Chosen: <b>{s.options[s.option ?? ""]}</b></p>}
        {c.state === "SETTLEMENT_DRAFT" && <button className="btn-main" disabled={run.isPending} onClick={() => run.mutate(() => api.askSettlement(c.id))}>Make the settlement draft and ask everyone</button>}
        {s.drafted && <a className="underline text-sm" href={`/api/cases/${c.id}/settlement/draft`} target="_blank" rel="noreferrer">Open the settlement draft (PDF)</a>}
        {p.asking_about === "settlement" && <HeirAnswers c={c} run={run} />}
        {c.state === "REGISTRATION" && (
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); run.mutate(() => api.register(c.id, deed)); }}>
            <Field label="Registration (deed) number from the sub-registrar"><input className="field" value={deed} onChange={(e) => setDeed(e.target.value)} required /></Field>
            <button className="btn-main">Registered: join the routine path</button><SimulatedTag />
          </form>
        )}
        <Problems error={run.error} />
      </section>
    </div>
  );
}

function Referral({ c }: TabProps) {
  const lawyer = c.state === "REFERRED_LAWYER";
  return (
    <section className="card space-y-3">
      <h2 className="text-xl font-bold">{lawyer ? "Tier 4 · Real dispute: stop, hand to a lawyer" : "Tier 3 · Disagreement: free mediation"}</h2>
      <p className="text-sm">{lawyer ? "A will, fraud, occupied land or a family the rules don't cover: only a court can decide. Nothing will be filed." : "Someone objects. Nothing will be filed. A neutral summary goes to free mediation (Lok Adalat, legal aid). If they agree, it becomes a family settlement (Tier 2); if not, it goes to a lawyer (Tier 4)."}</p>
      <a className="btn-main inline-block" href={`/api/cases/${c.id}/referral`} target="_blank" rel="noreferrer">{lawyer ? "Open the organised file (PDF)" : "Open the neutral summary (PDF)"}</a>
      <div className="text-sm"><b>Free help</b><ul className="list-disc pl-5">{c.prepare!.legal_aid.map((x) => <li key={x}>{x}</li>)}</ul></div>
      {lawyer && <p className="text-xs">Following the court case online comes in V6.</p>}
    </section>
  );
}
