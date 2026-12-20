# Gym Service

Multi-tenant platform for gyms: memberships paid by M-Pesa STK Push, biometric door
access, staff clock-in, schedules, inventory, expenses and notifications.

| Folder | What |
| --- | --- |
| `backend/` | Django 6 + Django REST Framework API (uv, Python 3.13) |
| `frontend/` | Next.js 16 web app; signs in with Keycloak through Auth.js |
| `infra/` | Keycloak realm and image, Postgres init script |
| `docs/` | Developer guides for people building their own clients (MkDocs) |
| `render.yaml` | Render Blueprint for the dev environment |

## Run it locally

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 22.

```bash
docker compose up -d                      # Postgres + Keycloak (http://localhost:8080, admin/admin)
```

```bash
cd backend
cp .env.example .env
uv sync
uv run python manage.py migrate
uv run python manage.py seed_dev          # demo gyms "ironworks" and "kilimani"
uv run python manage.py runserver         # http://localhost:8000/api/v1/docs/
```

```bash
cd frontend
cp .env.example .env.local                # then set AUTH_SECRET: npx auth secret
npm install
npm run dev                               # http://app.localhost:3000
```

Each gym's site is a subdomain: http://ironworks.app.localhost:3000. If your Keycloak realm
was imported before this was added, add `http://app.localhost:3000/*` to the `gym-web`
client's redirect and post-logout URIs (or recreate the realm, see below).

Sign in as any demo user with password `dev-password-1`:

| Username | Ironworks | Kilimani |
| --- | --- | --- |
| `ironworks-admin` | admin | none |
| `ironworks-coach` | instructor | none |
| `kilimani-admin` | none | admin |
| `member` | member | member |
| `platform-admin` | platform-wide | platform-wide |

## Run it like a deployed service

`compose.deployed.yml` runs everything in containers, the way Render will: the API with
debug off, the web app's production build, Keycloak in production mode, all behind a
reverse proxy with one host name per service. It uses its own volumes, separate from
`docker-compose.yml`, and needs port 80 free.

```bash
docker compose -f compose.deployed.yml up -d --build
docker compose -f compose.deployed.yml run --rm api python manage.py seed_dev
```

| URL | Service |
| --- | --- |
| http://app.localhost | Platform: sign in with the demo users above, pick a gym |
| http://ironworks.app.localhost | A gym's own site (any gym slug works the same way) |
| http://api.localhost/api/v1/docs/ | API docs |
| http://auth.localhost | Keycloak (admin / admin) |

Browsers resolve `*.localhost` to your own machine without any `/etc/hosts` changes.
After changing code, rebuild with `docker compose -f compose.deployed.yml up -d --build`.
Stop with `docker compose -f compose.deployed.yml down` (add `-v` to wipe its data).

## Gym addresses

Every gym has its own site at `<slug>.<platform host>`: `ironworks.app.localhost` locally,
`ironworks.dev.gymplatform.co.ke` on Render. The platform host itself (`AUTH_URL` on the web
app) holds sign-in, the gym picker and set-password links.

- `frontend/src/proxy.ts` serves a gym's host from `app/g/[slug]`, so `/admin` on
  `ironworks.app.localhost` is `app/g/[slug]/admin`. Old `/g/<slug>/…` links redirect to the
  gym's host.
- Everyone signs in on the platform host, the only one registered with Keycloak, and comes
  back to the gym page they asked for. The session cookie is set for the platform's domain,
  so it also counts on every gym's subdomain. Logging out on a gym's site returns there.
- Slugs that the platform uses as subdomains (`www`, `api`, `auth`, `docs`, `app`, …) can't
  be gym slugs.
- The API still learns the gym from the `X-Gym` header the web server sends.

Custom domains (`www.ironworksgym.co.ke`) come later: they can't share the platform's
session cookie, so they will need their own sign-in round trip.

**On Render**, the web service needs the wildcard domain `*.dev.gymplatform.co.ke` as well as
`dev.gymplatform.co.ke` (Settings → Custom Domains). Render asks for three CNAME records at
your DNS provider:

| Name | Points to |
| --- | --- |
| `*.dev` | the web service's `…onrender.com` host |
| `_acme-challenge.dev` | `<service>.verify.renderdns.com` |
| `_cf-custom-hostname.dev` | `<service>.hostname.renderdns.com` |

