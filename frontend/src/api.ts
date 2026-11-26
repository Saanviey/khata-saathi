// Every call to the server goes through here.

export type Share = {
  key: string; name_hi: string; name_en: string | null; relation: string; lives_in: string | null;
  share: string; percent: number; label: string; reason: string; flags: string[]; must_inform: boolean;
};
export type Person = {
  key: string; name_hi: string; name_en: string | null; relation: string; alive: boolean;
  predeceased: boolean | null; married: boolean | null; remarried: boolean; of: string | null;
  phone: string | null; lives_in: string | null;
};
export type Holder = { name_hi: string; gender: "male" | "female" | null; owner_index: number; died_on: string | null };
export type LandRecord = {
  village: string; khata_no: string; remarks: string; total_area_ha: string | null;
  owners: { name: string; father_name: string; share: string }[];
  plots: { khasra_no: string; area_ha: string }[];
};
export type Land = {
  irrigated: boolean; road_distance_m: number; market_km: number | null; use: string | null;
  local_prices_per_ha: number[]; area_differs_from_map: boolean;
};
export type Value = {
  missing: string[]; base: number; low: number; high: number; n: number; base_only: boolean; weight: number;
  middle_price_per_ha: number | null; points: number; label: "Low" | "Medium" | "High"; reasons: string[];
  pledgeable: boolean; lendable_once_pledgeable: number; notes: string[];
};
export type ReviewField = {
  field: string; a: string | null; b: string | null; value: string | null; score: number;
  flagged: boolean; confirmed_by: string | null; optional: boolean;
};
export type Review = { reader: "LIVE" | "RECORDED" | "NO AI READER" | null; reader_detail: string | null; fields: ReviewField[]; left: number };
export type Problem = {
  id: number; type: string; a: string | null; b: string | null; fix: string; fix_type: string; note: string;
  status: "open" | "fixed"; papers: string[];
};
export type Prepare = {
  papers: { kind: string; data: Record<string, unknown> }[]; checklist: { item: string; have: boolean }[];
  checked: boolean; problems: Problem[]; draft: { fingerprint: string; made: string } | null;
  heirs: { key: string; name: string; share: boolean; answer: string; link: string | null; phone: string | null }[];
  approved_by: string[]; application_no: string | null; filing_channel: string | null; demo: boolean;
  asking_about: "application" | "settlement" | null; legal_aid: string[];
  settlement: { option: string | null; plan: Record<string, string> | null; options: Record<string, string>; drafted: boolean;
    costs: { stamp_duty_rupees: number; registration_fee_rupees: number; stamp_duty_note: string } };
};
export type Tracking = {
  started: boolean; day: number; paused: boolean; total_days: number;
  stages: { id: string; name: string; hindi: string; expected: number; started_day: number | null; done_day: number | null; late_by: number }[];
  letters: { id: number; stage: string; days_late: number; decided_by: string | null; sent: boolean }[];
  new_record: { arrived: boolean; reader: string | null; photo_version: number; check: { what: string; result: "ok" | "wrong" | "missing" | "unsure"; saw: string | null }[] | null } | null;
};
export type Summary = {
  id: number; title: string; state: string; tier: number | null; tier_name: string | null;
  next: string; waits_for: string | null;
};
export type CaseView = Summary & {
  review: Review | null; can_fill_family: boolean; prepare: Prepare | null; tracking: Tracking | null;
  bank: { checklist: { item: string; ok: boolean; missing: string[] }[]; valued: boolean; dossier: boolean; reference: string | null; disclaimer: string } | null;
  story: string; demo: boolean; hint_yes: string[]; triage_flags: string[]; mediation_outcome: string | null;
  record: LandRecord | null; record_problems: string[]; holder: Holder | null; people: Person[];
  shares: {
    status: string; problems: string[]; lines: Share[]; disclaimer: string; rule_version: string;
    lawyer_checked: boolean;
  } | null;
  answers: Record<string, boolean>; land: Land | null; value: Value; referrals: string[];
  step: { pitch_step: string; action: string; tool: string | null; waits_for: string | null; arrives: string | null };
  blocked_by: string[]; finished: boolean;
  actions: { to: string; allowed: boolean; reasons: string[] }[];
  events: { id: number; type: string; actor: string; at: string; payload: Record<string, unknown> }[];
};
export type Setup = {
  questions: Record<string, string>; stop_check: Record<string, string>; tiers: Record<string, string>;
  relations: string[]; villages: string[]; scenarios: { name: string; title: string }[];
};
export type Me = { id: string; name: string; place: string };

export class ApiError extends Error {
  constructor(public status: number, public problems: string[]) {
    super(problems.join("; "));
  }
}

export type HeirView = {
  name: string; kind: string; has_share: boolean; share: string; share_words: string; reason: string; section: string | null;
  status: string; flags: string[]; legal_aid: string[]; contested: string; can_answer: boolean;
};

async function call<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { ...headers, ...(body === undefined || body instanceof FormData ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, ["Can't reach the server. Is it running?"]);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data.problems ?? [`Something went wrong (${response.status})`]);
  return data as T;
}

