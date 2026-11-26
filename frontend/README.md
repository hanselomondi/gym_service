# Gym web app

Next.js 16 (App Router, Cache Components) acting as a backend-for-frontend: it signs
users in with Keycloak (Auth.js), keeps tokens in an encrypted httpOnly cookie, and
calls the Django API from the server with a typed client generated from
`../backend/openapi.yaml`.

```bash
cp .env.example .env.local   # set AUTH_SECRET (npx auth secret)
npm install
npm run dev
```

- `src/auth.ts`: Keycloak provider, token refresh, gym-page protection.
- `src/app/api/auth/[...nextauth]/route.ts`: Auth.js routes; `/session` never returns tokens.
- `src/lib/api.ts`: server-only API client (`api(gymSlug)` adds the `X-Gym` header).
- `npm run api:types` regenerates `src/lib/api-types.ts` after API changes.
