import { createEffect, createMemo, createSignal, For, onSettled, Show } from "solid-js";
import {
  type ChangeEvent, type Filters, type Schedule, type Snapshot, type TimeSlot,
  DEFAULT_FILTERS, IS_SAMPLE, OTHER_TRIP, TIME_SLOTS,
  dayKey, fetchChanges, fetchSchedules, inTimeSlot, providerKeys, readHash,
  schedulesByTrip, shortName, getTrips, windowDays, writeHash
} from "./data";
import { plural, todayInJakarta } from "./format";
import { StatusButton } from "./Status";
import { DayStrip, DepartureList, TripNotes } from "./Departures";
import { Changes } from "./Changes";

const REFRESH_MS = 5 * 60 * 1000;
const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function App() {
  const [data, setData] = createSignal<Snapshot | null>(null);
  const [changes, setChanges] = createSignal<ChangeEvent[]>([]);
  const [changesMissing, setChangesMissing] = createSignal(false);
  const [schedErr, setSchedErr] = createSignal<string | null>(null);
  const [changesErr, setChangesErr] = createSignal<string | null>(null);
  const [loading, setLoading] = createSignal(false);
  const [now, setNow] = createSignal(Date.now());
  const [filters, setFilters] = createSignal<Filters>(readHash());
  const patch = (p: Partial<Filters>) => setFilters(f => ({ ...f, ...p }));

  let busy = false;
  let lastAttempt = 0;
  async function load() {
    if (busy) return;
    busy = true;
    lastAttempt = Date.now();
    setLoading(true);
    const [s, c] = await Promise.allSettled([fetchSchedules(), fetchChanges()]);
    if (s.status === "fulfilled") { setData(s.value); setSchedErr(null); } else setSchedErr(errMsg(s.reason));
    if (c.status === "fulfilled") { setChanges(c.value.list); setChangesMissing(c.value.missing); setChangesErr(null); }
    else setChangesErr(errMsg(c.reason));
    setNow(Date.now());
    setLoading(false);
    busy = false;
  }

  onSettled(() => {
    load();
    const poll = setInterval(load, REFRESH_MS);
    const tick = setInterval(() => setNow(Date.now()), 30_000);
    const onHash = () => setFilters(readHash());
    const onVis = () => {
      if (document.visibilityState === "visible" && Date.now() - lastAttempt > REFRESH_MS) load();
    };
    window.addEventListener("hashchange", onHash);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearInterval(poll);
      clearInterval(tick);
      window.removeEventListener("hashchange", onHash);
      document.removeEventListener("visibilitychange", onVis);
    };
  });

  /* ---------- derived ---------- */
  const trips = createMemo(() => getTrips(data()));
  const byTrip = createMemo(() => schedulesByTrip(data(), trips()));
  const days = createMemo(() => windowDays(data()));
  const today = createMemo(() => (now(), todayInJakarta()));
  const trip = createMemo(() => trips().find(t => t.id === filters().trip) || trips()[0] || null);
  // Providers that serve the selected trip (all known ones for legacy/other trips).
  const tripProviders = createMemo(() => {
    const t = trip();
    const all = providerKeys(data());
    if (!t || t.legacy || t.id === OTHER_TRIP || !t.routes.length) return all;
    const own = t.routes.map(r => r.provider);
    return all.filter(k => own.includes(k));
  });
  const provider = createMemo(() => (tripProviders().includes(filters().provider) ? filters().provider : "all"));
  const day = createMemo(() => {
    const d = filters().day;
    return d !== "all" && days().length && !days().includes(d) ? "all" : d;
  });
  const tripList = createMemo(() => {
    const t = trip();
    const list = t ? byTrip()[t.id] || [] : [];
    const p = provider();
    return p === "all" ? list : list.filter(s => s.provider === p);
  });
  const passesDetail = createMemo(() => {
    const f = filters();
    return (s: Schedule) =>
      (f.time === "all" || inTimeSlot(s, f.time)) && (!f.match || s.match_available === true);
  });
  const visibleCount = createMemo(() =>
    tripList().filter(s => (day() === "all" || dayKey(s) === day()) && passesDetail()(s)).length);
  const filtered = createMemo(() => filters().match || filters().time !== "all" || provider() !== "all" || day() !== "all");

  // Keep the URL in step with the effective filters, once data says which values are valid.
  createEffect(
    () => (data() ? { f: { ...filters(), trip: trip()?.id ?? "", provider: provider(), day: day() }, def: trips()[0]?.id ?? "" } : null),
    v => { if (v) writeHash(v.f, v.def); }
  );

  const multi = () => trips().length > 1;
  const title = () => (!multi() && trip() ? trip()!.label : "Ferry check");
  createEffect(() => title(), t => { document.title = t === "Ferry check" ? t : `${t} · Ferry check`; });

  const querySummary = () => {
    const q = data()?.query || {};
    const pax = q.passengers || {};
    const bits: string[] = [];
    const p: string[] = [];
    if (pax.adult) p.push(plural(pax.adult, "adult"));
    if (pax.child) p.push(pax.child === 1 ? "1 child" : `${pax.child} children`);
    if (pax.infant) p.push(plural(pax.infant, "infant"));
    bits.push(p.length ? p.join(", ") : "No passengers");
    bits.push(q.vehicle_class ? `Vehicle ${q.vehicle_class}` : "No vehicle");
    if (q.passenger_class) bits.push(q.passenger_class);
    return bits.join(" · ");
  };
  const failedProviders = createMemo(() => {
    const provs = data()?.providers || {};
    return Object.keys(provs).filter(k => provs[k]?.status === "error").map(shortName);
  });

  return (
    <>
      <header class="top wrap">
        <div class="top-text">
          <h1>{title()}</h1>
          <p class="muted">
            <Show when={data()}>{querySummary()}</Show>
            <Show when={IS_SAMPLE}><span class="tag">Sample</span></Show>
          </p>
        </div>
        <StatusButton data={data()} now={now()} loading={loading()} onRefresh={load} />
      </header>

      <div class="wrap alerts" role="status" aria-live="polite">
        <Show when={!loading() && schedErr()}>
          <p class="alert alert-error">⚠ {data() ? "Couldn't refresh. Showing earlier data." : schedErr()}</p>
        </Show>
        <Show when={failedProviders().length}>
          <p class="alert alert-warn">⚠ {failedProviders().join(", ")} failed on the last run. Data may be stale.</p>
        </Show>
        <Show when={data()?.pages_note}>{note => <p class="alert">{note()}</p>}</Show>
      </div>

      <Show when={data()} fallback={<p class="wrap empty">{schedErr() ? "No schedule data yet." : "Loading…"}</p>}>
        <Show when={multi()}>
          <nav class="tripbar" aria-label="Trips">
            <div class="wrap chips">
              <For each={trips()}>
                {t => {
                  const n = () => (byTrip()[t.id] || []).filter(s => s.match_available === true).length;
                  const on = () => trip()?.id === t.id;
                  return (
                    <button type="button" class={["chip", { on: on() }]} aria-pressed={on() ? "true" : "false"} onClick={() => patch({ trip: t.id })}>
                      <span>{t.label}</span>
                      <span class={["chip-n", { zero: n() === 0 }]} aria-label={`${n()} bookable`}>{n()}</span>
                    </button>
                  );
                }}
              </For>
            </div>
          </nav>
        </Show>

        <main class="wrap">
          <Show when={trip()}>
            {t => (
              <>
                <DayStrip days={days()} list={tripList()} today={today()} selected={day()}
                  onSelect={d => patch({ day: d === day() ? "all" : d })} />
                <TripNotes trip={t()} provider={provider()} />

                <div class="toolbar" role="group" aria-label="Filters">
                  <label class={["pill", "pill-toggle", { on: filters().match }]}>
                    <input type="checkbox" checked={filters().match} onChange={e => patch({ match: e.currentTarget.checked })} />
                    <span>Bookable</span>
                  </label>
                  <label class={["pill", { on: filters().time !== "all" }]}>
                    <span class="sr">Time of day</span>
                    <select onChange={e => patch({ time: e.currentTarget.value as Filters["time"] })}>
                      <option value="all" selected={filters().time === "all"}>Any time</option>
                      <For each={Object.keys(TIME_SLOTS) as TimeSlot[]}>
                        {k => <option value={k} selected={filters().time === k}>{TIME_SLOTS[k].label}</option>}
                      </For>
                    </select>
                  </label>
                  <Show when={tripProviders().length > 1}>
                    <label class={["pill", { on: provider() !== "all" }]}>
                      <span class="sr">Provider</span>
                      <select onChange={e => patch({ provider: e.currentTarget.value })}>
                        <option value="all" selected={provider() === "all"}>All sites</option>
                        <For each={tripProviders()}>
                          {k => <option value={k} selected={provider() === k}>{shortName(k)}</option>}
                        </For>
                      </select>
                    </label>
                  </Show>
                  <Show when={filtered()}>
                    <span class="count muted">{visibleCount()} of {tripList().length}</span>
                    <button type="button" class="reset" onClick={() => setFilters(f => ({ ...DEFAULT_FILTERS, trip: f.trip }))}>
                      Reset
                    </button>
                  </Show>
                </div>

                <DepartureList
                  list={tripList()} days={day() === "all" ? days() : [day()]} allDays={day() === "all"}
                  today={today()} pass={passesDetail()}
                  onReset={() => setFilters(f => ({ ...DEFAULT_FILTERS, trip: f.trip }))}
                  failed={failedProviders().length > 0} />
              </>
            )}
          </Show>
          <Show when={!trips().length}><p class="empty">No trips configured.</p></Show>

          <Changes list={changes()} error={changesErr()} missing={changesMissing()} now={now()}
            tripLabel={id => trips().find(t => t.id === id)?.label ?? id} legacy={!!trips()[0]?.legacy} />
        </main>
      </Show>

      <footer class="wrap foot muted">Confirm on the provider's site before booking.</footer>
    </>
  );
}
