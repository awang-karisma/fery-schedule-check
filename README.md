# ferry-check

Watches ferry ticket availability on **alp.co.id**, **ferizy.com** and **trip.ferizy.com** every 10 minutes
in GitHub Actions. It notifies you (Pushover, Discord, Slack or any webhook) when the schedule changes, keeps the
scraped data on a separate `data` branch, and publishes a GitHub Pages site with the next 7
days of departures.

Everything runs over plain HTTP from Python, with no browser:

| Provider | Source | Login |
| --- | --- | --- |
| ALP | public route pages `alp.co.id/lintasan/<origin>-ke-<destination>-<id>` (status and price per class) | not needed |
| Ferizy | the search form's JSON endpoints on ferizy.com (Ketapang, Gilimanuk, Merak, Bakauheni, Ciwandan): hourly check-in slots with quota, plus the fare, which also rejects a vehicle class the crossing does not carry | not needed |
| Ferizy Trip | the signed JSON API behind trip.ferizy.com (every other ASDP port): check-in slots and quota per class for your party | not needed |

ferizy.com and trip.ferizy.com are separate ASDP systems: ferizy.com's port list ends with
"Pelabuhan Lainnya", a link to trip.ferizy.com. Ferizy Trip's API gateway sits behind a WAF that rejects plain Python HTTP clients, so requests
go through [`curl_cffi`](https://github.com/lexiforest/curl_cffi) with a browser TLS
fingerprint.

## How a run works

1. Fetch every provider for the 7-day window (all departure or check-in times).
2. Compare with `schedules.json` on the `data` branch.
3. **Notify only when the schedule differs.** That means a departure appeared or disappeared,
   a relevant class flipped availability, its status or price changed, or "your party can book
   this" changed. Raw quota numbers moving, departures passing, or the window rolling
   forward do not notify.
4. If the scraped data changed in any way (quotas included), commit it to `data` and redeploy
   Pages. If nothing changed, nothing is committed or deployed.
5. If a provider fails, its last known schedules stay on the page marked *stale*, and the
   failure never counts as "schedules removed".

## Setup

1. Push this repository to GitHub, including `.github/workflows`.
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
3. Make sure nothing blocks pushes to `data`. The workflow pushes with the built-in
   `GITHUB_TOKEN` (`permissions: contents: write` in `check.yml`), so it needs no personal
   token. Exclude `data` from any ruleset or branch protection that matches it. In an
   organization that forces read-only workflow permissions, an admin must allow write under
   **Settings → Actions → General → Workflow permissions**.
4. Add the settings below under **Settings → Secrets and variables → Actions**. Plain
   settings (marked *variable*) go on the **Variables** tab, where you can see their current
   values. Sensitive ones (marked *secret*) go on the **Secrets** tab. Use the repository
   tabs, not an environment: the check job declares no environment.
5. Run **Actions → Ferry ticket check → Run workflow** once. The first run creates the `data`
   branch and sends one notification listing everything it found.

A minimal setup is two variables, `TRIPS` (e.g. `Banyuwangi - Bali; Bali - Lombok`) and
`VEHICLE_CLASS` (or none for foot passengers), plus one notification secret such as
`DISCORD_WEBHOOK_URL`.

Every *variable* setting is also read from a secret of the same name, so older setups that
keep everything in secrets still work. When both exist, the variable wins. Variable values
appear in the run log; secrets are masked.

### Settings: trip

All are *variables* except `FERIZY_EMAIL`, which is a *secret*.

| Name | Example | Notes |
| --- | --- | --- |
| `TRIPS` | `Banyuwangi - Bali; Bali - Lombok` | One or more trips, separated by `,`, `;` or new lines. Write each as `Origin - Destination` (`>`, `->`, `→` and `to` work too), using locations from the list below. The checker maps each one to every provider's own routes. |
| `ORIGIN`, `DESTINATION` | `Banyuwangi`, `Lombok` | Shortcut for a single trip, used when `TRIPS` is empty |
| `VEHICLE_CLASS` | `IVA` | A code from the table below. Empty means foot passengers only. |
| `PASSENGERS_ADULT` / `_CHILD` / `_INFANT` | `2` / `0` / `0` | Default 1 / 0 / 0 |
| `PASSENGER_CLASS` | `Eco` | Optional: only adult ticket types whose name contains this text |
| `PROVIDERS` | `alp,ferizycom,ferizy` | Default: all three (`alp`, `ferizycom` = ferizy.com, `ferizy` = trip.ferizy.com). A provider that does not sell a trip is skipped for that trip. |
| `WINDOW_DAYS` | `7` | Days shown and checked, starting today |
| `FERIZY_EMAIL` | | *Secret.* Optional: sent in the Ferizy Trip schedule query, like the website does when logged in |

#### Locations

Use a name from the **Location** column (case does not matter). It checks every port listed
next to it, at every provider that sells the trip. A port name (for example `Ketapang`,
`Padang Bai` or `Lembar`) checks only that port. Every route, port to port, is in
[docs/routes.md](docs/routes.md).

The providers are three booking systems:
- **ALP** (alp.co.id, key `alp`).
- **Ferizy** (ferizy.com, key `ferizycom`): ASDP's main crossings, Ketapang ⇄ Gilimanuk,
  Merak ⇄ Bakauheni and Ciwandan → Wika Beton.
- **Ferizy Trip** (trip.ferizy.com, key `ferizy`): every other ASDP port.

<!-- BEGIN locations (generated: catalog --update-docs) -->
| Location | ALP | Ferizy Trip | Ferizy |
| --- | --- | --- | --- |
| Adonara |  | Adonara |  |
| Ambon |  | Galala, Hunimua |  |
| Ampana |  | Ampana |  |
| Babang |  | Babang |  |
| Bahaur |  | Bahaur |  |
| Bajoe |  | Bajoe |  |
| Bakalang |  | Bakalang |  |
| Bali |  | Celukan Bawang, Padang Bai | Gilimanuk |
| Balikpapan |  | Balikpapan, Kariangau |  |
| Banda Aceh |  | Ulee Lheue |  |
| Bangka |  | Tanjung Kalian |  |
| Banyuwangi | Banyuwangi | Tanjung Wangi | Ketapang |
| Baranusa |  | Baranusa |  |
| Batam |  | Telaga Punggur |  |
| Batang Dua |  | Batang Dua |  |
| Batulicin |  | Batulicin |  |
| Baubau |  | Baubau |  |
| Bawean |  | Bawean |  |
| Biak |  | Biak |  |
| Bintan |  | Tanjung Uban |  |
| Bitung | Bitung | Bitung |  |
| Bulukumba |  | Bira |  |
| Calang |  | Calang |  |
| Cilegon | Cilegon |  | Ciwandan, Merak |
| Dabo |  | Dabo |  |
| Flores |  | Aimere, Ende, Labuan Bajo, Larantuka |  |
| Garongkong |  | Garongkong |  |
| Gorontalo |  | Gorontalo |  |
| Gresik |  | Gresik |  |
| Hansisi |  | Hansisi |  |
| Jampea |  | Jampea |  |
| Jepara |  | Jepara |  |
| Kalabahi |  | Kalabahi |  |
| Kangean |  | Kangean |  |
| Karimun Jawa |  | Karimun Jawa |  |
| Kayoa |  | Kayoa |  |
| Kendari |  | Kendari |  |
| Kolaka |  | Kolaka |  |
| Kuala Tungkal |  | Kuala Tungkal |  |
| Kupang |  | Kupang |  |
| Lampung | Lampung |  | Bakauheni, Wika Beton |
| Langara |  | Langara |  |
| Letung |  | Letung |  |
| Lewoleba |  | Lewoleba |  |
| Lombok | Lombok | Kayangan, Lembar, Peltra Lembar |  |
| Madura |  | Kalianget, Kamal |  |
| Makassar | Makassar |  |  |
| Makian |  | Makian |  |
| Mamuju |  | Mamuju |  |
| Manokwari |  | Manokwari |  |
| Matak |  | Matak |  |
| Melonguane |  | Melonguane |  |
| Mengkapan |  | Mengkapan |  |
| Moti |  | Moti |  |
| Nabire |  | Nabire |  |
| Naikliu |  | Naikliu |  |
| Namlea |  | Namlea |  |
| Ndao |  | Ndao |  |
| Nias |  | Gunungsitoli |  |
| Nunukan |  | Nunukan |  |
| Nusa Penida |  | Nusa Penida |  |
| Paciran |  | Paciran |  |
| Padang |  | Padang |  |
| Pagimana |  | Pagimana |  |
| Palembang |  | Tanjung Api Api |  |
| Patimban |  | Patimban |  |
| Penajam |  | Penajam |  |
| Pontianak |  | Dwikora Pontianak |  |
| Probolinggo |  | Probolinggo |  |
| Pulau Rinca |  | Pulau Rinca |  |
| Pura |  | Pura |  |
| Raas |  | Raas |  |
| Raijua |  | Raijua |  |
| Rote |  | Rote |  |
| Rum |  | Rum |  |
| Sabang |  | Balohan |  |
| Sabu |  | Sabu |  |
| Samosir |  | Ambarita |  |
| Sapudi |  | Sapudi |  |
| Sebawang |  | Sebawang |  |
| Selayar |  | Pamatata |  |
| Sibolga |  | Sibolga |  |
| Sidangole |  | Sidangole |  |
| Sinabang |  | Sinabang |  |
| Situbondo |  | Jangkar |  |
| Siwa |  | Siwa |  |
| Sofifi | Sofifi | Sofifi |  |
| Solor |  | Solor |  |
| Sumba |  | Waikelo, Waingapu |  |
| Sumbawa |  | Pototano, Sape |  |
| Surabaya | Surabaya | Ujung |  |
| Tambelan |  | Tambelan |  |
| Tanjung Balai Karimun |  | Tanjung Balai Karimun |  |
| Tanjung Serdang |  | Tanjung Serdang |  |
| Tarakan |  | Tarakan |  |
| Teluk Gurita |  | Teluk Gurita |  |
| Ternate | Ternate | Bastiong, Ternate |  |
| Toba |  | Ajibata |  |
| Tobelo |  | Tobelo |  |
| Toli Toli |  | Toli Toli |  |
| Tua Pejat |  | Tua Pejat |  |
| Waara |  | Waara |  |
| Waipirit |  | Waipirit |  |
| Waiwerang |  | Waiwerang |  |
| Wakai |  | Wakai |  |
<!-- END locations -->

Not every pair is a route: the run stops with a clear error if no provider sells a trip.

**Several trips** share the passengers and vehicle class. Each trip gets its own section on
the page and its own notification when it changes. If one trip fails (for example because
the route does not carry your vehicle class), the page shows the error on that trip. The
other trips keep updating, and the failed trip keeps its last known data, marked stale.
Example: Banyuwangi → Bali is Ketapang → Gilimanuk on Ferizy plus Tanjung Wangi → Celukan
Bawang on Ferizy Trip. Over Christmas and New Year 2026 the latter is a free crossing for
trucks only (`VB`), so for `VEHICLE_CLASS=IVA` that route shows an error while Ketapang →
Gilimanuk keeps updating.

#### Vehicle classes (`VEHICLE_CLASS`)

| Code | Vehicle |
| --- | --- |
| `I` | Bicycle |
| `II` | Motorcycle under 500 cc |
| `III` | Motorcycle 500 cc or more, three-wheeler |
| `IVA` | Car, jeep, MPV up to 5 m (passenger) |
| `IVB` | Pickup or small box truck up to 5 m (goods) |
| `VA` | Minibus 5–7 m (passenger) |
| `VB` | Truck 5–7 m (goods) |
| `VIA` | Bus 7–10 m (passenger) |
| `VIB` | Truck 7–10 m (goods) |
| `VII` | Tractor-trailer or tanker 10–12 m |
| `VIII` | Tractor-trailer or tanker 12–16 m |
| `IX` | Tractor-trailer over 16 m, heavy equipment |

`IV A`, `iv-a` and `Gol IV A` are accepted too. `IV` alone is rejected because it does not say
passenger or goods.

### Settings: notifications

Pick channels with the variable `NOTIFY_TYPE` (comma-separated: `pushover`, `discord`, `slack`, `webhook`).
Leave it empty to use every channel whose secrets are set, or set `none` to turn notifications
off. Notifications are only sent when the schedule differs from the stored one.

| Channel | Secrets (variables in italics) |
| --- | --- |
| `pushover` | `PUSHOVER_WEBHOOK_URL`, or `PUSHOVER_TOKEN` + `PUSHOVER_USER` (optional variables *`PUSHOVER_DEVICE`*, *`PUSHOVER_PRIORITY`*) |
| `discord` | `DISCORD_WEBHOOK_URL` (channel settings → Integrations → Webhooks) |
| `slack` | `SLACK_WEBHOOK_URL` (incoming webhook; Mattermost works too) |
| `webhook` | `WEBHOOK_URL`, optional `WEBHOOK_HEADERS` as JSON, e.g. `{"Authorization": "Bearer …"}` |

Other variables:
- `NOTIFY_ON_PROVIDER_ERROR`: also notify when a provider starts or stops failing (default `false`).
- `NOTIFY_QUOTA_BELOW`: also notify when a departure's remaining quota (Ferizy, Ferizy Trip) drops
  below this number, e.g. `20`. Once per drop: it notifies again only after the quota has gone back
  up to the number or above. Quota changes are otherwise never notified (default `0`, off).
- `PAGES_URL`: the link in notifications (default `https://<owner>.github.io/<repo>/`).

**Message wording and payloads are files, not secrets:** edit `templates/notify/*.json` and push.
See [templates/README.md](templates/README.md) for the placeholders. A typo in a template
stops the run before anything is fetched. A channel that fails to deliver turns the run red,
but the data is still saved.

Invalid settings stop the run with an error that lists the valid values. Check the run log
under Actions.

## Workflows

- `check.yml` checks, commits to `data` and deploys Pages only when the data changed. It has no
  GitHub schedule (GitHub delays or skips scheduled runs); an external timer starts it, see below.
  **Actions → Ferry ticket check → Run workflow** starts it by hand.
- `pages.yml` redeploys the site when `web/` or `src/` changes on `main`, using the existing data.
- `tests.yml` runs the tests.

### Running every 10 minutes

A Cloudflare Worker with a Cron Trigger calls GitHub's workflow dispatch API (free plan is enough):

1. Create a fine-grained GitHub token for this repository only, with **Actions: Read and write**.
2. In Cloudflare, **Workers & Pages → Create → Create Worker** (start from "Hello World", not
   "Import a repository"), then replace the code with the script below and deploy.
3. Worker **Settings → Variables and Secrets**: add the secret `GITHUB_TOKEN`.
4. Worker **Settings → Trigger events → Cron Triggers**: add `*/10 * * * *`.
5. Optional: **Settings → Observability → Workers Logs** on, to see each dispatch's status.

```js
export default {
  async scheduled(event, env, ctx) {
    const res = await fetch(
      "https://api.github.com/repos/<owner>/<repo>/actions/workflows/check.yml/dispatches",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "ferry-check-cron", // required by GitHub
        },
        body: JSON.stringify({ ref: "main" }),
      }
    );
    const body = await res.text();
    console.log("github dispatch", res.status, body || "(empty)");
    if (!res.ok) throw new Error(`dispatch failed: ${res.status} ${body}`);
  },
};
```

A 204 means the run was started. 401 is a wrong or expired token; 403 or 404 a token without
access to the repository or the Actions permission. Runs queue (the workflow allows one at a
time), so an occasional overlap with a manual run is harmless. When the token expires the checks
stop silently: renew it before then.

All logic lives in the Python package. The workflows build the front end
(`pnpm --dir web build`), install the package and call `python -m ferry_check …`.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest

# fetch and print, write nothing
TRIPS="Banyuwangi - Bali; Bali - Lombok" PASSENGERS_ADULT=2 VEHICLE_CLASS=IVA \
  .venv/bin/python -m ferry_check probe

# list routes; re-download them from all three sites, then regenerate the README location
# table and docs/routes.md (commit routes.json, README.md and docs/routes.md)
.venv/bin/python -m ferry_check catalog
.venv/bin/python -m ferry_check catalog --refresh
.venv/bin/python -m ferry_check catalog --update-docs

# front end (SolidJS 2 + Vite, Node 22.12+ and pnpm): build it before `run` or `build-site`,
# which copy web/dist into the site
pnpm --dir web install
pnpm --dir web dev            # http://localhost:5173/?sample=1 shows the sample data
pnpm --dir web build          # -> web/dist
pnpm --dir web typecheck

# full run into a plain folder (no git), then preview the site
... .venv/bin/python -m ferry_check run --no-git --data-dir /tmp/fc-data --site-dir /tmp/fc-site
python -m http.server -d /tmp/fc-site 8000
```

Layout:

```
src/ferry_check/
  cli.py           entry point: run / build-site / probe
  config.py        environment → Config
  pipeline.py      fetch → merge → diff → store → notify
  catalog/         routes.json (every provider's routes) + locations.py (names you type) + docs.py
  providers/       alp.py, ferizycom.py (+ ferizycom_api.py), ferizy.py (+ ferizy_api.py signing client), base.py
  diff.py          what counts as a schedule difference
  snapshot.py      schedules.json / changes.json content
  store.py         data-branch files
  gitdata.py       data branch as an orphan git worktree
  site.py          Pages site assembly
  notify/          channels (Pushover, Discord, Slack, webhook) rendered from templates
templates/notify/  editable notification templates (JSON)
web/               Pages front end: SolidJS 2 + Vite (src/), built to web/dist; `?sample=1` loads public/sample
docs/data-schema.md
```

## Notes

- **Cost:** a run takes about 1–2 minutes, mostly Ferizy Trip's one quota request per slot (about
  90 a week on busy routes). ferizy.com needs about 10 requests per route and service (one
  per day plus a fare check). That is free on a public repository. On a private repository, 144 runs
  a day exceed the free Actions minutes, and Pages on private repositories needs a paid plan.
- On public repositories GitHub disables scheduled workflows after 60 days without repository
  activity. Re-enable the workflow in the Actions tab if that happens.
- The Pages site and the `data` branch show your route and party size publicly on a public
  repository. Credentials stay in secrets and are never written to the data.
- ALP shows only a status per class ("Tersedia"), not seat counts, so the party size there only
  decides which classes are needed (vehicle passengers beyond its free drivers need adult tickets).
