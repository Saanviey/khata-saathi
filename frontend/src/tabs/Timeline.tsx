import type { TabProps } from "../CasePage";
import { words } from "../ui";

export function TimelineTab({ c }: TabProps) {
  return (
    <div className="card">
      <h2 className="mb-1 text-xl font-bold">Timeline</h2>
      <p className="mb-3 text-sm">The database refuses to change or delete these rows.</p>
      <ol className="space-y-2">
        {c.events.map((e) => (
          <li key={e.id} className="border-l-4 border-grass pl-3 text-sm">
            <b>{e.type === "state_changed" ? `${words(String(e.payload.from))} → ${words(String(e.payload.to))}` : words(e.type)}</b>
            <div className="text-xs">{e.actor.replace(":", " · ")} · {new Date(/Z|[+-]\d\d:\d\d$/.test(e.at) ? e.at : `${e.at}Z`).toLocaleString()}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}
