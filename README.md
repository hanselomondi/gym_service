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
npm run dev                               # http://localhost:3000
```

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
| http://app.localhost | Web app (sign in with the demo users above) |
| http://api.localhost/api/v1/docs/ | API docs |
| http://auth.localhost | Keycloak (admin / admin) |

Browsers resolve `*.localhost` to your own machine without any `/etc/hosts` changes.
After changing code, rebuild with `docker compose -f compose.deployed.yml up -d --build`.
Stop with `docker compose -f compose.deployed.yml down` (add `-v` to wipe its data).

## Formatting, linting and checks

Run from the repo root to act on both projects, or from `backend/` or `frontend/` for one:

```bash
make format      # apply formatting and safe auto-fixes
make lint        # check lint rules, formatting and types; changes nothing (CI runs this)
make test        # backend tests (needs Postgres: docker compose up -d db)
make check       # lint + test
make help        # list every command
```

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
