# ferry-check

Watches ferry ticket availability on **alp.co.id** and **trip.ferizy.com** every 10 minutes
in GitHub Actions. It sends a Pushover notification when the schedule changes, keeps the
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

### Secrets

| Secret | Example | Notes |
| --- | --- | --- |
| `ORIGIN`, `DESTINATION` | `Banyuwangi`, `Lombok` | Shared default for both providers |
| `ALP_ORIGIN`, `ALP_DESTINATION` | `Surabaya`, `Makassar` | ALP uses city names from its route URLs |
| `ALP_ROUTE` | `banyuwangi-ke-lombok-63` | Optional: skip route lookup |
| `FERIZY_ORIGIN`, `FERIZY_DESTINATION` | `Padang Bai`, `Lembar` | Ferizy uses port names |
| `FERIZY_ROUTE_ID` | `26` | Optional: skip route lookup |
| `FERIZY_EMAIL` | | Optional: sent in the schedule query like the website does when logged in |
| `PROVIDERS` | `alp,ferizy` | Default: both |
| `PASSENGERS_ADULT` / `_CHILD` / `_INFANT` | `2` / `0` / `0` | Default 1 / 0 / 0 |
| `VEHICLE_CLASS` | `IV A` | Empty means foot passenger. Accepts `IV A`, `4A`, `Gol IV A`, `Golongan IV Penumpang`; `IV` alone matches IV A and IV B |
| `PASSENGER_CLASS` | `Eco` | Optional substring to choose among adult ticket types |
| `WINDOW_DAYS` | `7` | Days shown and checked, starting today |
| `PUSHOVER_WEBHOOK_URL` | | A Pushover webhook URL. JSON body: `title`, `message`, `url`, `url_title` |
| `PUSHOVER_TOKEN` + `PUSHOVER_USER` | | Alternative: Pushover Messages API |
| `PUSHOVER_DEVICE`, `PUSHOVER_PRIORITY` | | Optional, Messages API only |
| `NOTIFY_ON_PROVIDER_ERROR` | `false` | Also notify when a provider starts or stops failing |
| `PAGES_URL` | | Link in notifications. Default `https://<owner>.github.io/<repo>/` |

An unknown origin, destination or vehicle class fails that provider with an error that lists
the valid values. Check the run summary or the provider chip on the page.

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
ORIGIN=Banyuwangi DESTINATION=Lombok FERIZY_ORIGIN="Padang Bai" FERIZY_DESTINATION=Lembar \
  PASSENGERS_ADULT=2 VEHICLE_CLASS="IV A" .venv/bin/python -m ferry_check probe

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
  providers/       alp.py, ferizy.py (+ ferizy_api.py signing client), base.py
  diff.py          what counts as a schedule difference
  snapshot.py      schedules.json / changes.json content
  store.py         data-branch files
  gitdata.py       data branch as an orphan git worktree
  site.py          Pages site assembly
  notify/          Pushover message and delivery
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
