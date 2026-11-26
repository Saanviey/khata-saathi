import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type LandRecord } from "../api";
import type { TabProps } from "../CasePage";
import { Field, Problems } from "../ui";
import { Explain, Review, Upload } from "./Review";

const EMPTY: LandRecord = {
  village: "", khata_no: "", remarks: "", total_area_ha: null,
  owners: [{ name: "", father_name: "", share: "1/1" }], plots: [{ khasra_no: "", area_ha: "" }],
};

function Show({ c }: TabProps) {
  const r = c.record!;
  return (
    <div className="card space-y-3">
      <h2 className="text-xl font-bold">Khatauni</h2>
      {c.holder?.died_on && <p className="note">Outdated: the record still names <b>{c.holder.name_hi}</b>, who died on {c.holder.died_on}.</p>}
      {c.record_problems.map((p) => <p key={p} className="note">{p}</p>)}
      {c.referrals.map((p) => <p key={p} className="note">{p}</p>)}
      <p>Village <b>{r.village}</b> · Khata <b>{r.khata_no}</b>{r.remarks && <> · {r.remarks}</>}</p>
      <div className="overflow-x-auto"><table className="w-full text-left">
        <thead><tr className="border-b-2 border-ink"><th className="py-1">Owner</th><th>Father</th><th>Share</th></tr></thead>
        <tbody>{r.owners.map((o, i) => <tr key={i}><td className="py-1">{o.name}</td><td>{o.father_name}</td><td>{o.share}</td></tr>)}</tbody>
      </table></div>
      <div className="overflow-x-auto"><table className="w-full text-left">
        <thead><tr className="border-b-2 border-ink"><th className="py-1">Plot (khasra)</th><th>Area (ha)</th></tr></thead>
        <tbody>
          {r.plots.map((p) => <tr key={p.khasra_no}><td className="py-1">{p.khasra_no}</td><td>{p.area_ha}</td></tr>)}
          {r.total_area_ha && <tr className="border-t-2 border-ink font-bold"><td className="py-1">Total on record</td><td>{r.total_area_ha}</td></tr>}
        </tbody>
      </table></div>
    </div>
  );
}

function Type({ c, saved, setDirty }: TabProps) {
  const setup = useQuery({ queryKey: ["setup"], queryFn: api.setup });
  const [r, setR] = useState(EMPTY);
  const save = useMutation({ mutationFn: () => api.saveRecord(c.id, { ...r, total_area_ha: r.total_area_ha || null }), onSuccess: saved });
  useEffect(() => setDirty(r !== EMPTY), [r]);
  const owner = (i: number, k: string, v: string) => setR({ ...r, owners: r.owners.map((o, j) => (j === i ? { ...o, [k]: v } : o)) });
  const plot = (i: number, k: string, v: string) => setR({ ...r, plots: r.plots.map((o, j) => (j === i ? { ...o, [k]: v } : o)) });
  return (
    <form className="card space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2 className="text-xl font-bold">Type record</h2>
      <p className="text-sm">Copy it exactly as the paper says, even if it looks wrong.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Village"><input className="field" list="villages" value={r.village} onChange={(e) => setR({ ...r, village: e.target.value })} required /></Field>
        <datalist id="villages">{setup.data?.villages.map((v) => <option key={v} value={v} />)}</datalist>
        <Field label="Khata number"><input className="field" value={r.khata_no} onChange={(e) => setR({ ...r, khata_no: e.target.value })} required /></Field>
      </div>
      <fieldset className="space-y-2"><legend className="lbl">Owners</legend>
        {r.owners.map((o, i) => (
          <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_6rem_auto]">
            <input className="field" aria-label={`Owner ${i + 1} name`} placeholder="Name" value={o.name} onChange={(e) => owner(i, "name", e.target.value)} required />
            <input className="field" aria-label={`Owner ${i + 1} father`} placeholder="Father's name" value={o.father_name} onChange={(e) => owner(i, "father_name", e.target.value)} required />
            <input className="field" aria-label={`Owner ${i + 1} share`} placeholder="1/1" value={o.share} onChange={(e) => owner(i, "share", e.target.value)} required />
            <button type="button" className="btn-small" disabled={r.owners.length === 1} onClick={() => setR({ ...r, owners: r.owners.filter((_, j) => j !== i) })}>Remove</button>
          </div>
        ))}
        <button type="button" className="btn-small" onClick={() => setR({ ...r, owners: [...r.owners, { name: "", father_name: "", share: "" }] })}>Add owner</button>
      </fieldset>
      <fieldset className="space-y-2"><legend className="lbl">Plots</legend>
        {r.plots.map((p, i) => (
          <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <input className="field" aria-label={`Plot ${i + 1} khasra`} placeholder="Khasra, e.g. 113/2" value={p.khasra_no} onChange={(e) => plot(i, "khasra_no", e.target.value)} required />
            <input className="field" aria-label={`Plot ${i + 1} area`} placeholder="Area in ha" inputMode="decimal" value={p.area_ha} onChange={(e) => plot(i, "area_ha", e.target.value)} required />
            <button type="button" className="btn-small" disabled={r.plots.length === 1} onClick={() => setR({ ...r, plots: r.plots.filter((_, j) => j !== i) })}>Remove</button>
          </div>
        ))}
        <button type="button" className="btn-small" onClick={() => setR({ ...r, plots: [...r.plots, { khasra_no: "", area_ha: "" }] })}>Add plot</button>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Total area on the record (ha)"><input className="field" inputMode="decimal" value={r.total_area_ha ?? ""} onChange={(e) => setR({ ...r, total_area_ha: e.target.value })} /></Field>
        <Field label="Remarks"><input className="field" value={r.remarks} onChange={(e) => setR({ ...r, remarks: e.target.value })} /></Field>
      </div>
      <button className="btn-main" disabled={save.isPending}>Confirm record</button>
      <Problems error={save.error} />
    </form>
  );
}

export function RecordTab(props: TabProps) {
  const { c } = props;
  const [typing, setTyping] = useState(false);
  if (c.record) return <div className="space-y-4"><Show {...props} /><Explain c={c} /></div>;
  if (c.state !== "CREATED") return <Review {...props} />;
  if (typing) return <Type {...props} />;
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Upload {...props} />
      <div className="card space-y-3"><h2 className="text-xl font-bold">No photo?</h2><p className="text-sm">Copy the record by hand instead.</p><button className="btn" onClick={() => setTyping(true)}>Type record</button></div>
    </div>
  );
}