export const api = {
  me: () => call<Me>("GET", "/me"),
  signIn: (operator: string, pin: string) => call("POST", "/signin", { operator, pin }),
  signOut: () => call("POST", "/signout"),
  setup: () => call<Setup>("GET", "/setup"),
  cases: () => call<Summary[]>("GET", "/cases"),
  newCase: (title: string) => call<CaseView>("POST", "/cases", { title }),
  loadScenario: (name: string) => call<CaseView>("POST", `/scenarios/${name}`),
  startFromPhoto: () => call<CaseView>("POST", "/scenarios/ram_pal/photo"),
  demoFamily: (id: number) => call<CaseView>("POST", `/cases/${id}/demo-family`),
  addPhoto: (id: number, photo: File) => {
    const form = new FormData();
    form.append("photo", photo);
    return call<CaseView>("POST", `/cases/${id}/photo`, form);
  },
  read: (id: number) => call<CaseView>("POST", `/cases/${id}/read`),
  confirm: (id: number, field: string, value: string) => call<CaseView>("PUT", `/cases/${id}/field`, { field, value }),
  addRow: (id: number, kind: "owners" | "plots") => call<CaseView>("POST", `/cases/${id}/rows`, { kind }),
  removeRow: (id: number, kind: "owners" | "plots", n: number) => call<CaseView>("DELETE", `/cases/${id}/rows/${kind}/${n}`),
  finishReview: (id: number) => call<CaseView>("POST", `/cases/${id}/review`),
  explain: (id: number) => call<{ text: string; by: string }>("GET", `/cases/${id}/explain`),
  addPaper: (id: number, kind: string, data: Record<string, unknown>) => call<CaseView>("POST", `/cases/${id}/papers`, { kind, data }),
  demoPapers: (id: number, register = false) => call<CaseView>("POST", `/cases/${id}/demo-papers${register ? "?register=true" : ""}`),
  runChecks: (id: number) => call<CaseView>("POST", `/cases/${id}/checks`),
  markFixed: (id: number, problem: number) => call<CaseView>("POST", `/cases/${id}/problems/${problem}/fixed`),
  makeDraft: (id: number) => call<CaseView>("POST", `/cases/${id}/draft`),
  askFamily: (id: number) => call<CaseView>("POST", `/cases/${id}/ask-family`),
  answer: (id: number, person: string, answer: string) => call<CaseView>("POST", `/cases/${id}/answers`, { person, answer }),
  approve: (id: number, person: string) => call<CaseView>("POST", `/cases/${id}/approval`, { person }),
  file: (id: number, channel: string) => call<CaseView>("POST", `/cases/${id}/file`, { channel }),
  chooseSettlement: (id: number, option: string, plan: Record<string, string> | null) => call<CaseView>("POST", `/cases/${id}/settlement`, { option, plan }),
  askSettlement: (id: number) => call<CaseView>("POST", `/cases/${id}/settlement/ask`),
  register: (id: number, deed_no: string) => call<CaseView>("POST", `/cases/${id}/registration`, { deed_no }),
  heirHello: (t: string) => call("GET", `/heir/${t}`),
  heirCode: (t: string) => call<{ code: string }>("POST", `/heir/${t}/code`),
  heirVerify: (t: string, code: string) => call<{ session: string }>("POST", `/heir/${t}/verify`, { code }),
  heirView: (t: string, s: string) => call<HeirView>("GET", `/heir/${t}/view`, undefined, { "X-Heir-Session": s }),
  heirAnswer: (t: string, s: string, answer: string, reason?: string) => call<HeirView>("POST", `/heir/${t}/answer`, { answer, reason }, { "X-Heir-Session": s }),
  heirDraft: async (t: string, s: string) => {
    const r = await fetch(`/api/heir/${t}/draft`, { headers: { "X-Heir-Session": s } });
    if (!r.ok) throw new ApiError(r.status, ["Can't open the draft"]);
    return URL.createObjectURL(await r.blob());
  },
  clock: (id: number, action: "start" | "pause" | "resume" | "skip") => call<CaseView>("POST", `/cases/${id}/clock`, { action }),
  sendLetter: (id: number, letter: number, person: string) => call<CaseView>("POST", `/cases/${id}/letters/${letter}/send`, { person }),
  readNewRecord: (id: number) => call<CaseView>("POST", `/cases/${id}/new-record/read`),
  confirmLine: (id: number, i: number) => call<CaseView>("POST", `/cases/${id}/new-record/lines/${i}`),
  reissue: (id: number, wrong: boolean) => call<CaseView>("POST", `/cases/${id}/new-record/reissue`, { wrong }),
  saveValue: (id: number) => call<CaseView>("POST", `/cases/${id}/value`),
  makeDossier: (id: number) => call<CaseView>("POST", `/cases/${id}/dossier`),
  sendToBank: (id: number) => call<CaseView>("POST", `/cases/${id}/send-to-bank`),
  clearDemo: () => call<{ hidden: number }>("POST", "/demo/clear"),
  case: (id: number) => call<CaseView>("GET", `/cases/${id}`),
  saveRecord: (id: number, r: LandRecord) => call<CaseView>("PUT", `/cases/${id}/record`, r),
  saveFamily: (id: number, holder: Holder, people: Person[]) => call<CaseView>("PUT", `/cases/${id}/family`, { holder, people }),
  saveLand: (id: number, land: Land) => call<CaseView>("PUT", `/cases/${id}/land`, land),
  previewShares: (id: number) => call<CaseView>("POST", `/cases/${id}/shares`),
  triage: (id: number, answers: Record<string, boolean>) => call<CaseView>("POST", `/cases/${id}/triage`, { answers }),
  mediation: (id: number, agreed: boolean) => call<CaseView>("POST", `/cases/${id}/mediation`, { agreed }),
  move: (id: number, to: string) => call<CaseView>("POST", `/cases/${id}/move`, { to }),
};
