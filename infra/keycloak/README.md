# Keycloak

`realm-gym-dev.json` is the dev realm: clients, the `platform_admin` role and demo
users (password `dev-password-1` for all). It is imported on first start by
`docker-compose.yml` locally and by `Dockerfile` on Render. Verified against
Keycloak 26.4.7.

| Client | Purpose |
| --- | --- |
| `gym-web` | Confidential client used by the Next.js server (Auth.js). Code flow + PKCE. Adds `gym-api` to the token audience. |
| `gym-api` | The API's audience. No login flows. |
| `gym-backend` | Service account the API uses to create users (Phase 1 onboarding). |

Roles inside a gym (admin, instructor, staff, client) are **not** Keycloak roles.
They live in the API's `GymMembership` table, because one person can hold different
roles in different gyms. Keycloak only carries `platform_admin`.

Self-registration is off: people are onboarded by a gym admin.

## Login theme

`themes/gym/` restyles Keycloak's login pages to match the app (dark ground, lime accent,
Archivo headlines). It extends the built-in `keycloak.v2` theme with one stylesheet,
`themes/gym/login/resources/css/gym.css`, so Keycloak upgrades keep working.

- Local dev (`docker-compose.yml`) mounts the folder; `start-dev` doesn't cache themes, so
  CSS edits show on a page reload.
- The Render/production-like image (`Dockerfile`) copies it in.
- The realm file sets `"loginTheme": "gym"`. A realm imported before this change keeps its
  old theme: set it in the admin console (Realm settings → Themes → Login theme → `gym`),
  or recreate the realm by removing the Keycloak database volume.

## Notes

- **Organizations** are enabled for the realm (one organization per gym, created by
  the API in Phase 1). In Keycloak 26.4 the organizations admin endpoints require the
  service account to hold `realm-management/manage-realm`; `manage-organizations`
  alone returns 403. That is broader than we want, so decide in Phase 1 between
  granting it or enabling fine-grained admin permissions v2.
- **Secrets** in the JSON (`gym-web-dev-secret`, `gym-backend-dev-secret`) are for
  local use only. On Render, rotate both in the admin console after the first import
  and store them as environment variables of the web app and API.
- Never import this file into a production realm: it contains demo users.
