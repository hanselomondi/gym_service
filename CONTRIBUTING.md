# Contributing

Thanks for helping build Gym Service. This guide covers setting up, how a change gets
from your branch into a release, and the rules every change follows.

Two things first:

- **Talk before big work.** For anything larger than a fix, open an issue (or ask in the
  chat) and agree on the approach before writing code. That saves rewriting a finished
  pull request.
- **The code isn't open source.** The repository is "all rights reserved" (see
  [LICENSE](LICENSE)), and contributions are accepted on the terms in
  [Licence of your contributions](#licence-of-your-contributions).

## Set up for development

You need Docker, [uv](https://docs.astral.sh/uv/) and Node 22. To just run the whole thing,
see [Run it](README.md#run-it). For live reload, run the database and Keycloak in Docker
and the two apps on your machine:

```bash
docker compose up -d                      # Postgres, and Keycloak on http://localhost:8080 (admin/admin)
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

Each gym's site is a subdomain, such as http://ironworks.app.localhost:3000. Sign in with
the demo users listed in the [README](README.md#run-it).

### Reading the SMS and email that would have been sent

Locally, nothing is really sent: SMS and email go to the log. To read them, and to open a
set-password link:

```bash
uv run python manage.py outbox --last 5                                           # in backend/
docker compose -f compose.deployed.yml exec api python manage.py outbox --last 5  # Docker stack
```

### M-Pesa

`MPESA_GATEWAY=fake` is the default. It needs no Safaricom account: a prompt is approved
about 4 seconds after it's sent, and a phone number ending in 000 declines.

To try Safaricom's sandbox:

1. Create an app on the Daraja portal.
2. Put its keys in `backend/.env` as `DARAJA_SANDBOX_CONSUMER_KEY` and
   `DARAJA_SANDBOX_CONSUMER_SECRET`, and set `MPESA_GATEWAY=daraja`.
3. Run `seed_dev` on a fresh database, or edit the gym's M-Pesa account in Django admin.

Prompts then go to real phones through the sandbox, and no money moves. Without a public
`MPESA_CALLBACK_BASE_URL`, results come from asking Daraja instead of from callbacks.
Never commit keys: `backend/.env` is ignored by git for that reason.

### Push notifications

Push is off until the API has a VAPID key pair; the inbox works either way. To try it, make
a pair and put both lines in `backend/.env` (each environment gets its own pair, kept with
the other secrets):

```bash
uv run python -c "
from cryptography.hazmat.primitives import serialization as s
from py_vapid import Vapid
from py_vapid.utils import b64urlencode
v = Vapid(); v.generate_keys()
print('VAPID_PUBLIC_KEY=' + b64urlencode(v.public_key.public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)))
print('VAPID_PRIVATE_KEY=' + b64urlencode(v.private_key.private_numbers().private_value.to_bytes(32, 'big')))
"
```

Then turn notifications on from a member's Inbox. Browsers only allow push on `https` or
`localhost`, and iPhones only from the app added to the home screen. Changing the pair
stops push on every device until each turns it on again.

### Scheduled jobs

Both compose files run the jobs every 5 minutes as the `scheduler` service. To run them
yourself:

```bash
uv run python manage.py run_scheduled_jobs              # once
uv run python manage.py run_scheduled_jobs --every 300  # every 5 minutes until stopped
```

### Changing the Keycloak realm

Keycloak reads `infra/keycloak/realm-gym-dev.json` only when its database has no `gym-dev`
realm yet, so editing the file changes nothing on a Keycloak that's already running. Either
make the same change in the admin console, or start again from empty volumes:
`docker compose down -v && docker compose up -d`, then `migrate` and `seed_dev`. Add
`-f compose.deployed.yml` for the Docker stack. Starting again wipes all local data, the
app database included.

## How a change gets in

1. **Branch from `develop`**, named for what it does: `feat/…`, `fix/…`, `docs/…`,
   `chore/…`, `ci/…`, `test/…`.
2. **Commit** with [conventional commit](https://www.conventionalcommits.org/) messages:
   `feat: …`, `fix(api): …`, `docs: …`. Mark a breaking change with `!` (`feat!: …`).
3. **Check it** locally with `make check` (see below). Fix what fails before pushing.
4. **Open a pull request into `develop`.** Its title must be a conventional commit too,
   because the squash-merge uses it, and the changelog and version come from it. Fill in
   the template: what changed, why, and how you tested it. Add screenshots for UI changes.
5. **Get it reviewed.** Before a pull request can merge:
   - every CI check passes;
   - at least one maintainer approves it, and approves again after any later push;
   - every review conversation is resolved;
   - the branch is up to date with `develop`.
6. **Squash-merge.** The branch is deleted afterwards.

Keep pull requests small and about one thing. A reviewer can check 300 lines properly; they
can't check 3,000.

### Reviewing

- Review the change, not the person. Say what you'd change and why.
- Mark what blocks merging and what doesn't (a "nit:" prefix for small suggestions).
- The author resolves a conversation once it's addressed, or replies saying why not. If
  you disagree, talk it through instead of resolving it silently.
- Approve once you'd be happy to own the code yourself.

## Checks every change must pass

Run from the repository root for both projects, or from `backend/` or `frontend/` for one:

```bash
make format      # apply formatting and safe auto-fixes
make lint        # check lint rules, formatting and types; changes nothing (CI runs this)
make test        # backend tests (need Postgres: docker compose up -d db) and frontend unit tests
make coverage    # the same tests, failing below 100% coverage (CI runs this)
make check       # lint + coverage
make help        # list every command
```

`make backend-<target>` or `make frontend-<target>` runs one project's command, such as
`make frontend-format`.

| Project | Formatting | Linting | Types |
| --- | --- | --- | --- |
| `backend/` | ruff format | ruff check (rules in `pyproject.toml`) | mypy |
| `frontend/` | Prettier, with Tailwind class sorting | ESLint with the Next.js rules | tsc |

### Tests and coverage

CI fails unless coverage is 100%, statements and branches. When it isn't, the job log and
summary list each file with gaps and its uncovered lines. New code comes with its tests.

- **Backend:** pytest over `apps/` and `config/`.
- **Frontend:** Vitest over `src/lib/` and `src/components/`. Pages and server actions are
  covered by the end-to-end tests instead.
- **End to end:** Playwright against the Docker stack, seeded with `seed_dev`. Run it with
  `cd frontend && npx playwright test` while the stack is up. In CI, a failing run attaches
  its report and traces as `playwright-report`.

`# pragma: no cover` (Python) and `/* v8 ignore */` (TypeScript) are only for code that
can't run under tests, such as settings for another environment, and each one says why.

### API changes

After changing an endpoint, regenerate the schema and the frontend's types, and commit
both. CI fails if they're out of date.

```bash
cd backend && uv run python manage.py spectacular --file openapi.yaml && cd ../frontend && npm run api:types
```

On pull requests, the `api-compat` job compares the schema with `develop`'s and fails on
any change that would break an existing client, such as a new required field or a removed
endpoint. If a break is on purpose, add it to `backend/openapi-accepted-breaks.txt` as
oasdiff reports it, with a comment saying why. The file is emptied after each release.

## How the code is organised

### Backend

- **Tenancy.** Every gym-owned model inherits `apps.core.models.TenantScopedModel`. Its
  `objects` manager returns only the current gym's rows and raises an error if no gym is
  set. Use `Model.all_tenants` only in platform-wide code.
- **Endpoints.** A new endpoint inherits `TenantViewSet`, is registered in
  `config/api_router.py`, and gets a factory in `TENANT_FACTORIES` in `tests/factories.py`.
  `tests/test_tenant_isolation.py` then checks automatically that other gyms can't see or
  change its data.
- **Statuses** are `FSMField(protected=True)` fields that change only through `@transition`
  methods taking keyword-only `by` and `reason`. Every change is logged. A transition has no
  side effects: services queue them with `transaction.on_commit`.
- **Choices** (`TextChoices`) live at module level, never nested inside a model.
- **Errors** are RFC 9457 problem details (`apps/core/api/errors.py`), each with its own
  `code`.
- **Identity.** Keycloak signs people in; their role in each gym lives in
  `tenancy.GymMembership`.

### Frontend

[frontend/README.md](frontend/README.md) lists the routes and how screens are built. In
short:

- It's Next.js 16 with Cache Components: data read at request time renders inside
  `<Suspense>`.
- Screens use the design tokens in `src/app/globals.css` and the components in
  `src/components/`.
- Every dangerous action asks first, through `useConfirm()`. Irreversible ones use a red
  button.
- Buttons that change a status come from the object's `available_transitions`, so the
  rules live only in the API.

## Releases

| Branch | Deploys to | Changes arrive by |
| --- | --- | --- |
| `feat/*`, `fix/*`, … | nothing; CI runs on the pull request | your commits |
| `develop` (default) | the dev environment | pull request, squash-merged |
| `main` | production | release pull request from `develop`, merge commit |

Maintainers release like this:

1. Run `make release` on an up-to-date `develop`. It suggests the next version, shows the
   changelog, and pushes a `release/<version>` branch with the `CHANGELOG.md` update. A
   breaking change bumps the major version (the minor on 0.x), `feat` the minor, and
   anything else the patch.
2. Squash-merge that branch's pull request into `develop`, titled
   `chore(release): <version>`, and check the release on dev.
3. Open a pull request from `develop` into `main` and merge it with a merge commit. The
   `release-gate` check only allows this when `develop` has that release commit and
   nothing after it except `ci`, `docs` or `test` commits.
4. On `main`, the Release workflow tags the version and publishes its notes as a GitHub
   release.

A fix needed in production goes the same way: `fix/*` → `develop` → `make release` →
`main`.

## Reporting a security problem

Don't open a public issue. Use **Security → Report a vulnerability** on the repository,
which only the maintainers can see.

## Licence of your contributions

By submitting a contribution (code, documentation, designs or anything else) to this
repository, you agree that:

1. You wrote it yourself, or otherwise have the right to submit it under these terms.
2. You give the copyright holder named in [LICENSE](LICENSE) a perpetual, worldwide,
   non-exclusive, royalty-free, irrevocable licence to use, copy, modify, publish,
   distribute, sublicense, sell and relicense it, as part of this project or otherwise.
3. You don't expect payment for it unless you've agreed that separately in writing.

You keep the copyright in what you wrote and can use your own work elsewhere. Your
contribution doesn't give you any rights to the rest of the project.

## For maintainers: repository settings

The settings to apply when collaborators join. While you're the only maintainer, a
required approval would block your own pull requests (GitHub doesn't let authors approve
their own), so turn those on when the first collaborator joins.

**Collaborators** (Settings → Collaborators): invite with the **Write** role. Keep
**Admin** to yourself.

**Code owners** (`.github/CODEOWNERS`): add at least one collaborator to the `*` line
before requiring Code Owner review.

**General** (Settings → General → Pull Requests):

- Allow squash merging, with "Default to pull request title".
- Allow merge commits (for release pull requests into `main`).
- Turn off rebase merging.
- Turn on "Automatically delete head branches".

**Ruleset for `develop`** (Settings → Rules → Rulesets):

- Restrict deletions; block force pushes.
- Require a pull request before merging:
  - required approvals: 1;
  - dismiss stale approvals when new commits are pushed;
  - require review from Code Owners (`.github/CODEOWNERS`);
  - require approval of the most recent reviewable push;
  - require conversation resolution before merging;
  - allowed merge methods: Squash.
- Require status checks to pass: `backend`, `frontend`, `e2e`, `docs`, `api-compat`, with
  "Require branches to be up to date before merging".
- Bypass list: empty, or yourself as "For pull requests only" if you need to merge alone
  in an emergency.

**Ruleset for `main`:** the same, except: merge method **Merge commit** only, no Code
Owner review, and the `release-gate` status check added.

**Security** (Settings → Code security): turn on private vulnerability reporting,
Dependabot alerts and secret scanning with push protection.
