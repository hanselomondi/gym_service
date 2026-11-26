# Authentication

Send an OIDC access token on every request:

```
Authorization: Bearer <access token>
```

The API checks the token's signature against the realm's published keys, and its
`iss` (issuer), `aud` (must include `gym-api`) and `exp` (expiry, 30 seconds leeway).
A missing or invalid token returns `401` with problem type `not-authenticated` or
`authentication-failed`.

Access tokens last 5 minutes. Use the refresh token to get a new one before calling
again; don't retry a `401` with the same token.

## Roles

The token says **who** the user is. **What** they may do depends on their role in the
gym named by the request (`admin`, `instructor`, `staff` or `client`), which the API
looks up itself. One person can be a client at one gym and an instructor at another.

Accounts are created by gym admins; there is no public sign-up.
