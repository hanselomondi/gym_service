# Getting started

## 1. Get a client registered

Ask the platform team for an OIDC client in the `gym-<env>` realm:

| You are building | Client type | Flow |
| --- | --- | --- |
| A web app with a server | Confidential | Authorization Code + PKCE |
| A mobile or single-page app | Public | Authorization Code + PKCE |
| A server-to-server integration | Confidential | Client credentials |

Tokens must carry `gym-api` in their audience. The platform team adds that mapper to your client.

## 2. Make your first call

```bash
curl https://api.dev.gymplatform.co.ke/api/v1/me/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

The response lists the gyms the user belongs to and their role in each:

```json
{
  "id": "6f1c…",
  "username": "ironworks-admin",
  "first_name": "Achieng",
  "is_platform_admin": false,
  "gyms": [
    { "id": "1d0e…", "gym_slug": "ironworks", "gym_name": "Ironworks Gym", "role": "admin", "state": "active" }
  ]
}
```

## 3. Act on a gym

Most endpoints work on one gym. Name it with the `X-Gym` header:

```bash
curl https://api.dev.gymplatform.co.ke/api/v1/memberships/ \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "X-Gym: ironworks"
```

## 4. Generate a typed client

```bash
curl -o openapi.yaml https://api.dev.gymplatform.co.ke/api/v1/schema/
npx openapi-typescript openapi.yaml -o api-types.ts      # TypeScript
# or: openapi-generator-cli generate -i openapi.yaml -g dart -o gym_api   # Dart / Flutter
```
