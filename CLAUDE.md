# Notes for Claude

- Backend: run everything with `uv run` from `backend/`. Tests need Postgres (`docker compose up -d db`).
- Before finishing a change, run `make format` then `make lint` from the repo root (both must pass; CI runs `make lint`).
- New gym-owned model: inherit `apps.core.models.TenantScopedModel`; use `Model.objects` in app code,
  `Model.all_tenants` only in platform-wide code. New endpoint: inherit `TenantViewSet`, register it in
  `config/api_router.py`, and add a factory to `TENANT_FACTORIES` in `tests/factories.py`.
- Status fields: `FSMField(protected=True)` with `@transition` methods taking keyword-only `by` and `reason`.
  No side effects inside transitions; queue them in services with `transaction.on_commit`.
- After API changes: regenerate `backend/openapi.yaml` and `frontend/src/lib/api-types.ts` (see CONTRIBUTING.md).
- Frontend is Next.js 16 with Cache Components: request-time data must render inside `<Suspense>`.
  Read `frontend/node_modules/next/dist/docs/` before using unfamiliar Next APIs.
- Frontend UI follows the design canvas: use the tokens in `src/app/globals.css` and the components in
  `src/components/` (see `frontend/README.md`). Every dangerous action goes through `useConfirm()`;
  state-change buttons come from `available_transitions`.
