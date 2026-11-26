import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Holder, type Person } from "../api";
import type { TabProps } from "../CasePage";
import { Field, Problems, words } from "../ui";

const NEW: Person = {
  key: "", name_hi: "", name_en: null, relation: "son", alive: true, predeceased: null, married: null,
  remarried: false, of: null, phone: null, lives_in: null,
};
const THROUGH = ["grandson", "granddaughter", "great_grandchild", "sons_widow", "daughters_son", "daughters_daughter", "brothers_son", "brothers_daughter", "sisters_son", "sisters_daughter"];
const yesNo = (v: boolean | null) => (v === null ? "" : v ? "yes" : "no");
const toBool = (v: string) => (v === "" ? null : v === "yes");

export function Tree({ holder, people }: { holder: Holder | null; people: Person[] }) {
  const rows = [["Parents", ["mother", "father"]], ["Widow", ["wife"]], ["Children", ["son", "daughter"]], ["Brothers and sisters", ["brother", "sister"]], ["Through others", THROUGH]] as const;
  const card = (p: Person) => (
    <div key={p.key} className={`rounded-xl border-2 border-ink px-3 py-2 text-sm ${p.alive ? "bg-sun" : "bg-ink text-cream"}`}>
      <b>{p.name_hi}</b>{p.name_en && <span> · {p.name_en}</span>}
      <div className="text-xs">{words(p.relation)}{p.of && ` of ${people.find((x) => x.key === p.of)?.name_en ?? p.of}`}{p.married === true && " · married"}{p.married === false && " · unmarried"}{p.remarried && " · remarried"}{!p.alive && " · died"}{p.lives_in && ` · in ${p.lives_in}`}</div>
    </div>
  );
  return (
    <div className="card space-y-3" aria-label="Family tree">
      {holder && <div className="inline-block rounded-xl border-2 border-ink bg-ink px-3 py-2 text-cream"><b>{holder.name_hi}</b><div className="text-xs">landholder{holder.died_on && ` · died ${holder.died_on}`}</div></div>}
      {rows.map(([label, rel]) => {
        const here = people.filter((p) => (rel as readonly string[]).includes(p.relation));
        return here.length > 0 && <div key={label}><div className="lbl">{label}</div><div className="flex flex-wrap gap-2">{here.map(card)}</div></div>;
      })}
    </div>
  );
}

