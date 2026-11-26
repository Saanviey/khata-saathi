import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type CaseView, type ReviewField } from "../api";
import type { TabProps } from "../CasePage";
import { Problems, SimulatedTag } from "../ui";

export function Upload({ c, saved }: TabProps) {
  const add = useMutation({ mutationFn: (f: File) => api.addPhoto(c.id, f), onSuccess: saved });
  const again = c.state !== "CREATED";
  return (
    <div className="card space-y-3">
      <h2 className="text-xl font-bold">{again ? "Use a better photo" : "Photograph the khatauni"}</h2>
      {!again && <p className="text-sm">Lay it flat, in good light, with all four edges showing. The photo is kept encrypted, and hidden data such as location is removed.</p>}
      <label className={`btn inline-block ${again ? "" : "bg-leaf text-cream"}`}>
        {add.isPending ? "Saving…" : "Choose or take a photo"}
        <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" aria-label="Photo" disabled={add.isPending}
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) add.mutate(f); }} />
      </label>
      <Problems error={add.error} />
    </div>
  );
}

const NAMES: Record<string, string> = {
  village: "Village", khata_no: "Khata number", total_area_ha: "Total area (ha)", remarks: "Remarks",
  name: "Name", father_name: "Father or husband", share: "Share", khasra_no: "Plot (khasra)", area_ha: "Area (ha)",
};
const label = (f: string) => NAMES[f.split(".").pop()!];

function OneField({ c, f, saved, setBusy }: { c: CaseView; f: ReviewField; saved: TabProps["saved"]; setBusy: (b: boolean) => void }) {
  const waiting = f.flagged && !f.confirmed_by;
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(f.value ?? ""); // never pre-filled with a reader's guess: that invites a careless Confirm
  const save = useMutation({ mutationFn: (v: string) => api.confirm(c.id, f.field, v), onSuccess: (n) => { setOpen(false); setBusy(false); saved(n); } });
  const choices = [...new Set([f.a, f.b].filter((x): x is string => x !== null))];
  return (
    <div className={`rounded-xl border-2 p-3 ${waiting ? "border-ink bg-sun" : "border-ink/25 bg-white"}`} data-field={f.field}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-bold">{label(f.field)}</span>
        <span className="text-xs" title="95 = both readers agree. Below 90 a person must check.">{f.confirmed_by ? "confirmed by a person" : `score ${f.score}`}</span>
      </div>
      {!waiting && !open && (
        <div className="flex items-center justify-between gap-2"><span className="font-semibold">{f.value || "–"}</span>
          <button type="button" className="text-xs underline" onClick={() => setOpen(true)}>Change</button></div>
      )}
      {waiting && (
        <div className="mt-1 text-sm">
          {f.a !== null && f.b !== null ? (f.a === f.b ? "Both readers agree, but it can't be right as it is." : "The readers disagree.") : choices.length ? "Only one reader could read this." : "Neither reader could read this."}
          <div className="mt-2 flex flex-wrap gap-2">
            {choices.map((v) => <button key={v} type="button" className="btn-small bg-white" disabled={save.isPending} onClick={() => save.mutate(v)}>{v} <span className="text-xs font-normal">({[f.a === v && "AI", f.b === v && "scanner"].filter(Boolean).join(" + ")})</span></button>)}
          </div>
        </div>
      )}
      {(waiting || open) && (
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate(text); }}>
          <input className="field py-1" aria-label={`${label(f.field)} on the paper`} placeholder="or type what the paper says" value={text} onFocus={() => setBusy(true)} onBlur={() => setBusy(false)} onChange={(e) => setText(e.target.value)} />
          <button className="btn-small" disabled={save.isPending}>Confirm</button>
        </form>
      )}
      <Problems error={save.error} />
    </div>
  );
}

function Photo({ c }: { c: CaseView }) {
  const [big, setBig] = useState(false);
  const src = `/api/cases/${c.id}/photo?${c.events.filter((e) => e.type.startsWith("photo_")).length}`;
  return (
    <div className="card p-2">
      <div className={big ? "max-h-[75vh] overflow-auto" : ""}>
        <img src={src} alt="The khatauni photo" className={big ? "max-w-none" : "w-full rounded-lg"} />
      </div>
      <button type="button" className="btn-small mt-2" onClick={() => setBig(!big)}>{big ? "Fit to screen" : "Zoom in"}</button>
    </div>
  );
}

