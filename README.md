# ferry-check

Watches ferry ticket availability on **alp.co.id** and **trip.ferizy.com** every 10 minutes
in GitHub Actions. It notifies you (Pushover, Discord, Slack or any webhook) when the schedule changes, keeps the
scraped data on a separate `data` branch, and publishes a GitHub Pages site with the next 7
days of departures.

Everything runs over plain HTTP from Python, with no browser:

| Provider | Source | Login |
| --- | --- | --- |
| ALP | public route pages `alp.co.id/lintasan/<origin>-ke-<destination>-<id>` (status and price per class) | not needed |
| Ferizy | the signed JSON API behind trip.ferizy.com: check-in slots and quota per class for your party | not needed |

Ferizy's API gateway sits behind a WAF that rejects plain Python HTTP clients, so requests
go through [`curl_cffi`](https://github.com/lexiforest/curl_cffi) with a browser TLS
fingerprint.

## How a run works

1. Fetch every provider for the 7-day window (all departure or check-in times).
2. Compare with `schedules.json` on the `data` branch.
3. **Notify only when the schedule differs.** That means a departure appeared or disappeared,
   a relevant class flipped availability, its status or price changed, or "your party can book
   this" changed. Raw Ferizy quota numbers moving, departures passing, or the window rolling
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
4. Add the secrets below under **Settings → Secrets and variables → Actions**.
5. Run **Actions → Ferry ticket check → Run workflow** once. The first run creates the `data`
   branch and sends one notification listing everything it found.

A minimal setup is three secrets: `TRIPS` (e.g. `Banyuwangi - Bali; Bali - Lombok`),
`VEHICLE_CLASS` (or none for foot passengers) and one notification URL such as
`DISCORD_WEBHOOK_URL`.

### Secrets: trip

| Secret | Example | Notes |
| --- | --- | --- |
| `TRIPS` | `Banyuwangi - Bali; Bali - Lombok` | One or more trips, separated by `,`, `;` or new lines. Write each as `Origin - Destination` (`>`, `->`, `→` and `to` work too), using locations from the list below. The checker maps each one to every provider's own routes. |
| `ORIGIN`, `DESTINATION` | `Banyuwangi`, `Lombok` | Shortcut for a single trip, used when `TRIPS` is empty |
| `VEHICLE_CLASS` | `IVA` | A code from the table below. Empty means foot passengers only. |
| `PASSENGERS_ADULT` / `_CHILD` / `_INFANT` | `2` / `0` / `0` | Default 1 / 0 / 0 |
| `PASSENGER_CLASS` | `Eco` | Optional: only adult ticket types whose name contains this text |
| `PROVIDERS` | `alp,ferizy` | Default: both. A provider that does not sell a trip is skipped for that trip. |
| `WINDOW_DAYS` | `7` | Days shown and checked, starting today |
| `FERIZY_EMAIL` | | Optional: sent in the Ferizy schedule query, like the website does when logged in |

#### Locations

Use one of these names (case does not matter). An area name checks every port in it; a port
name (for example `Padang Bai` or `Lembar`) checks only that port. The full list of routes,
with the ports behind each name, is in [docs/routes.md](docs/routes.md).

- **ALP and Ferizy:** Banyuwangi ⇄ Lombok, Bitung ⇄ Ternate
- **ALP only:** Surabaya ⇄ Lombok, Surabaya ⇄ Makassar, Bitung ⇄ Sofifi, Cilegon ⇄ Lampung
- **Ferizy:** Adonara, Aimere, Ambon, Ampana, Babang, Bahaur, Bajoe, Bakalang, Bali, Balikpapan,
  Banda Aceh, Bangka, Banyuwangi, Baranusa, Batam, Batang Dua, Batulicin, Baubau, Bawean, Biak,
  Bintan, Bitung, Bulukumba, Calang, Dabo, Ende, Garongkong, Gorontalo, Gresik, Hansisi, Jampea,
  Jepara, Kalabahi, Kangean, Kariangau, Karimun Jawa, Kayoa, Kendari, Kolaka, Kuala Tungkal,
  Kupang, Labuan Bajo, Langara, Larantuka, Letung, Lewoleba, Lombok, Madura, Makian, Mamuju,
  Manokwari, Matak, Melonguane, Mengkapan, Moti, Nabire, Naikliu, Namlea, Ndao, Nias, Nunukan,
  Nusa Penida, Paciran, Padang, Pagimana, Palembang, Patimban, Penajam, Pontianak, Probolinggo,
  Pulau Rinca, Pura, Raas, Raijua, Rote, Rum, Sabang, Sabu, Samosir, Sapudi, Sebawang, Selayar,
  Sibolga, Sidangole, Sinabang, Situbondo, Siwa, Sofifi, Solor, Sumbawa, Surabaya, Tambelan,
  Tanjung Balai Karimun, Tanjung Serdang, Tarakan, Teluk Gurita, Ternate, Toba, Tobelo,
  Toli Toli, Tua Pejat, Waara, Waikelo, Waingapu, Waipirit, Waiwerang, Wakai

Not every pair is a route: the run stops with a clear error if no provider sells a trip.
Merak ⇄ Bakauheni and Ketapang ⇄ Gilimanuk are not sold on either site.

**Several trips** share the passengers and vehicle class. Each trip gets its own section on
the page and its own notification when it changes. If one trip fails (for example because
the route does not carry your vehicle class), the page shows the error on that trip. The
other trips keep updating, and the failed trip keeps its last known data, marked stale.
Example: Ferizy's only Banyuwangi → Bali route (Tanjung Wangi → Celukan Bawang) carries
trucks only (`VB`), so it shows an error for `VEHICLE_CLASS=IVA`.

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

### Secrets: notifications

Pick channels with `NOTIFY_TYPE` (comma-separated: `pushover`, `discord`, `slack`, `webhook`).
Leave it empty to use every channel whose secrets are set, or set `none` to turn notifications
off. Notifications are only sent when the schedule differs from the stored one.

| Channel | Secrets |
| --- | --- |
| `pushover` | `PUSHOVER_WEBHOOK_URL`, or `PUSHOVER_TOKEN` + `PUSHOVER_USER` (optional `PUSHOVER_DEVICE`, `PUSHOVER_PRIORITY`) |
| `discord` | `DISCORD_WEBHOOK_URL` (channel settings → Integrations → Webhooks) |
| `slack` | `SLACK_WEBHOOK_URL` (incoming webhook; Mattermost works too) |
| `webhook` | `WEBHOOK_URL`, optional `WEBHOOK_HEADERS` as JSON, e.g. `{"Authorization": "Bearer …"}` |

Other secrets:
- `NOTIFY_ON_PROVIDER_ERROR`: also notify when a provider starts or stops failing (default `false`).
- `PAGES_URL`: the link in notifications (default `https://<owner>.github.io/<repo>/`).

**Message wording and payloads are files, not secrets:** edit `templates/notify/*.json` and push.
See [templates/README.md](templates/README.md) for the placeholders. A typo in a template
stops the run before anything is fetched. A channel that fails to deliver turns the run red,
but the data is still saved.

Invalid settings stop the run with an error that lists the valid values. Check the run log
under Actions.

## Workflows

- `check.yml` runs at minutes 4, 14, …, 54 (cron `4-59/10`, off the busy top of the hour; GitHub
  may still delay scheduled runs). It checks, commits to `data` and deploys Pages only when the
  data changed.
- `pages.yml` redeploys the site when `web/` or `src/` changes on `main`, using the existing data.
- `tests.yml` runs the tests.

All logic lives in the Python package. The workflows only install it and call
`python -m ferry_check …`.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest

# fetch and print, write nothing
TRIPS="Banyuwangi - Bali; Bali - Lombok" PASSENGERS_ADULT=2 VEHICLE_CLASS=IVA \
  .venv/bin/python -m ferry_check probe

# list routes; re-download them from both sites (then commit routes.json and docs/routes.md)
.venv/bin/python -m ferry_check catalog
.venv/bin/python -m ferry_check catalog --refresh
.venv/bin/python -m ferry_check catalog --markdown   # body of docs/routes.md

# full run into a plain folder (no git), then preview the site
... .venv/bin/python -m ferry_check run --no-git --data-dir /tmp/fc-data --site-dir /tmp/fc-site
python -m http.server -d /tmp/fc-site 8000      # or open web/index.html?sample=1
```

Layout:

```
src/ferry_check/
  cli.py           entry point: run / build-site / probe
  config.py        environment → Config
  pipeline.py      fetch → merge → diff → store → notify
  catalog/         routes.json (both providers' routes) + locations.py (names you type)
  providers/       alp.py, ferizy.py (+ ferizy_api.py signing client), base.py
  diff.py          what counts as a schedule difference
  snapshot.py      schedules.json / changes.json content
  store.py         data-branch files
  gitdata.py       data branch as an orphan git worktree
  site.py          Pages site assembly
  notify/          channels (Pushover, Discord, Slack, webhook) rendered from templates
templates/notify/  editable notification templates (JSON)
web/               static Pages front end (vanilla JS, `?sample=1` for sample data)
docs/data-schema.md
```

## Notes

- **Cost:** a run takes about 1–2 minutes, mostly Ferizy's one quota request per slot (about 90
  a week on busy routes). That is free on a public repository. On a private repository, 144 runs
  a day exceed the free Actions minutes, and Pages on private repositories needs a paid plan.
- On public repositories GitHub disables scheduled workflows after 60 days without repository
  activity. Re-enable the workflow in the Actions tab if that happens.
- The Pages site and the `data` branch show your route and party size publicly on a public
  repository. Credentials stay in secrets and are never written to the data.
- ALP shows only a status per class ("Tersedia"), not seat counts, so the party size there only
  decides which classes are needed (vehicle passengers beyond its free drivers need adult tickets).
