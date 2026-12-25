import { createMemo, createSignal, For, Show } from "solid-js";
import { type ChangeEvent, type ChangeItem, shortName } from "./data";
import { formatIsoWall, tsMs } from "./format";
import { Rel } from "./Status";

const SHOWN = 5;
const GROUPS = [["added", "New"], ["removed", "Gone"], ["changed", "Changed"]] as const;

export function Changes(props: {
  list: ChangeEvent[]; error: string | null; missing: boolean; now: number;
  tripLabel: (id: string) => string; legacy: boolean;
}) {
  const [all, setAll] = createSignal(false);
  const sorted = createMemo(() =>
    props.list.filter(e => e && typeof e === "object").slice().sort((a, b) => (tsMs(b.at) || 0) - (tsMs(a.at) || 0)));
  const shown = () => (all() ? sorted() : sorted().slice(0, SHOWN));

  return (
    <details class="changes">
      <summary>
        <span>Recent changes</span>
        <Show when={sorted().length}>
          <span class="muted small">· <Rel ts={sorted()[0].at} now={props.now} /></span>
        </Show>
      </summary>
      <Show when={sorted().length} fallback={
        <p class="muted small">{props.error ? `Couldn't load changes: ${props.error}` : "No changes recorded yet."}</p>
      }>
        <ol class="ch-list">
          <For each={shown()}>
            {ev => {
              const items = () => GROUPS.flatMap(([k, label]) => (ev[k] || []).map(it => ({ label, kind: k, it: it || {} as ChangeItem })));
              return (
                <li>
                  <details class="ch">
                    <summary>
                      <Rel class="muted ch-time" ts={ev.at} now={props.now} />
                      <span>{ev.summary || ""}</span>
                    </summary>
                    <ul class="ch-items">
                      <For each={items()}>
                        {x => (
                          <li>
                            <span class={["ch-kind", `ch-${x.kind}`]}>{x.label}</span>{" "}
                            <Show when={x.it.trip != null && !props.legacy}>
                              <span class="muted">{props.tripLabel(String(x.it.trip))} · </span>
                            </Show>
                            {shortName(x.it.provider || "?")} · {formatIsoWall(x.it.departure)}
                            <Show when={x.it.ship}>{" · " + x.it.ship}</Show>
                            <Show when={x.it.details?.length}>
                              <ul class="ch-lines muted"><For each={x.it.details}>{d => <li>{String(d)}</li>}</For></ul>
                            </Show>
                          </li>
                        )}
                      </For>
                    </ul>
                  </details>
                </li>
              );
            }}
          </For>
        </ol>
        <Show when={sorted().length > SHOWN}>
          <button type="button" class="linklike small" onClick={() => setAll(v => !v)}>
            {all() ? "Show fewer" : `Show all ${sorted().length}`}
          </button>
        </Show>
      </Show>
    </details>
  );
}
