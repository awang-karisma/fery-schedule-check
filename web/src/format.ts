// Pure formatting helpers. Departure times are shown in the port's own offset (no conversion).

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const ZONES: Record<string, string> = { "+07:00": "WIB", "+08:00": "WITA", "+09:00": "WIT" };

export function formatIDR(n: unknown): string {
  if (typeof n !== "number" || !isFinite(n)) return "–";
  const s = String(Math.round(Math.abs(n))).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return (n < 0 ? "-" : "") + "Rp" + s;
}

// "YYYY-MM-DD" -> UTC Date (calendar arithmetic only).
export function parseYMD(s: string | null | undefined): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || "");
  return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
}
export const ymd = (d: Date) => d.toISOString().slice(0, 10);
export function addDays(s: string, n: number): string | null {
  const d = parseYMD(s);
  if (!d) return null;
  d.setUTCDate(d.getUTCDate() + n);
  return ymd(d);
}
export function dayShort(s: string): string {
  const d = parseYMD(s);
  return d ? `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}` : s;
}
export function dayRange(a: string, b: string): string {
  if (a === b) return dayShort(a);
  const da = parseYMD(a), db = parseYMD(b);
  if (!da || !db) return `${a} – ${b}`;
  const left = `${WEEKDAYS[da.getUTCDay()]} ${da.getUTCDate()}` + (da.getUTCMonth() === db.getUTCMonth() ? "" : ` ${MONTHS[da.getUTCMonth()]}`);
  return `${left} – ${dayShort(b)}`;
}

export interface IsoParts { date: string; time: string; offset: string }
// Wall-clock parts of an ISO string in its own offset.
export function isoParts(iso: string | null | undefined): IsoParts | null {
  const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?/.exec(iso || "");
  if (!m) return null;
  let off = m[3] || "";
  if (off === "Z") off = "+00:00";
  else if (off && off.indexOf(":") < 0) off = off.slice(0, 3) + ":" + off.slice(3);
  return { date: m[1], time: m[2], offset: off };
}
export const zoneLabel = (off: string) => (off ? ZONES[off] || "UTC" + off : "");
export function formatIsoWall(iso: string | null | undefined): string {
  const p = isoParts(iso);
  if (!p) return iso || "–";
  return `${dayShort(p.date)} ${p.time}${p.offset ? " " + zoneLabel(p.offset) : ""}`;
}

export const tsMs = (v: unknown) => (typeof v === "string" && v ? new Date(v).getTime() : NaN);
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Compact relative time: "now", "5m", "3h", "2d" (+ " ago" unless short).
export function relTime(ts: unknown, now: number): string {
  const t = tsMs(ts);
  if (isNaN(t)) return "never";
  const sec = Math.abs(now - t) / 1000;
  const future = now < t;
  if (sec < 60) return "just now";
  const out = sec < 3600 ? `${Math.floor(sec / 60)} min` : sec < 86400 ? `${Math.floor(sec / 3600)} h` : plural(Math.floor(sec / 86400), "day");
  return future ? `in ${out}` : `${out} ago`;
}

export function formatLocal(ts: unknown): string {
  const t = tsMs(ts);
  if (isNaN(t)) return "–";
  try {
    return new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short",
      hour: "2-digit", minute: "2-digit", timeZoneName: "short" }).format(new Date(t));
  } catch {
    return new Date(t).toLocaleString();
  }
}

export const safeUrl = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : undefined);

export function todayInJakarta(): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  } catch {
    return ymd(new Date());
  }
}
