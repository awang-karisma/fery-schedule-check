import { createMemo, For, onSettled, Show } from "solid-js";
import { type Health, type Snapshot, providerHealth, shortName } from "./data";
import { formatLocal, relTime, safeUrl, tsMs } from "./format";

export function Rel(props: { ts: unknown; now: number; class?: string }) {
  return (
    <time class={props.class} datetime={isNaN(tsMs(props.ts)) ? undefined : new Date(tsMs(props.ts)).toISOString()}
      title={formatLocal(props.ts)}>
      {relTime(props.ts, props.now)}
    </time>
  );
}

const WORDS: Record<Health, string> = { ok: "OK", warn: "Partly failed", error: "Failed" };

// Header status: one dot for overall health + data age; tap for per-site details.
export function StatusButton(props: { data: Snapshot | null; now: number; loading: boolean; onRefresh: () => void }) {
  let box: HTMLDetailsElement | undefined;
  onSettled(() => {
    const close = (e: Event) => { if (box?.open && !box.contains(e.target as Node)) box.open = false; };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && box?.open) box.open = false; };
    document.addEventListener("click", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("click", close); document.removeEventListener("keydown", esc); };
  });

  const providers = createMemo(() => Object.entries(props.data?.providers || {}).map(([key, p]) => ({ key, p: p || {}, st: providerHealth(p || {}) })));
  const worst = createMemo<Health>(() => {
    const s = providers().map(x => x.st);
    return s.includes("error") ? "error" : s.includes("warn") ? "warn" : "ok";
  });
  const lastRun = () => {
    const d = props.data;
    const lr = d?.last_run && typeof d.last_run === "object" ? d.last_run : null;
    return { at: lr?.at ?? d?.generated_at, url: safeUrl(lr?.url), num: lr?.run_number };
  };

  return (
    <div class="status">
      <Show when={props.data}>
        <details class="health" ref={el => (box = el)}>
          <summary aria-label={`Data status: ${WORDS[worst()]}, updated ${relTime(lastRun().at, props.now)}`}>
            <span class={["dot", `dot-${worst()}`]} aria-hidden="true" />
            <Rel ts={lastRun().at} now={props.now} />
          </summary>
          <div class="pop">
            <ul class="pop-list">
              <For each={providers()}>
                {x => (
                  <li>
                    <p class="pop-row">
                      <span class={["dot", `dot-${x.st}`]} aria-hidden="true" />
                      <Show when={safeUrl(x.p.url)} fallback={<strong>{shortName(x.key)}</strong>}>
                        {u => <a href={u()} target="_blank" rel="noopener noreferrer"><strong>{shortName(x.key)}</strong></a>}
                      </Show>
                      <span class="sr">{WORDS[x.st]}</span>
                      <Rel class="muted" ts={x.p.fetched_at} now={props.now} />
                    </p>
                    <Show when={x.p.error}>
                      <p class={["pop-err", `t-${x.st}`]}>{String(x.p.error)}</p>
                    </Show>
                    <Show when={x.st === "error"}>
                      <p class="muted small">Last OK <Rel ts={x.p.last_success_at} now={props.now} /></p>
                    </Show>
                  </li>
                )}
              </For>
            </ul>
            <p class="muted small">
              Checked every 10 min
              <Show when={lastRun().url}>
                {u => <> · <a href={u()} target="_blank" rel="noopener noreferrer">run {lastRun().num ? `#${lastRun().num}` : ""}</a></>}
              </Show>
            </p>
          </div>
        </details>
      </Show>
      <button type="button" class={["icon-btn", { spin: props.loading }]} disabled={props.loading}
        onClick={() => props.onRefresh()} aria-label="Refresh data" title="Refresh">
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v4h-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>
  );
}
