# Notes for Claude

- Backend: run everything with `uv run` from `backend/`. Tests need Postgres (`docker compose up -d db`).
- New gym-owned model: inherit `apps.core.models.TenantScopedModel`; use `Model.objects` in app code,
  `Model.all_tenants` only in platform-wide code. New endpoint: inherit `TenantViewSet`, register it in
  `config/api_router.py`, and add a factory to `TENANT_FACTORIES` in `tests/factories.py`.
- Status fields: `FSMField(protected=True)` with `@transition` methods taking keyword-only `by` and `reason`.
  No side effects inside transitions; queue them in services with `transaction.on_commit`.
- After API changes: regenerate `backend/openapi.yaml` and `frontend/src/lib/api-types.ts` (see README).
- Frontend is Next.js 16 with Cache Components: request-time data must render inside `<Suspense>`.
  Read `frontend/node_modules/next/dist/docs/` before using unfamiliar Next APIs.
