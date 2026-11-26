import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CaseView } from "./api";
import { Problems, SimulatedTag, TierBadge, words } from "./ui";

export function CaseList() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["cases"], queryFn: api.cases });
  const setup = useQuery({ queryKey: ["setup"], queryFn: api.setup });
  const [title, setTitle] = useState("");
  const open = (c: CaseView) => {
    qc.setQueryData(["case", c.id], c);
    qc.invalidateQueries({ queryKey: ["cases"] });
    location.hash = `/cases/${c.id}`;
  };
  const create = useMutation({ mutationFn: () => api.newCase(title), onSuccess: open });
  const clear = useMutation({ mutationFn: api.clearDemo, onSuccess: () => qc.invalidateQueries({ queryKey: ["cases"] }) });
  const fromPhoto = useMutation({ mutationFn: api.startFromPhoto, onSuccess: open });
  const load = useMutation({ mutationFn: api.loadScenario, onSuccess: open });

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <section>
        <h1 className="mb-3 text-3xl font-bold">Cases</h1>
        <Problems error={list.error} />
        {list.data?.length === 0 && <p className="card">No cases yet. Start one, or load a demo family.</p>}
        <ul className="space-y-3">
          {list.data?.map((c) => (
            <li key={c.id}>
              <a href={`#/cases/${c.id}`} className="card block hover:brightness-97">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-head text-lg font-bold">#{c.id} {c.title}</span>
                  <TierBadge tier={c.tier} name={c.tier_name} />
                </div>
                <div className="mt-1 text-sm">Stage: <b>{words(c.state)}</b></div>
                <div className="text-sm">Next: {c.next}{c.waits_for && <> · waits for <b>{c.waits_for}</b></>}</div>
              </a>
            </li>
          ))}
        </ul>
      </section>
      <aside className="space-y-4">
        <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <h2 className="text-xl font-bold">New case</h2>
          <input className="field" aria-label="Case title" placeholder="Family or case name" value={title} onChange={(e) => setTitle(e.target.value)} required />
          <button className="btn-main w-full" disabled={create.isPending}>Start case</button>
          <Problems error={create.error} />
        </form>
        <div className="card space-y-2">
          <h2 className="text-xl font-bold">Demo families</h2>
          <SimulatedTag>MADE-UP DATA</SimulatedTag>
          <button className="btn-main block w-full text-left text-sm" disabled={fromPhoto.isPending} onClick={() => fromPhoto.mutate()}>Ram Pal, from the photo</button>
          {setup.data?.scenarios.map((s) => (
            <button key={s.name} className="btn block w-full text-left text-sm" disabled={load.isPending} onClick={() => load.mutate(s.name)}>{s.title}</button>
          ))}
          <button className="mt-2 text-xs underline" disabled={clear.isPending} onClick={() => confirm("Hide all demo cases, so the demo starts clean? Nothing is deleted.") && clear.mutate()}>Clear demo cases (reset the demo)</button>
          <Problems error={load.error ?? fromPhoto.error ?? clear.error} />
        </div>
      </aside>
    </div>
  );
}