export function FamilyTab({ c, saved, setDirty }: TabProps) {
  const setup = useQuery({ queryKey: ["setup"], queryFn: api.setup });
  const [holder, setHolder] = useState<Holder>(c.holder ?? { name_hi: c.record?.owners[0].name ?? "", gender: null, owner_index: 0, died_on: null });
  const [people, setPeople] = useState<Person[]>(c.people);
  const save = useMutation({ mutationFn: () => api.saveFamily(c.id, holder, people), onSuccess: saved });
  const fill = useMutation({ mutationFn: () => api.demoFamily(c.id), onSuccess: saved });
  const open = c.state === "REVIEWED";
  const changed = JSON.stringify([holder, people]) !== JSON.stringify([c.holder, c.people]);
  useEffect(() => setDirty(open && changed && people.length > 0), [open, changed, people.length]);
  if (!open) return c.people.length ? <Tree holder={c.holder} people={c.people} /> : <p className="card">Confirm the land record first.</p>;

  const set = (i: number, change: Partial<Person>) => setPeople(people.map((p, j) => (j === i ? { ...p, ...change } : p)));
  const add = () => {
    let n = people.length + 1;
    while (people.some((p) => p.key === `p${n}`)) n++;
    setPeople([...people, { ...NEW, key: `p${n}` }]);
  };
  const remove = (i: number) => {
    const gone = people[i].key;
    setPeople(people.filter((_, j) => j !== i).map((p) => (p.of === gone ? { ...p, of: null } : p)));
  };
  return (
    <div className="space-y-4">
      {c.can_fill_family && c.people.length === 0 && (
        <div className="card"><button className="btn" disabled={fill.isPending} onClick={() => fill.mutate()}>Fill in the demo family</button><Problems error={fill.error} /></div>
      )}
      <Tree holder={holder} people={people} />
      <form className="card space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <h2 className="text-xl font-bold">Who was the landholder?</h2>
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Which owner died"><select className="field" value={holder.owner_index} onChange={(e) => { const i = Number(e.target.value); setHolder({ ...holder, owner_index: i, name_hi: c.record!.owners[i].name }); }}>{c.record?.owners.map((o, i) => <option key={i} value={i}>{o.name}</option>)}</select></Field>
          <Field label="Name"><input className="field" value={holder.name_hi} onChange={(e) => setHolder({ ...holder, name_hi: e.target.value })} required /></Field>
          <Field label="Gender"><select className="field" value={holder.gender ?? ""} onChange={(e) => setHolder({ ...holder, gender: (e.target.value || null) as Holder["gender"] })} required><option value="">Choose</option><option value="male">Man</option><option value="female">Woman</option></select></Field>
          <Field label="Died on"><input className="field" type="date" value={holder.died_on ?? ""} onChange={(e) => setHolder({ ...holder, died_on: e.target.value || null })} /></Field>
        </div>
        <h2 className="text-xl font-bold">Family</h2>
        {people.map((p, i) => (
          <fieldset key={p.key} className="grid gap-2 rounded-xl border-2 border-ink/30 p-3 sm:grid-cols-3 lg:grid-cols-4">
            <legend className="px-1 text-sm font-bold">Person {i + 1}</legend>
            <Field label="Name"><input className="field" value={p.name_hi} onChange={(e) => set(i, { name_hi: e.target.value })} required /></Field>
            <Field label="Relation to the landholder"><select className="field" value={p.relation} onChange={(e) => set(i, { relation: e.target.value, married: null, remarried: false, of: null })}>{setup.data?.relations.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select></Field>
            <Field label="Alive?"><select className="field" value={p.alive ? "yes" : "no"} onChange={(e) => set(i, { alive: e.target.value === "yes", predeceased: null })}><option value="yes">Yes</option><option value="no">No</option></select></Field>
            {!p.alive && <Field label="Died before the landholder?"><select className="field" value={yesNo(p.predeceased)} onChange={(e) => set(i, { predeceased: toBool(e.target.value) })}><option value="">Not known</option><option value="yes">Yes</option><option value="no">No</option></select></Field>}
            {["daughter", "sister"].includes(p.relation) && <Field label="Married?"><select className="field" value={yesNo(p.married)} onChange={(e) => set(i, { married: toBool(e.target.value) })}><option value="">Not known</option><option value="yes">Yes</option><option value="no">No</option></select></Field>}
            {["wife", "mother"].includes(p.relation) && <Field label="Remarried?"><select className="field" value={p.remarried ? "yes" : "no"} onChange={(e) => set(i, { remarried: e.target.value === "yes" })}><option value="no">No</option><option value="yes">Yes</option></select></Field>}
            {THROUGH.includes(p.relation) && <Field label="Related through"><select className="field" value={p.of ?? ""} onChange={(e) => set(i, { of: e.target.value || null })}><option value="">Choose</option>{people.filter((x) => x.key !== p.key).map((x) => <option key={x.key} value={x.key}>{x.name_hi || x.key}</option>)}</select></Field>}
            <Field label="Lives in"><input className="field" value={p.lives_in ?? ""} onChange={(e) => set(i, { lives_in: e.target.value || null })} /></Field>
            <div className="self-end"><button type="button" className="btn-small" onClick={() => remove(i)}>Remove</button></div>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn" onClick={add}>Add person</button>
          <button className="btn-main" disabled={save.isPending || people.length === 0}>Save family</button>
        </div>
        {changed && c.people.length > 0 && <p className="note">Not saved yet. Saving clears the old share preview.</p>}
        {save.isSuccess && !changed && <p className="text-sm font-semibold text-leaf">Saved.</p>}
        <Problems error={save.error} />
      </form>
    </div>
  );
}
