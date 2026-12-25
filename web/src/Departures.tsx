import { createMemo, For, Show } from "solid-js";
import { type Klass, type Schedule, type Trip, dayKey, noteParts, shortName, summarise } from "./data";
import { WEEKDAYS, dayRange, dayShort, formatIDR, isoParts, parseYMD, plural, safeUrl, zoneLabel } from "./format";

/* ---------- 7-day strip: bookable count per day, tap to filter ---------- */
export function DayStrip(props: { days: string[]; list: Schedule[]; today: string; selected: string; onSelect: (d: string) => void }) {
  const cells = createMemo(() => props.days.map(day => {
    const dl = props.list.filter(s => dayKey(s) === day);
    const nb = dl.filter(s => s.match_available === true).length;
    const d = parseYMD(day)!;
    return { day, total: dl.length, nb, wd: WEEKDAYS[d.getUTCDay()], num: d.getUTCDate(),
      kind: !dl.length ? "none" : nb ? "ok" : "no" };
  }));
  return (
    <ol class="strip" aria-label="Days">
      <For each={cells()}>
        {c => (
          <li>
            <button type="button" class={["cell", `cell-${c.kind}`, { today: c.day === props.today }]}
              aria-pressed={props.selected === c.day ? "true" : "false"} onClick={() => props.onSelect(c.day)}
              aria-label={`${dayShort(c.day)}: ${c.total ? `${c.nb} of ${c.total} bookable` : "nothing published"}`}>
              <span class="cell-wd" aria-hidden="true">{c.day === props.today ? "Today" : c.wd}</span>
              <span class="cell-num" aria-hidden="true">{c.num}</span>
              <span class="cell-n" aria-hidden="true">{c.total ? c.nb : "·"}</span>
            </button>
          </li>
        )}
      </For>
    </ol>
  );
}

/* ---------- routes, failed checks and "not sold here" notes ---------- */
export function TripNotes(props: { trip: Trip; provider: string }) {
  const keep = (k: string) => props.provider === "all" || props.provider === k;
  const errors = () => Object.keys(props.trip.errors).filter(keep);
  const notes = () => Object.keys(props.trip.notes).filter(keep);
  // A route whose provider has a note is named by that note already.
  const routes = () => props.trip.routes.filter(r => keep(r.provider) && !props.trip.notes[r.provider]);
  return (
    <div class="notes">
      <Show when={routes().length}>
        <p class="muted small routes">
          <For each={routes()}>
            {(r, i) => <><Show when={i()}>{" · "}</Show><span title={shortName(r.provider)}>{r.label || "?"}</span></>}
          </For>
        </p>
      </Show>
      <For each={errors()}>
        {k => (
          <details class="note note-warn">
            <summary>⚠ {shortName(k)} check failed</summary>
            <p>{props.trip.errors[k]}</p>
          </details>
        )}
      </For>
      <For each={notes()}>
        {k => (
          <For each={noteParts(props.trip.notes[k], true)}>
            {part => <p class="note" title={props.trip.notes[k]}>ⓘ {part}</p>}
          </For>
        )}
      </For>
    </div>
  );
}

/* ---------- departures grouped by day ---------- */
type DayBlock = { key: string; kind: "day"; day: string; all: Schedule[]; vis: Schedule[] };
type EmptyBlock = { key: string; kind: "empty"; from: string; to: string };
type Block = DayBlock | EmptyBlock;

export function DepartureList(props: {
  list: Schedule[]; days: string[]; allDays: boolean; today: string; pass: (s: Schedule) => boolean;
  failed: boolean; onReset: () => void;
}) {
  const blocks = createMemo<Block[]>(() => {
    const byDay: Record<string, Schedule[]> = {};
    for (const s of props.list) (byDay[dayKey(s)] ||= []).push(s);
    const days = props.days.slice();
    if (props.allDays) for (const k of Object.keys(byDay)) if (!days.includes(k)) days.push(k);
    days.sort();
    const out: Block[] = [];
    let run: string[] = [];
    const flush = () => {
      if (run.length) out.push({ key: "e" + run[0], kind: "empty", from: run[0], to: run[run.length - 1] });
      run = [];
    };
    for (const day of days) {
      const all = byDay[day] || [];
      if (!all.length) { run.push(day); continue; }
      flush();
      out.push({ key: "d" + day, kind: "day", day, all, vis: all.filter(props.pass) });
    }
    flush();
    return out;
  });

  return (
    <div class="days">
      <For each={blocks()} keyed={b => b.key}>
        {b => (
          <Show when={b().kind === "day"}
            fallback={<EmptyRun block={b() as EmptyBlock} failed={props.failed} />}>
            <DaySection block={b() as DayBlock} today={props.today} onReset={props.onReset} />
          </Show>
        )}
      </For>
    </div>
  );
}