Render shows the exact targets and issues the certificate itself. The `api.dev` and
`auth.dev` records stay as they are: a specific record wins over the wildcard. Check that
Keycloak's `gym-web` client lists `https://dev.gymplatform.co.ke/*` as a redirect and
post-logout URI; gym subdomains don't need their own entries.

## Onboarding people and reading their messages

Admins add people from **People → Onboard person**. Someone new gets a login (their phone
number without the `+` is their username, or their email if they only gave an email) and
a set-password link by SMS or email, valid for 48 hours. Locally, nothing is really sent:
SMS and email go to the log. To read them, and to open a link:

```bash
uv run python manage.py outbox --last 5                                         # in backend/
docker compose -f compose.deployed.yml exec api python manage.py outbox --last 5  # deployed stack
```

## Plans and memberships

Admins set up what the gym sells under **Plans**, and put people on a plan from their
details in **People**. A membership starts when its first payment is recorded, and each
payment adds one period, starting the day after the paid-until date (or today if it has
lapsed). A month runs to the day before the same date next month (15 Jan to 14 Feb).
Price changes and retired plans only take effect at a member's next renewal.

Memberships past their paid-until date are marked expired by a scheduled job within
minutes of the gym's midnight (see [Scheduled jobs](#scheduled-jobs)).

Door access doesn't depend on the command: it checks the paid dates directly.

## Payments