export function Review({ c, saved, setDirty }: TabProps) {
  const read = useMutation({ mutationFn: () => api.read(c.id), onSuccess: saved });
  const finish = useMutation({ mutationFn: () => api.finishReview(c.id), onSuccess: saved });
  const row = useMutation({ mutationFn: (f: () => Promise<CaseView>) => f(), onSuccess: saved });
  const r = c.review!;
  const unread = c.state === "DOCS_UPLOADED";
  const group = (kind: "owners" | "plots") => {
    const out = new Map<number, ReviewField[]>();
    for (const f of r.fields) {
      const m = new RegExp(`^${kind}\\[(\\d+)\\]`).exec(f.field);
      if (m) out.set(Number(m[1]), [...(out.get(Number(m[1])) ?? []), f]);
    }
    return [...out];
  };
  const one = (f: ReviewField) => <OneField key={f.field + f.value + f.confirmed_by} c={c} f={f} saved={saved} setBusy={setDirty} />;
  const plain = (names: string[]) => r.fields.filter((f) => names.includes(f.field)).map(one);

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-4 lg:sticky lg:top-4 lg:self-start"><Photo c={c} />{!read.isPending && <Upload c={c} saved={saved} setDirty={setDirty} />}</div>
      {unread ? (
        <div className="card space-y-3 self-start">
          <h2 className="text-xl font-bold">Two readers check it separately</h2>
          <p className="text-sm">An AI that reads pictures, and a text scanner. Where they disagree, you decide.</p>
          <button className="btn-main" disabled={read.isPending} onClick={() => read.mutate()}>{read.isPending ? "Reading…" : "Read document"}</button>
          <Problems error={read.error} />
        </div>
      ) : (
        <div className="space-y-4">
          <div className="card">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-bold">{r.left ? `${r.left} to confirm` : "Everything is confirmed"}</h2>
              <span className={`tag ${r.reader === "LIVE" ? "bg-grass" : "border-dashed bg-white text-rust"}`}>{r.reader === "LIVE" ? "AI READER: LIVE" : r.reader === "RECORDED" ? "AI READER: RECORDED" : "NO AI READER"}</span>
            </div>
            {r.reader_detail && <p className="mt-1 text-xs">{r.reader === "NO AI READER" ? `Only the text scanner worked (${r.reader_detail}), so every field needs you.` : r.reader_detail}</p>}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">{plain(["village", "khata_no"])}</div>
          {(["owners", "plots"] as const).map((kind) => (
            <section key={kind} className="space-y-2">
              <h3 className="text-lg font-bold">{kind === "owners" ? "Owners" : "Plots"}</h3>
              {group(kind).map(([n, fields]) => (
                <div key={n} className="card space-y-2 p-3">
                  <div className={`grid gap-2 ${kind === "owners" ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}>{fields.map(one)}</div>
                  <button type="button" className="text-xs underline disabled:opacity-40" disabled={row.isPending || group(kind).length === 1} onClick={() => confirm("Remove this line? Do this only if it isn't on the paper.") && row.mutate(() => api.removeRow(c.id, kind, n))}>Not on the paper: remove</button>
                </div>
              ))}
              <button type="button" className="btn-small" disabled={row.isPending} onClick={() => row.mutate(() => api.addRow(c.id, kind))}>Add a line the readers missed</button>
            </section>
          ))}
          <div className="grid gap-2 sm:grid-cols-2">{plain(["total_area_ha", "remarks"])}</div>
          <button className="btn-main" disabled={finish.isPending || r.left > 0} onClick={() => finish.mutate()}>{r.left ? `Finish review (${r.left} left)` : "Finish review"}</button>
          <Problems error={finish.error ?? row.error} />
        </div>
      )}
    </div>
  );
}

export function Explain({ c }: { c: CaseView }) {
  const q = useQuery({ queryKey: ["explain", c.id, c.events.length], queryFn: () => api.explain(c.id) });
  const audio = useRef<HTMLAudioElement>(null);
  const [state, setState] = useState<"idle" | "loading" | "playing" | "failed">("idle");
  useEffect(() => () => audio.current?.pause(), []);
  return (
    <div className="card space-y-3">
      <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-bold">सरल हिन्दी में · In simple Hindi</h2>{q.data && <SimulatedTag>{q.data.by.toUpperCase()}</SimulatedTag>}</div>
      <p lang="hi" className="text-lg leading-relaxed whitespace-pre-line">{q.data?.text}</p>
      <audio ref={audio} preload="none" src={`/api/cases/${c.id}/speak?${c.events.length}`}
        onPlaying={() => setState("playing")} onEnded={() => setState("idle")} onPause={() => setState("idle")} onError={() => setState("failed")} />
      <button className="btn-main" disabled={!q.data || state === "loading"} onClick={() => {
        if (state === "playing") { audio.current!.pause(); return; }
        setState("loading");
        audio.current!.currentTime = 0;
        audio.current!.play().catch(() => setState("failed"));
      }}>{state === "playing" ? "■ Stop" : state === "loading" ? "Getting the voice…" : "▶ Read aloud"}</button>
      {state === "failed" && <p className="note">The voice isn't available on this computer. The text above says the same.</p>}
      <Problems error={q.error} />
    </div>
  );
}
