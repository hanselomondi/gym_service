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

## Checks

```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest
```

```bash
cd frontend && npm run lint && npm run typecheck && npm run build
```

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