Payments are taken three ways, always for a plan and a number of periods (the amount is
the plan's price times the periods; nobody types it):

- **Cash**, by an admin (People) or front-desk staff (**Front desk**), who confirm they
  received exactly the amount shown.
- **An M-Pesa code** typed in at the desk, for money sent to the gym's Paybill or Till
  outside the app.
- **An M-Pesa prompt** (STK Push) to the member's phone, sent by the member from their home
  page or by the desk.

Each payment adds its periods and sends a receipt by SMS (or email). An admin can void a
membership's latest payment, with a reason: its periods are removed and the paid-until date
moves back. Voiding doesn't refund M-Pesa money; do that in M-Pesa.

**M-Pesa locally.** `MPESA_GATEWAY=fake` (the default, and in `compose.deployed.yml`)
needs no Safaricom account: a prompt is approved about 4 seconds after it's sent, and a
number ending in 000 declines. `seed_dev` gives ironworks an M-Pesa account and adds a
front-desk user, `ironworks-desk` (same password as the other demo users).

**M-Pesa with Safaricom's sandbox.** Create an app on the Daraja portal, put its keys in
`backend/.env` as `DARAJA_SANDBOX_CONSUMER_KEY` / `DARAJA_SANDBOX_CONSUMER_SECRET`, set
`MPESA_GATEWAY=daraja`, and run `seed_dev` on a fresh database (or edit the gym's M-Pesa
account in Django admin). Prompts go to real phones through the sandbox; no money moves.
Without a public `MPESA_CALLBACK_BASE_URL`, results arrive by asking Daraja instead.

**A gym's own Paybill or Till.** In Django admin, **Payments → M-Pesa accounts**: the
shortcode, the Till number for Buy Goods, the environment and the Go Live keys. The keys are
stored encrypted with `FIELD_ENCRYPTION_KEYS` and never shown again.

Prompts whose callback never arrives are settled by a scheduled job, and whenever someone
has the payment open (see [Scheduled jobs](#scheduled-jobs)).

## Visit requests

People who aren't members yet use **Book a free visit** on the gym's public site. They give a
name, a phone number, a day in the next two weeks and a part of the day. Nothing is sent
until an admin answers on **Visit requests**:

- **Confirm** with an exact time: the visitor gets an SMS with the time and address.
  Confirming again moves the visit and texts the new time.
- **Decline** (or **Cancel visit** once booked): the visitor gets an SMS saying so.
- After the time: **They visited** or **No-show**.

Only admins see and answer requests. One phone number has at most one open request per
gym; asking again before an answer updates it. The form is rate-limited per visitor
(`VISIT_REQUEST_THROTTLE_RATE`) and each gym takes at most
`VISIT_REQUESTS_PER_GYM_PER_DAY` new requests a day. Requests nobody answers close after
their day, by a scheduled job (see [Scheduled jobs](#scheduled-jobs)).

A request becomes **Joined** when the visitor is onboarded as a member: from the request's
**Onboard as member** (which opens the onboarding form filled in), or when anyone is
onboarded as a member with the same phone number within 60 days of the visit (or of the
request, if they never came). The Visits page shows how many of the last 30 days' visitors
joined.

## Scheduled jobs

One command runs every scheduled job. Each run does all of them; they're idempotent and
cheap, so a gym's memberships expire within minutes of its own midnight wherever it is.

| Job | Does |
| --- | --- |
| `expire_subscriptions` | Marks memberships whose paid time has ended as expired |
| `expire_visit_requests` | Closes visit requests nobody answered before their day |
| `check_payments` | Asks M-Pesa about prompts still unanswered after a minute |
| `extend_schedules` | Fills weekly classes and shifts in 12 weeks ahead |

```bash
uv run python manage.py run_scheduled_jobs              # once
uv run python manage.py run_scheduled_jobs --every 300  # every 5 minutes until stopped
```

- **Docker:** both compose files run it as the `scheduler` service, every 5 minutes.
- **Render:** the `gym-jobs-dev` Cron Job in `render.yaml` runs it every 5 minutes.
- A Postgres advisory lock skips a run while another is still going.
- A failing job is logged and reported to Sentry; the others still run, and the run exits
  non-zero so it shows as failed.

Each job also has its own command (`expire_subscriptions`, `check_payments`,
`expire_visit_requests`) for running one by hand.

## Dashboard

The admin home (`GET /api/v1/dashboard/`) shows, in the gym's time zone:

- **Sign-ups**: members counted on the day of their first paid payment. People onboarded
  who haven't paid don't count, and voided payments don't count.
- **Active memberships**: memberships with a paid period covering the day, by plan
  category. A family membership counts once; the plan row also says how many people it
  covers.
- **Revenue**: paid payments by the month they were paid, split M-Pesa and cash.
- **Needs attention**: visit requests waiting, M-Pesa prompts unanswered after 3 minutes,
  and memberships ending within 7 days.

`seed_dev` adds 48 demo members with a year of payments to ironworks, so the charts have
something to show. They have no logins.

## Schedule and classes

Admins plan the week at **Schedule** (`/admin/schedule`): coached classes and staff shifts.

- **Class types** (Strength, HIIT) are kept by the admin. Each has a description and a
  usual length. Active ones are listed on the public site as Programs. A retired type
  can't be scheduled again, but its classes already on the schedule stay.
- **Once or weekly.** A weekly class or shift is a series. Its items are filled in
  `WEEKS_AHEAD` (12) weeks ahead, and the `extend_schedules` job keeps that window full.
  A week that would clash is skipped and logged.
- **Clashes.** Nobody can have two classes, or two shifts, at the same time. A class
  during the same person's shift is fine. The API names the clash (409
  `schedule-clash`), and a Postgres exclusion constraint (`btree_gist`) backs that check.
- **Changes.** Changing a weekly item asks: just this one, or this and every week after?
  The second ends the old series the day before and starts a new one. Cancel and
  Reinstate apply to one day only. Stop repeating removes this one and every later one.
  Past items never change.
- **Who sees what.** Admins see the whole gym. Instructors and staff see only their own,
  on My week (`/staff`). Members see classes on their Classes tab. The public timetable
  (`GET /api/v1/public/gyms/{slug}/timetable/`) shows the next seven days of classes and
  never shows shifts.
- Times are stored in UTC and shown in the gym's time zone. A series keeps its local
  time, so a 06:00 class stays at 06:00.

`seed_dev` adds four class types and a week of classes and shifts at ironworks.

## Changing the Keycloak realm

Keycloak reads `infra/keycloak/realm-gym-dev.json` only when its database has no
`gym-dev` realm yet. A Keycloak that already has the realm ignores changes to the file.
To apply them, either make the same change in the admin console, or start again from
empty volumes: `docker compose down -v && docker compose up -d`, then `migrate` and
`seed_dev` (add `-f compose.deployed.yml` for the deployed stack). That wipes all local
data, the app database included. On Render, make the change in the console.

## Formatting, linting and checks

Run from the repo root to act on both projects, or from `backend/` or `frontend/` for one:

```bash
make format      # apply formatting and safe auto-fixes
make lint        # check lint rules, formatting and types; changes nothing (CI runs this)
make test        # backend tests (needs Postgres: docker compose up -d db) and frontend unit tests
make coverage    # the same tests, failing below 100% coverage (CI runs this)
make check       # lint + coverage
make help        # list every command
```

### Tests and coverage in CI

CI fails unless coverage is 100%, statements and branches. When it isn't, the job log and
the job summary list each file with gaps and its uncovered line numbers.

- **Backend:** pytest over `apps/` and `config/` (settings in `[tool.coverage.*]` in
  `backend/pyproject.toml`; migrations are left out).
- **Frontend:** Vitest over `src/lib/` and `src/components/` (settings in
  `frontend/vitest.config.mts`). Pages and server actions are covered by the end-to-end
  tests instead, which Vitest's numbers don't include.
- **End to end:** the `e2e` job starts `compose.deployed.yml`, seeds it and runs the
  Playwright suite. When a test fails, the HTML report and traces are attached to the run
  as `playwright-report`; open them with `npx playwright show-report <folder>`.

`# pragma: no cover` (Python) and `/* v8 ignore */` (TypeScript) are only for code that
can't run under tests, such as settings for another environment, and each says why.

From the root, `make backend-<target>` or `make frontend-<target>` runs one project's
command, e.g. `make frontend-format`.

| Project | Formatting | Linting | Types |
| --- | --- | --- | --- |
| `backend/` | ruff format | ruff check (rules in `pyproject.toml`) | mypy |
| `frontend/` | Prettier, with Tailwind class sorting (`.prettierrc.json`) | ESLint with the Next.js rules (`eslint.config.mjs`) | tsc |

ESLint's style rules are turned off with `eslint-config-prettier`, so Prettier alone
decides formatting and the two tools never disagree. `src/lib/api-types.ts` is generated
and is not formatted.

After changing an API endpoint, regenerate and commit the schema and frontend types
(CI fails if they are stale):

```bash
cd backend && uv run python manage.py spectacular --file openapi.yaml && cd ../frontend && npm run api:types
```

On pull requests, CI's `api-compat` job compares the schema with the target branch's
and fails on any change that would break an existing client, such as a new required
field or a removed endpoint. If a break is deliberate, add it to
`backend/openapi-accepted-breaks.txt` as oasdiff reports it, with a comment saying why.
Empty that file after each release.

## Branches and releases

| Branch | Deploys to | Changes arrive by |
| --- | --- | --- |
| `feat/*`, `fix/*`, `chore/*` | nothing; CI runs on the pull request | your commits |
| `develop` (default) | dev on Render | pull request, squash-merged |
| `main` | prod on Render (once it exists) | release pull request from `develop`, merge commit |

Both `develop` and `main` are protected by GitHub rulesets: no direct pushes, no force
pushes, CI must pass. Write commit messages and pull request titles as
[conventional commits](https://www.conventionalcommits.org/) (`feat: …`, `fix(api): …`):
the squash-merge uses the title, and the changelog and version are worked out from it.

To release:

1. `make release` on an up-to-date `develop`. It suggests the next version (breaking
   change → major, feat → minor, anything else → patch; on 0.x a breaking change bumps
   the minor), lets you change it, shows the changelog, and pushes a
   `release/<version>` branch with the `CHANGELOG.md` update.
2. Squash-merge that branch's pull request into `develop`, titled
   `chore(release): <version>`. Dev now runs the release; check it there.
3. Open a pull request from `develop` into `main` and merge it with a merge commit. The
   `release-gate` check (`scripts/check-release`) only allows this when `develop` has
   that release commit and nothing after it except `ci`, `docs` or `test` commits.
4. On `main`, the Release workflow tags the version and publishes its notes as a GitHub
   release. Render deploys prod from `main`.

A fix needed in production goes the same way: `fix/*` → `develop` → `make release` →
`main`.

## How the backend is put together

- **Tenancy**: every gym-owned model inherits `TenantScopedModel`. Its `objects`
  manager only returns the current gym's rows and raises if no gym is set;
  `all_tenants` is the explicit escape hatch. API viewsets inherit `TenantViewSet`,
  which adds a tenant filter backend, membership and role checks (admins only by
  default) and 404s for other gyms' objects. `tests/test_tenant_isolation.py` runs
  cross-tenant tests against **every** registered tenant viewset automatically.
- **State machines**: status fields are protected `FSMField`s (django-fsm-2). They
  change only through transitions, which are logged to `core.StateTransition`, and
  are exposed as `available_transitions` plus `POST …/{id}/transitions/{name}/`.
- **Errors**: RFC 9457 problem details everywhere (`apps/core/api/errors.py`).
- **Identity**: Keycloak authenticates; roles live per gym in `tenancy.GymMembership`.
- **API docs**: OpenAPI 3.1 from drf-spectacular, committed as `backend/openapi.yaml`,
  with a breaking-change check on pull requests; guides in `docs/`.

The architecture and roadmap are in the Gym Platform Blueprint (Phase 0 = this commit).
