# Changelog

## v1 (unreleased)

- `GET /me/`: the signed-in user and their gyms.
- `GET/PATCH /memberships/`: people in a gym and their roles (admins only).
- `POST /memberships/{id}/transitions/{deactivate|reactivate|activate}/`.
- Problem-details errors, cursor pagination, `X-Gym` tenancy.
