// Data contract (docs/data-schema.md), fetching and pure derivations.
import { addDays, isoParts, parseYMD } from "./format";

export interface Klass {
  name?: string; status?: string; available?: boolean;
  price?: number | null; quota?: number | null; matches?: boolean;
}
export interface Schedule {
  id: string; provider: string; trip?: string | null; route?: string;
  origin_port?: string | null; destination_port?: string | null; ship?: string | null;
  departure?: string; departure_text?: string; arrival?: string | null;
  booking_url?: string | null; stale?: boolean; match_available?: boolean; classes?: Klass[];
}
export interface Provider {
  name?: string; status?: string; error?: string | null; fetched_at?: string; route?: string | null;
  url?: string; last_success_at?: string | null; last_changed_at?: string | null;
}
interface TripRaw {
  id?: string | number; label?: string; origin?: string; destination?: string;
  routes?: { provider: string; label?: string }[]; errors?: Record<string, string | null>; notes?: Record<string, string | null>;
}
export interface Snapshot {
  generated_at?: string;
  last_run?: { at?: string; run_number?: string | number; url?: string } | null;
  window?: { from?: string; to?: string; days?: number };
  query?: {
    origin?: string; destination?: string; vehicle_class?: string | null; passenger_class?: string | null;
    passengers?: { adult?: number; child?: number; infant?: number };
  };
  trips?: TripRaw[];
  pages_note?: string | null;
  providers?: Record<string, Provider>;
  schedules: Schedule[];
}
export interface ChangeItem {
  provider?: string; trip?: string; departure?: string; ship?: string | null;
  match_available?: boolean; details?: string[];
}
export interface ChangeEvent { at?: string; summary?: string; added?: ChangeItem[]; removed?: ChangeItem[]; changed?: ChangeItem[] }

export interface Trip {
  id: string; label: string;
  routes: { provider: string; label?: string }[];
  errors: Record<string, string>; notes: Record<string, string>;
  legacy?: boolean;
}

// ferizycom = ferizy.com (main crossings), ferizy = trip.ferizy.com (every other port)
const SHORT_NAMES: Record<string, string> = { alp: "ALP", ferizycom: "Ferizy", ferizy: "Ferizy Trip" };
export const DEFAULT_PROVIDERS = ["alp", "ferizycom", "ferizy"];
export const shortName = (key: string) => SHORT_NAMES[key] || String(key);

export const DEFAULT_TRIP = "_default";
export const OTHER_TRIP = "_other";

/* ---------- fetching ---------- */
const BASE = new URLSearchParams(location.search).get("sample") === "1" ? "./sample/" : "./";
export const IS_SAMPLE = BASE !== "./";

async function fetchJson(name: string): Promise<{ missing: true } | { json: unknown }> {
  const r = await fetch(`${BASE}${name}?t=${Date.now()}`, { cache: "no-store" });
  if (r.status === 404) return { missing: true };
  if (!r.ok) throw new Error(`HTTP ${r.status} for ${name}`);
  try {
    return { json: await r.json() };
  } catch {
    throw new Error(`${name} is not valid JSON`);
  }
}
export async function fetchSchedules(): Promise<Snapshot> {
  const res = await fetchJson("schedules.json");
  if ("missing" in res) throw new Error("schedules.json not found (has the scraper run yet?)");
  const j = res.json as Snapshot;
  if (!j || typeof j !== "object" || !Array.isArray(j.schedules)) throw new Error("schedules.json has an unexpected shape");
  return j;
}
export async function fetchChanges(): Promise<{ list: ChangeEvent[]; missing: boolean }> {
  const res = await fetchJson("changes.json");
  if ("missing" in res) return { list: [], missing: true };
  return { list: Array.isArray(res.json) ? (res.json as ChangeEvent[]) : [], missing: false };
}

/* ---------- trips ---------- */
const nonEmpty = (o: unknown): Record<string, string> => {
  const out: Record<string, string> = {};
  if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) if (v != null && v !== "") out[k] = String(v);
  return out;
};

// Trips in configured order. Old snapshots without `trips` become one trip holding every schedule.
export function getTrips(d: Snapshot | null): Trip[] {
  if (!d) return [];
  if (Array.isArray(d.trips) && d.trips.length) {
    const list: Trip[] = d.trips.filter(t => t && t.id != null).map(t => ({
      id: String(t.id),
      label: t.label || `${t.origin || "?"} → ${t.destination || "?"}`,
      routes: Array.isArray(t.routes) ? t.routes.filter(Boolean) : [],
      errors: nonEmpty(t.errors), notes: nonEmpty(t.notes)
    }));
    const known = new Set(list.map(t => t.id));
    if (d.schedules.some(s => !known.has(String(s.trip))))
      list.push({ id: OTHER_TRIP, label: "Other", routes: [], errors: {}, notes: {} });
    return list;
  }
  const q = d.query || {};
  const provs = d.providers || {};
  const routes = Object.keys(provs).filter(k => provs[k]?.route).map(k => ({ provider: k, label: provs[k].route! }));
  return [{ id: DEFAULT_TRIP, label: q.origin || q.destination ? `${q.origin || "?"} → ${q.destination || "?"}` : "All departures",
    routes, errors: {}, notes: {}, legacy: true }];
}

