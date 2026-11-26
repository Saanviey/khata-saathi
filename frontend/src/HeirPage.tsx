import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type HeirView } from "./api";
import { Problems, SimulatedTag } from "./ui";

/** What an heir sees on their own phone. Nothing about anyone else. */
export function HeirPage({ token }: { token: string }) {
  const hello = useQuery({ queryKey: ["heir", token], queryFn: () => api.heirHello(token), retry: false });
  const [session, setSession] = useState<string | null>(null);
  const [shown, setShown] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [view, setView] = useState<HeirView | null>(null);
  const [objecting, setObjecting] = useState(false);
  const [reason, setReason] = useState("");
  const send = useMutation({ mutationFn: () => api.heirCode(token), onSuccess: (r) => setShown(r.code) });
  const check = useMutation({
    mutationFn: async () => { const s = (await api.heirVerify(token, code)).session; setSession(s); return api.heirView(token, s); },
    onSuccess: setView,
  });
  const answer = useMutation({ mutationFn: (a: string) => api.heirAnswer(token, session!, a, reason), onSuccess: (v) => { setObjecting(false); setView(v); } });
  const draft = useMutation({ mutationFn: () => api.heirDraft(token, session!), onSuccess: (url) => window.open(url, "_blank") });

  return (
    <main className="mx-auto max-w-md space-y-4 p-4">
      <header><h1 className="text-3xl font-bold">Khata Saathi</h1><p className="text-sm">ज़मीन के रिकॉर्ड के बारे में आपका निजी लिंक · Your private link about the land record</p></header>
      {hello.error ? <Problems error={hello.error} /> : !view ? (
        <section className="card space-y-3">
          <h2 className="text-xl font-bold">पहले अपना कोड डालें · First, your code</h2>
          {!shown ? <button className="btn-main w-full" disabled={send.isPending} onClick={() => send.mutate()}>कोड भेजें · Send me a code</button> : (
            <>
              <p className="rounded-xl border-2 border-dashed border-rust bg-white p-3 text-center"><SimulatedTag>SIMULATED SMS</SimulatedTag><br /><span className="font-head text-3xl tracking-widest">{shown}</span></p>
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); check.mutate(); }}>
                <input className="field text-center text-xl tracking-widest" inputMode="numeric" autoComplete="one-time-code" aria-label="Code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
                <button className="btn-main" disabled={check.isPending || code.length !== 6}>OK</button>
              </form>
            </>
          )}
          <Problems error={send.error ?? check.error} />
        </section>
      ) : (
        <>
          <section className="card space-y-2">
            <p>नमस्ते <b>{view.name}</b></p>
            {view.has_share ? (
              <>
                <p className="text-sm">{view.kind === "settlement" ? "Family settlement" : "Default share under the law"}, for you:</p>
                <p className="font-head text-5xl font-bold text-leaf">{view.share}</p>
                <p className="text-sm">{view.share_words} · {view.section}. Default under the law, not a ruling.</p>
                {view.flags.includes("may_end_s109") && <p className="note">A woman's inherited share may pass on if she marries or remarries (s.109). Ask the legal aid contacts below.</p>}
              </>
            ) : (
              <>
                <p className="font-head text-2xl font-bold text-rust">Under the current rule, you get no share</p>
                <p className="text-sm">{view.reason}</p>
                <p className="note">{view.contested}</p>
              </>
            )}
            <button className="btn-small" disabled={draft.isPending} onClick={() => draft.mutate()}>Read the draft (PDF)</button>
          </section>
          <section className="card space-y-3" aria-label="Your answer">
            {view.status !== "pending" ? (
              <p className="font-head text-2xl font-bold">{({ approved: "✓ You agreed", informed: "✓ You have been told", objected: "✗ You objected" } as Record<string, string>)[view.status]}</p>
            ) : !view.can_answer ? <p>The family is not being asked right now.</p> : objecting ? (
              <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); answer.mutate("objected"); }}>
                <label className="lbl" htmlFor="why">Why? (optional) · क्यों?</label>
                <textarea id="why" className="field" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
                <p className="text-sm">Nothing will be filed. The family will be offered free mediation.</p>
                <div className="flex gap-2"><button className="btn bg-rust text-cream">Object · आपत्ति</button><button type="button" className="btn bg-white" onClick={() => setObjecting(false)}>Back</button></div>
              </form>
            ) : (
              <div className="grid gap-2">
                <button className="btn-main w-full text-lg" disabled={answer.isPending} onClick={() => answer.mutate(view.has_share ? "approved" : "informed")}>
                  {view.has_share ? "I agree · मैं सहमत हूँ" : "I have been told · मुझे बता दिया गया"}
                </button>
                <button className="btn w-full bg-white" onClick={() => setObjecting(true)}>I object · मुझे आपत्ति है</button>
              </div>
            )}
            <Problems error={answer.error ?? draft.error} />
          </section>
          <section className="card space-y-1 text-sm" aria-label="Free legal aid">
            <h2 className="text-lg font-bold">Free legal help · मुफ़्त क़ानूनी सहायता</h2>
            <ul className="list-disc pl-5">{view.legal_aid.map((x) => <li key={x}>{x}</li>)}</ul>
          </section>
        </>
      )}
    </main>
  );
}
