import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Land } from "../api";
import type { TabProps } from "../CasePage";
import { Field, Problems, rupees, SimulatedTag } from "../ui";

const LEVELS = [["Low", "bg-blush"], ["Medium", "bg-sun"], ["High", "bg-grass"]] as const;

function PlotDetails({ c, saved }: TabProps) {
  const [land, setLand] = useState<Land>(c.land ?? { irrigated: false, road_distance_m: 0, market_km: null, use: null, local_prices_per_ha: [], area_differs_from_map: false });
  const [road, setRoad] = useState(c.land ? String(c.land.road_distance_m) : "");
  const [locals, setLocals] = useState(land.local_prices_per_ha.join(", "));
  const save = useMutation({
    mutationFn: () => api.saveLand(c.id, { ...land, road_distance_m: Number(road), local_prices_per_ha: locals.split(/[,\s]+/).filter(Boolean).map(Number) }),
    onSuccess: saved,
  });
  return (
    <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2 className="text-xl font-bold">Plot details</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Water"><select className="field" value={land.irrigated ? "yes" : "no"} onChange={(e) => setLand({ ...land, irrigated: e.target.value === "yes" })}><option value="no">Not irrigated</option><option value="yes">Irrigated</option></select></Field>
        <Field label="Distance to road (m)"><input className="field" type="number" min="0" value={road} onChange={(e) => setRoad(e.target.value)} required /></Field>
        <Field label="Distance to market (km)"><input className="field" type="number" min="0" step="0.1" value={land.market_km ?? ""} onChange={(e) => setLand({ ...land, market_km: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
        <Field label="Use"><input className="field" value={land.use ?? ""} onChange={(e) => setLand({ ...land, use: e.target.value || null })} /></Field>
        <Field label="What 2-3 locals say (₹ per ha)"><input className="field" placeholder="1100000, 1300000" value={locals} onChange={(e) => setLocals(e.target.value)} /></Field>
        <Field label="Area differs from the map?"><select className="field" value={land.area_differs_from_map ? "yes" : "no"} onChange={(e) => setLand({ ...land, area_differs_from_map: e.target.value === "yes" })}><option value="no">No</option><option value="yes">Yes</option></select></Field>
      </div>
      <button className="btn-main" disabled={save.isPending}>Save plot details</button>
      <Problems error={save.error} />
    </form>
  );
}

export function ValuationTab(props: TabProps) {
  const { c } = props;
  const v = c.value;
  return (
    <div className="space-y-4">
      {v.missing.length > 0 ? <p className="card">No value yet. Needs: {v.missing.join(", ")}.</p> : (
        <section className="card space-y-3">
          <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold">A careful price range</h2><SimulatedTag>MADE-UP SALES</SimulatedTag></div>
          <div className="font-head text-4xl font-bold text-leaf">{v.base_only ? <>{rupees(v.base)} <span className="text-lg">base only</span></> : `${rupees(v.low)} – ${rupees(v.high)}`}</div>
          <div className="flex max-w-md gap-1" role="img" aria-label={`Confidence ${v.label}`}>
            {LEVELS.map(([l, colour]) => <div key={l} className={`flex-1 rounded-full border-2 px-2 py-1 text-center text-sm font-bold ${colour} ${l === v.label ? "border-ink" : "border-transparent opacity-35"}`}>{l}</div>)}
          </div>
          <p className="text-sm">{v.base_only ? `Only ${v.n} nearby sale${v.n === 1 ? "" : "s"}.` : `${v.points} of 10 points.`} Base {rupees(v.base)} (circle rate × area){v.middle_price_per_ha !== null && <>, middle sale price {rupees(v.middle_price_per_ha)} per ha, evidence weight {v.weight.toFixed(2)}</>}.</p>
          <ul className="list-disc pl-5 text-sm">{v.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          {c.land!.local_prices_per_ha.length > 0 && <p className="text-sm">Locals say {c.land!.local_prices_per_ha.map(rupees).join(", ")} per ha (informal, not used in the maths).</p>}
          <p className="text-sm">{c.land!.irrigated ? "Irrigated" : "Not irrigated"}, {c.land!.road_distance_m} m from road{c.land!.market_km !== null && `, ${c.land!.market_km} km from market`}{c.land!.use && `, used for ${c.land!.use}`}.</p>
          <p className="text-sm">Safe loan {v.pledgeable ? "" : "once pledgeable"}: <b>{rupees(v.lendable_once_pledgeable)}</b></p>
          {v.notes.map((n) => <p key={n} className="note">{n}</p>)}
        </section>
      )}
      <PlotDetails {...props} />
    </div>
  );
}