export function schedulesByTrip(d: Snapshot | null, trips: Trip[]): Record<string, Schedule[]> {
  const out: Record<string, Schedule[]> = {};
  for (const t of trips) out[t.id] = [];
  if (!d) return out;
  const legacy = trips.length === 1 && trips[0].legacy;
  const ids = new Set(trips.map(t => t.id));
  const sorted = d.schedules.slice().sort((a, b) => {
    let ta = Date.parse(a.departure || ""), tb = Date.parse(b.departure || "");
    if (isNaN(ta)) ta = Infinity;
    if (isNaN(tb)) tb = Infinity;
    return ta !== tb ? ta - tb : String(a.provider).localeCompare(String(b.provider));
  });
  for (const s of sorted) {
    const id = legacy ? DEFAULT_TRIP : ids.has(String(s.trip)) && String(s.trip) !== OTHER_TRIP ? String(s.trip) : OTHER_TRIP;
    (out[id] ||= []).push(s);
  }
  return out;
}

export const dayKey = (s: Schedule) => isoParts(s.departure)?.date ?? "unknown";

export function windowDays(d: Snapshot | null): string[] {
  const w = d?.window || {};
  const out: string[] = [];
  if (parseYMD(w.from) && parseYMD(w.to))
    for (let day: string | null = w.from!, i = 0; day && day <= w.to! && i < 62; day = addDays(day, 1), i++) out.push(day);
  return out;
}

export function providerKeys(d: Snapshot | null): string[] {
  const seen: string[] = [];
  const add = (k?: string) => { if (k && !seen.includes(k)) seen.push(k); };
  Object.keys(d?.providers || {}).forEach(add);
  (d?.schedules || []).forEach(s => add(s.provider));
  if (!seen.length) return DEFAULT_PROVIDERS.slice();
  return [...DEFAULT_PROVIDERS.filter(k => seen.includes(k)), ...seen.filter(k => !DEFAULT_PROVIDERS.includes(k))];
}

export type Health = "ok" | "warn" | "error";
export const providerHealth = (p: Provider): Health =>
  p.status !== "ok" ? "error" : p.error != null && p.error !== "" ? "warn" : "ok";

// "Route: vehicle class II not offered (only …)" -> "Route: vehicle class II not offered"
export const noteParts = (text: string, brief: boolean) =>
  String(text).split("; ").map(p => (brief ? p.replace(/\s*\(.*\)\s*$/, "") : p));

/* ---------- filters <-> URL hash ---------- */
export const TIME_SLOTS = {
  morning: { from: 0, to: 12, label: "Morning" },
  afternoon: { from: 12, to: 18, label: "Afternoon" },
  evening: { from: 18, to: 24, label: "Evening" }
} as const;
export type TimeSlot = keyof typeof TIME_SLOTS;
export interface Filters { trip: string; provider: string; day: string; time: "all" | TimeSlot; match: boolean }
export const DEFAULT_FILTERS: Filters = { trip: "", provider: "all", day: "all", time: "all", match: false };

const ID_RE = /^[a-z0-9_.-]+$/i;
export function readHash(): Filters {
  const hp = new URLSearchParams(location.hash.replace(/^#/, ""));
  const f: Filters = { ...DEFAULT_FILTERS };
  let v: string | null;
  if ((v = hp.get("trip")) && ID_RE.test(v)) f.trip = v;
  if ((v = hp.get("provider")) && ID_RE.test(v)) f.provider = v;
  if ((v = hp.get("day")) && /^\d{4}-\d{2}-\d{2}$/.test(v)) f.day = v;
  if ((v = hp.get("time")) && v in TIME_SLOTS) f.time = v as TimeSlot;
  f.match = hp.get("match") === "1";
  return f;
}
export function writeHash(f: Filters, defaultTrip: string) {
  const hp = new URLSearchParams();
  if (f.trip && f.trip !== defaultTrip) hp.set("trip", f.trip);
  if (f.provider !== "all") hp.set("provider", f.provider);
  if (f.day !== "all") hp.set("day", f.day);
  if (f.time !== "all") hp.set("time", f.time);
  if (f.match) hp.set("match", "1");
  const str = hp.toString();
  const next = location.pathname + location.search + (str ? "#" + str : "");
  if (next !== location.pathname + location.search + location.hash) history.replaceState(null, "", next);
}

export function inTimeSlot(s: Schedule, slot: TimeSlot): boolean {
  const p = isoParts(s.departure);
  if (!p) return false;
  const hr = parseInt(p.time.slice(0, 2), 10);
  return hr >= TIME_SLOTS[slot].from && hr < TIME_SLOTS[slot].to;
}

/* ---------- one departure, summarised for a compact row ---------- */
export interface RowSummary {
  ok: boolean;
  status: string;          // "210 left", "Available", "Sold out", "Not offered"
  price: number | null;    // the requested ticket's price (highest matching class)
  mine: Klass[];
  others: Klass[];
}
export function summarise(s: Schedule): RowSummary {
  const ok = s.match_available === true;
  const classes = (Array.isArray(s.classes) ? s.classes : []).filter(Boolean);
  const mine = classes.filter(c => c.matches);
  const others = classes.filter(c => !c.matches);
  const priced = mine.filter(c => typeof c.price === "number");
  const price = priced.length ? Math.max(...priced.map(c => c.price as number)) : null;
  const quotas = mine.map(c => c.quota).filter((q): q is number => typeof q === "number");
  const quota = quotas.length ? Math.min(...quotas) : null;
  let status: string;
  if (!classes.length) status = ok ? "Available" : "No info";
  else if (!mine.length) status = "Not offered";
  else if (ok) status = quota != null ? `${quota} left` : "Available";
  else if (quota != null && quota > 0) status = `Only ${quota} left`;
  else status = mine.some(c => c.available === false) || quota === 0 ? "Sold out" : "Unavailable";
  return { ok, status, price, mine, others };
}
