import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type CaseView } from "./api";
import { FamilyTab } from "./tabs/Family";
import { PapersTab } from "./tabs/Papers";
import { BankTab } from "./tabs/Bank";
import { TrackingTab } from "./tabs/Tracking";
import { RecordTab } from "./tabs/Record";
import { SharesTab } from "./tabs/Shares";
import { TimelineTab } from "./tabs/Timeline";
import { TriageTab } from "./tabs/Triage";
import { ValuationTab } from "./tabs/Valuation";
import { Problems, SimulatedTag, TierBadge, words } from "./ui";

export type TabProps = { c: CaseView; saved: (c: CaseView) => void; setDirty: (dirty: boolean) => void };
// The pitch's order: read, triage, then shares with the law cited.
const TABS = { Record: RecordTab, Family: FamilyTab, Triage: TriageTab, Shares: SharesTab, Papers: PapersTab, Tracking: TrackingTab, Bank: BankTab, Valuation: ValuationTab, Timeline: TimelineTab };
type TabName = keyof typeof TABS;

const STEPS = ["Read", "Triage", "Prepare", "Track", "Value + hand off"];

function firstTab(c: CaseView): TabName {
  if (!c.record) return "Record";
  if (!c.people.length) return "Family";
  if (c.tier === null) return "Triage";
  if (["FILED", "IN_PROCESS"].includes(c.state)) return "Tracking";
  if (["MUTATED", "VALUED", "DOSSIER_READY"].includes(c.state)) return "Bank";
  return c.prepare && !["DOSSIER_READY"].includes(c.state) ? "Papers" : "Shares";
}

function NextStep({ c, saved, goTo }: Omit<TabProps, "setDirty"> & { goTo: (t: TabName) => void }) {
  const mediate = useMutation({ mutationFn: (agreed: boolean) => api.mediation(c.id, agreed), onSuccess: saved });
  const tab: TabName | null = ["CREATED", "DOCS_UPLOADED", "EXTRACTED"].includes(c.state) ? "Record" : c.state === "REVIEWED" ? (c.people.length ? "Triage" : "Family") : null;
  return (
    <section className="card bg-leaf text-cream" aria-label="Next step">
      <div className="mb-3 flex flex-wrap gap-2 text-xs font-bold">
        {STEPS.map((s) => <span key={s} className={`rounded-full px-2.5 py-1 ${s === c.step.pitch_step ? "bg-sun text-ink" : "bg-white/15"}`}>{s}</span>)}
        {c.step.pitch_step === "Stop" && <span className="rounded-full bg-rust px-2.5 py-1">Stop</span>}
      </div>
      <div className="text-xs font-bold tracking-wide uppercase opacity-80">Case manager · next step</div>
      <div className="font-head text-2xl font-bold">{c.step.action}</div>
      <div className="mt-1 text-sm">
        {c.step.tool && <>Tool: <b>{c.step.tool}</b> · </>}
        {c.step.waits_for ? <>Waits for: <b>{c.step.waits_for}</b></> : "Needs nobody's permission"}
        {c.step.arrives && <> · <span className="tag border-dashed bg-white text-rust">NOT BUILT YET: {c.step.arrives}</span></>}
      </div>
      {tab && <button className="btn mt-3" onClick={() => goTo(tab)}>Go there</button>}
      {c.state === "REFERRED_MEDIATION" && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-sm">How did mediation end?</span>
          <button className="btn-small" disabled={mediate.isPending} onClick={() => mediate.mutate(true)}>Agreed → Tier 2</button>
          <button className="btn-small" disabled={mediate.isPending} onClick={() => mediate.mutate(false)}>Not agreed → Tier 4</button>
        </div>
      )}
      {c.blocked_by.length > 0 && !tab && c.state !== "REFERRED_MEDIATION" && !c.finished && (
        <details className="mt-3 text-sm"><summary className="cursor-pointer">Why it can't move on yet</summary>
          <ul className="mt-1 list-disc pl-5">{c.blocked_by.map((b) => <li key={b}>{b}</li>)}</ul>
        </details>
      )}
      <Problems error={mediate.error} />
    </section>
  );
}

export function CasePage({ id }: { id: number }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["case", id], queryFn: () => api.case(id),
    refetchInterval: (query) => {
      const s = query.state.data;
      if (s?.state === "IN_PROCESS" && s.tracking?.started && !s.tracking.paused && s.tracking.day < s.tracking.total_days) return 1000; // the clock is running
      return ["CONSENT_PENDING", "SETTLEMENT_CONSENT"].includes(s?.state ?? "") ? 3000 : false; // heirs answer on their phones
    },
  });
  const [chosen, setChosen] = useState<TabName | null>(null);
  const dirty = useRef(false);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty.current) e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, []);
  if (q.isPending) return <p>Loading…</p>;
  if (q.error) return <><Problems error={q.error} /><a className="btn mt-4 inline-block" href="#">All cases</a></>;
  const c = q.data;
  const tab = chosen ?? firstTab(c);
  const Tab = TABS[tab];
  const goTo = (t: TabName) => {
    if (t !== tab && dirty.current && !confirm("You have unsaved changes here. Leave without saving?")) return;
    dirty.current = false;
    setChosen(t);
  };
  const saved = (next: CaseView) => {
    dirty.current = false;
    if (firstTab(next) !== firstTab(c)) setChosen(null); // a step is finished: move on to the next one
    qc.setQueryData(["case", id], next);
    qc.invalidateQueries({ queryKey: ["cases"] });
  };
  return (
    <div className="space-y-4">
      <div>
        <a href="#" className="text-sm underline">← All cases</a>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <h1 className="text-3xl font-bold">{c.title}</h1>
          <TierBadge tier={c.tier} name={c.tier_name} />
          <span className="tag bg-white">{words(c.state)}</span>
          {c.demo && <SimulatedTag>MADE-UP DATA</SimulatedTag>}
        </div>
        {c.story && <p className="mt-1">{c.story}</p>}
      </div>
      <NextStep c={c} saved={saved} goTo={goTo} />
      <nav className="flex gap-2 overflow-x-auto pb-1" role="tablist" aria-label="Case">
        {(Object.keys(TABS) as TabName[]).map((t) => (
          <button key={t} role="tab" aria-selected={t === tab} onClick={() => goTo(t)} className={`btn shrink-0 ${t === tab ? "bg-leaf text-cream" : "bg-white"}`}>{t}</button>
        ))}
      </nav>
      <Tab key={tab} c={c} saved={saved} setDirty={(d) => { dirty.current = d; }} />
    </div>
  );
}