function EmptyRun(props: { block: EmptyBlock; failed: boolean }) {
  return (
    <p class="day-empty muted">
      <span>{dayRange(props.block.from, props.block.to)}</span>
      <span>Nothing published yet{props.failed ? " (a check failed)" : ""}</span>
    </p>
  );
}

function DaySection(props: { block: DayBlock; today: string; onReset: () => void }) {
  const nb = () => props.block.all.filter(s => s.match_available === true).length;
  return (
    <section class="day">
      <h2 class="day-head">
        <span>{dayShort(props.block.day)}<Show when={props.block.day === props.today}> <span class="tag tag-today">Today</span></Show></span>
        <span class="muted">{nb()}/{props.block.all.length} bookable</span>
      </h2>
      <Show when={props.block.vis.length} fallback={
        <p class="muted small hidden-row">
          {plural(props.block.all.length, "departure")} hidden by filters · <button type="button" class="linklike" onClick={() => props.onReset()}>Show all</button>
        </p>
      }>
        <ul class="rows">
          <For each={props.block.vis} keyed={s => s.id}>{s => <Row s={s()} />}</For>
        </ul>
      </Show>
    </section>
  );
}

/* ---------- one departure: compact row, tap to expand ---------- */
function Row(props: { s: Schedule }) {
  const sum = createMemo(() => summarise(props.s));
  const dep = createMemo(() => isoParts(props.s.departure));
  const sub = () => {
    const s = props.s;
    const bits = [shortName(s.provider)];
    if (s.ship) bits.push(s.ship);
    return bits.join(" · ");
  };
  const trip = () => {
    const s = props.s;
    const arr = isoParts(s.arrival);
    const ports = [s.origin_port, s.destination_port].filter(Boolean).join(" → ");
    const parts: string[] = [];
    if (ports) parts.push(ports);
    if (arr) parts.push(`arrives ${arr.date !== dep()?.date ? dayShort(arr.date) + " " : ""}${arr.time} ${zoneLabel(arr.offset)}`);
    return parts.join(" · ");
  };
  const isCheckin = () => props.s.provider === "ferizy" || props.s.provider === "ferizycom";
  return (
    <li class={["row", sum().ok ? "is-ok" : "is-no", { stale: !!props.s.stale }]}>
      <details>
        <summary>
          <span class="r-time">
            <time datetime={props.s.departure || undefined} title={props.s.departure_text || undefined}>{dep()?.time ?? "??:??"}</time>
            <small>{dep() ? zoneLabel(dep()!.offset) : ""}</small>
          </span>
          <span class="r-main">
            <span class="r-status">{sum().status}</span>
            <span class="r-sub muted">
              {sub()}
              <Show when={props.s.stale}> <span class="tag tag-stale">stale</span></Show>
            </span>
          </span>
          <span class="r-price">{sum().price != null ? formatIDR(sum().price) : ""}</span>
          <svg class="r-chev" viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M7 5l5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </summary>
        <div class="r-more">
          <p class="muted small">{isCheckin() ? "Check-in slot" : "Departure"}{trip() ? " · " + trip() : ""}</p>
          <Show when={sum().mine.length}>
            <ul class="cls"><For each={sum().mine}>{c => <ClassLine c={c} mine />}</For></ul>
          </Show>
          <Show when={sum().others.length}>
            <details class="others">
              <summary class="muted small">{sum().others.length} other class{sum().others.length === 1 ? "" : "es"}</summary>
              <ul class="cls"><For each={sum().others}>{c => <ClassLine c={c} />}</For></ul>
            </details>
          </Show>
          <Show when={safeUrl(props.s.booking_url)}>
            {u => (
              <a class={["book", { primary: sum().ok }]} href={u()} target="_blank" rel="noopener noreferrer">
                Book on {shortName(props.s.provider)} <span aria-hidden="true">↗</span>
              </a>
            )}
          </Show>
        </div>
      </details>
    </li>
  );
}

function ClassLine(props: { c: Klass; mine?: boolean }) {
  const ok = () => props.c.available === true;
  const status = () => {
    const c = props.c;
    const st = c.status || (ok() ? "available" : "unavailable");
    return typeof c.quota === "number" && !/\d/.test(st) ? `${st} · ${c.quota}` : st;
  };
  return (
    <li class={{ mine: !!props.mine }}>
      <span class="c-name">{props.c.name || "Unnamed class"}</span>
      <span class={["c-st", ok() ? "t-ok" : "t-no"]}>{status()}</span>
      <span class="c-price">{formatIDR(props.c.price)}</span>
    </li>
  );
}
