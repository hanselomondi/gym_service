# Gym web app

Next.js 16 (App Router, Cache Components) acting as a backend-for-frontend: it signs
users in with Keycloak (Auth.js), keeps tokens in an encrypted httpOnly cookie, and
calls the Django API from the server with a typed client generated from
`../backend/openapi.yaml`. The look follows the approved design canvas
(https://claude.ai/artifact/Qx6EK3q1eLm9iNF5A5VjSF).

```bash
cp .env.example .env.local   # set AUTH_SECRET (npx auth secret)
npm install
npm run dev
```

## Routes

On the platform host (`AUTH_URL`, e.g. `app.localhost`):

| Path                | Who      | What                                                          |
| ------------------- | -------- | ------------------------------------------------------------- |
| `/`                 | everyone | Sign in; signed-in people go to their gym (or pick one)       |
| `/login`            |          | Keycloak sign-in, then back to `callbackUrl` (any gym's site) |
| `/activate/<token>` | everyone | Set a password from an onboarding link                        |
| `/g/<slug>/…`       |          | Old links: redirect to the gym's own host                     |

On a gym's host (`<slug>.<platform host>`), served from `app/g/[slug]`:

| Path      | Who                | What                                                    |
| --------- | ------------------ | ------------------------------------------------------- |
| `/`       | everyone           | The gym's public site                                   |
| `/enter`  | signed in          | "Member login": sends each person to their area by role |
| `/me`     | members            | Member app                                              |
| `/admin`  | gym admins         | Admin app (dashboard, people, plans, payments)          |
| `/staff`  | instructors, staff | Staff app                                               |
| `/logout` | (both hosts)       | Sign out of both the app and Keycloak                   |

Links inside a gym's pages are paths on its own host (`/admin/people`); links that cross
hosts use `gymUrl()` and `platformUrl()` from `src/lib/hosts.ts`.

`src/proxy.ts` routes by host and sends signed-out visitors of the protected areas to sign
in on the platform. Each area's
`layout.tsx` calls `requireGymRole()` (`src/lib/session.ts`): not part of the gym shows
404, wrong role shows 403 (`src/app/forbidden.tsx`). The API enforces the same rules;
the frontend only decides what to render.

## Building screens

- **Tokens**: colours and fonts are Tailwind theme tokens in `src/app/globals.css`
  (`bg-surface`, `text-muted`, `border-line`, `text-lime`, `font-display`, `display`,
  `eyebrow`…). Don't use raw hex values in components.
- **Components**: `src/components/ui/` (Button/ButtonLink, Card, Heading, Eyebrow,
  StatusPill, TextField/SelectField, KeyValue, EmptyState, ProblemNotice,
  PhotoPlaceholder, Initials) and `src/components/app/` (area shells, navigation,
  log out, account menu).
- **Dangerous actions ask first**: use `useConfirm()` from
  `src/components/ui/confirm-dialog.tsx`; say what will happen, and pass `danger: true`
  for anything irreversible or that cuts someone off.
- **State changes**: render buttons from the object's `available_transitions` and run
  them through a server action (see `app/g/[slug]/admin/people/`), so the rules stay in
  the backend.
- **Errors**: API errors are RFC 9457 problem details; show them with `ProblemNotice`.
- **Request-time data** (session, API calls, params) renders inside `<Suspense>`.

## Commands

```bash
make format      # ESLint fixes + Prettier
make lint        # ESLint, Prettier check, tsc
make test        # Vitest: components and helpers
make e2e         # Playwright against a running stack (see playwright.config.ts)
npm run api:types  # regenerate src/lib/api-types.ts after API changes
```

End-to-end tests sign in through Keycloak as the demo users, so start a stack first:

```bash
docker compose -f ../compose.deployed.yml up -d --build
docker compose -f ../compose.deployed.yml run --rm api python manage.py seed_dev
npx playwright install chromium   # once
make e2e
```

To watch them run, use `npx playwright test --ui`.

Keycloak locks a user for a minute when they sign in from several browsers at once, which
parallel tests would do. So a setup step (`e2e/auth.setup.ts`) signs each user in once and
saves the session to `e2e/.auth/` (gitignored). Tests that only need to be signed in reuse
it with `test.use({ storageState: SESSIONS[...] })`; only tests about signing in itself call
`signInAt`, and no two of those use the same user at the same time.
