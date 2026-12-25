# Data branch schema

The `data` branch holds only scraped data. The GitHub Pages site reads these files.

## `schedules.json`: the current snapshot (overwritten each run)

```json
{
  "generated_at": "2026-12-25T15:00:00+07:00",
  "last_run": { "at": "2026-12-25T15:00:00+07:00", "run_number": "123",
                "url": "https://github.com/<owner>/<repo>/actions/runs/<id>" },
  "window": { "from": "2026-12-25", "to": "2026-12-31", "days": 7 },
  "query": {
    "trips": ["Banyuwangi → Bali", "Bali → Lombok"],
    "passengers": { "adult": 2, "child": 0, "infant": 0 },
    "vehicle_class": "IVA", "passenger_class": null
  },
  "trips": [
    { "id": "banyuwangi-bali", "label": "Banyuwangi → Bali", "origin": "Banyuwangi", "destination": "Bali",
      "routes": [ { "provider": "ferizycom", "label": "Ketapang → Gilimanuk" },
                  { "provider": "ferizy", "label": "Tanjung Wangi → Celukan Bawang" } ],
      "errors": {},
      "notes": { "ferizy": "Tanjung Wangi → Celukan Bawang: vehicle class IVA not offered (only GOL V B (Golongan V - Barang))" } },
    { "id": "bali-lombok", "label": "Bali → Lombok", "origin": "Bali", "destination": "Lombok",
      "routes": [ { "provider": "ferizy", "label": "Padang Bai → Lembar" } ], "errors": {}, "notes": {} }
  ],
  "providers": {
    "alp":    { "name": "ALP (alp.co.id)", "status": "ok", "error": null,
                "fetched_at": "2026-12-25T15:00:00+07:00", "last_success_at": "2026-12-25T15:00:00+07:00", "last_changed_at": "2026-12-25T15:00:00+07:00",
                "route": "Banyuwangi ke Lombok",
                "url": "https://alp.co.id/lintasan/banyuwangi-ke-lombok-63" },
    "ferizy": { "name": "Ferizy Trip (trip.ferizy.com)", "status": "error",
                "error": "HTTP 500 from api-gateway (blocked by WAF?)",
                "fetched_at": "2026-12-25T15:00:00+07:00", "last_success_at": "2026-12-25T11:00:05+07:00", "last_changed_at": "2026-12-25T11:00:05+07:00",
                "route": null, "url": "https://trip.ferizy.com/" }
  },
  "schedules": [
    {
      "id": "alp:01mabcrshhjs5b4cczzr4389t4",
      "provider": "alp",
      "route": "Banyuwangi ke Lombok",
      "origin_port": "Tanjung Wangi",
      "destination_port": "Gili Mas",
      "ship": "KM MUTIARA FERINDO II",
      "departure": "2026-12-25T10:00:00+07:00",
      "departure_text": "25 Des 2026 10:00 WIB",
      "arrival": "2026-12-25T21:00:00+08:00",
      "arrival_text": "25 Des 2026 21:00 WITA",
      "booking_url": "https://alp.co.id/ticket?action=add&schedule_uid=01mabcrshhjs5b4cczzr4389t4",
      "stale": false,
      "classes": [
        { "name": "Gol IV A: Sedan, Jeep dan sejenisnya", "status": "Tersedia",
          "available": true, "price": 1341000, "quota": null, "matches": true }
      ],
      "match_available": true,
      "trip": "banyuwangi-lombok"
    }
  ],
  "pages_note": null
}
```

- **Every time is ISO 8601 with a UTC offset**: fetch and run times (`generated_at`,
  `last_run.at`, `providers[*].fetched_at` / `last_success_at` / `last_changed_at`,
  `changes[*].at`) are written in WIB (+07:00). The browser parses them and shows them in the
  viewer's local time.
- `departure` / `arrival` are ISO 8601 in the port's local time with its offset (WIB +07,
  WITA +08, WIT +09): that is the time printed on the ticket. For Ferizy they are check-in
  slot times; `ship` and `arrival` are null there.
- `last_success_at`: last successful fetch of that provider. `last_changed_at`: last time
  that provider's data (quotas included) differed from the stored copy.
- `last_run` is the run that last wrote data. Runs that find no data change write and deploy nothing.
- `trips` lists the configured trips in order. Every schedule has `trip` (a trip `id`).
  `trips[*].errors` maps provider → error for routes of that trip that failed this run.
  `trips[*].notes` maps provider → routes of that trip that were checked fine but do not sell
  the requested ticket (e.g. a trucks-only route for `VEHICLE_CLASS=II`). Several are joined with `; `.
  A note is not a failure: the provider stays `ok` and no error notification is sent.
- Provider keys: `alp` (alp.co.id), `ferizycom` (ferizy.com: Ketapang, Gilimanuk, Merak,
  Bakauheni, Ciwandan) and `ferizy` (trip.ferizy.com: every other ASDP port). ferizy.com
  schedules are hourly check-in slots; `ship` holds the service (`Reguler`, `Express`) and
  the id is `ferizycom:<origin id>-<destination id>:<service id>:<date>T<HH:MM>`.
- `providers[*].status` is `"ok"` when at least one route worked (`error` may still describe
  failed trips), or `"error"` when all failed. On error, that provider's previous
  schedules are kept with `"stale": true`.
- `classes[*].quota` is a number when the provider reports it (Ferizy), else `null`.
- `classes[*].matches` is true when the class matches the configured vehicle or passenger class.
- `match_available` is true when every class the query needs is available, with enough quota
  where quota is known.
- Times are ISO 8601 with offset. Sort by `departure`.

## `changes.json`: the last 100 change events, newest first

```json
[
  { "at": "2026-12-25T15:00:00+07:00",
    "summary": "ALP: 1 new departure, 2 availability changes",
    "added":   [ { "id": "...", "provider": "alp", "departure": "...", "ship": "...", "match_available": true } ],
    "removed": [ { "id": "...", "provider": "alp", "departure": "...", "ship": "..." } ],
    "changed": [ { "id": "...", "provider": "alp", "departure": "...", "ship": "...",
                   "details": ["Gol IV A: Habis → Tersedia"] } ] }
]
```

## `history/YYYY-MM.jsonl`

One `changes.json` event per line, append-only, for a long-term record.
