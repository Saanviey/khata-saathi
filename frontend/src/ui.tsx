import type { ReactNode } from "react";
import { ApiError } from "./api";

/** One label, used everywhere something is not real. */
export function SimulatedTag({ children = "SIMULATED" }: { children?: ReactNode }) {
  return <span className="tag border-dashed bg-white text-rust">{children}</span>;
}

const TIER_STYLE: Record<number, string> = {
  1: "bg-leaf text-cream", 2: "bg-sun", 3: "bg-blush", 4: "bg-rust text-cream",
};

export function TierBadge({ tier, name }: { tier: number | null; name: string | null }) {
  if (tier === null) return null;
  return <span className={`tag ${TIER_STYLE[tier]}`}>Tier {tier} · {name}</span>;
}

export function Problems({ error }: { error: unknown }) {
  if (!error) return null;
  const list = error instanceof ApiError ? error.problems : [String(error)];
  return (
    <div role="alert" className="mt-3 rounded-xl border-2 border-rust bg-white p-3 text-sm text-rust">
      {list.map((p) => <div key={p}>{p}</div>)}
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block"><span className="lbl">{label}</span>{children}</label>;
}

export const rupees = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
export const words = (s: string) => s.toLowerCase().replaceAll("_", " ");
