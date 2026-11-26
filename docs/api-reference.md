# API reference

The full contract is the OpenAPI 3.1 schema, generated from the code on every build:

- Interactive (try requests in the browser): `/api/v1/docs/`
- Read-only reference: `/api/v1/redoc/`
- Raw schema: `/api/v1/schema/` (also committed as `backend/openapi.yaml`)

## Versioning

The version is in the path: `/api/v1/`. Within v1 we only add things (new endpoints,
new optional fields, new enum values). CI blocks any pull request that would break
an existing v1 client. Breaking changes go to `/api/v2/`, and v1 keeps working for a
published period; responses then carry `Deprecation` and `Sunset` headers.

Write clients that ignore unknown fields and handle unknown enum values.
