import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { CaseList } from "./CaseList";
import { CasePage } from "./CasePage";
import { HeirPage } from "./HeirPage";
import { Field, Problems } from "./ui";

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => setHash(location.hash);
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return hash;
}

function SignIn() {
  const qc = useQueryClient();
  const [operator, setOperator] = useState("");
  const [pin, setPin] = useState("");
  const go = useMutation({
    mutationFn: () => api.signIn(operator.trim().toLowerCase(), pin),
    onSuccess: () => qc.invalidateQueries(),
  });
  return (
    <main className="mx-auto max-w-md p-4 pt-12">
      <h1 className="text-4xl font-bold">Khata Saathi</h1>
      <p className="mb-6">Is it a routine filing or a real dispute? We help families find out, and carry the routine ones through.</p>
      <form className="card space-y-4" onSubmit={(e) => { e.preventDefault(); go.mutate(); }}>
        <h2 className="text-xl font-bold">Operator sign-in</h2>
        <Field label="Name"><input className="field" value={operator} autoComplete="username" onChange={(e) => setOperator(e.target.value)} required /></Field>
        <Field label="PIN"><input className="field" type="password" inputMode="numeric" autoComplete="current-password" value={pin} onChange={(e) => setPin(e.target.value)} required /></Field>
        <button className="btn-main w-full" disabled={go.isPending}>Sign in</button>
        <Problems error={go.error} />
      </form>
    </main>
  );
}

export function App() {
  const qc = useQueryClient();
  const hash = useHash();
  const heir = /^#\/h\/([\w-]+)$/.exec(hash)?.[1];
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, enabled: !/^#\/h\//.test(location.hash) });
  const out = useMutation({
    mutationFn: api.signOut,
    onSuccess: () => { location.hash = ""; qc.clear(); location.reload(); },
  });
  if (heir) return <HeirPage token={heir} />; // the heir's phone: no operator sign-in
  if (me.isPending) return <main className="p-8">Loading…</main>;
  if (me.error instanceof ApiError && me.error.status === 401) return <SignIn />;
  if (me.error) return <main className="mx-auto max-w-md p-8"><Problems error={me.error} /><button className="btn mt-4" onClick={() => me.refetch()}>Try again</button></main>;

  const id = /^#\/cases\/(\d+)$/.exec(hash)?.[1];
  return (
    <>
      <header className="border-b-2 border-ink bg-leaf text-cream">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <a href="#" className="font-head text-2xl font-bold">Khata Saathi</a>
          <div className="flex items-center gap-3 text-sm">
            <span>{me.data.name} · {me.data.place}</span>
            <button className="btn-small whitespace-nowrap" onClick={() => out.mutate()}>Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-4">{id ? <CasePage key={id} id={Number(id)} /> : <CaseList />}</main>
      <footer className="mx-auto max-w-6xl p-4 pt-8 text-xs">AI reads and explains. Plain code decides. All families and sales here are made up.</footer>
    </>
  );
}
