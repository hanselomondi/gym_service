# Gym Platform API

A multi-tenant API for gyms: memberships, M-Pesa payments, biometric door access,
staff schedules, inventory and notifications. The platform's own web app uses
exactly this API, so everything it can do, your client can do too.

- **Base URL**: `https://api.gymplatform.co.ke/api/v1/` (dev: `https://api.dev.gymplatform.co.ke/api/v1/`)
- **Format**: JSON; errors are `application/problem+json`
- **Auth**: OIDC bearer tokens from the platform's Keycloak
- **Contract**: [OpenAPI 3.1 schema](api-reference.md), interactive at `/api/v1/docs/`

Start with [Getting started](getting-started.md), then read the four short guides.
They describe rules that apply to every endpoint, so the reference doesn't repeat them.
