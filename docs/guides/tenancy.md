# Gyms (tenancy)

Each gym is a separate tenant. Its data is never visible through another gym.

## Naming the gym

Most endpoints act on exactly one gym. The API finds it, in this order, from:

1. the `X-Gym` header, holding the gym's slug (`X-Gym: ironworks`);
2. the host name, when the request goes to `<slug>.gymplatform.co.ke` or to the gym's own custom domain.

`GET /api/v1/me/` needs no gym: it lists the gyms the user belongs to, with their slugs.

## What you will see

| Situation | Response |
| --- | --- |
| The endpoint needs a gym and none was named | `400` `gym-required` |
| No active gym has that slug | `404` `gym-not-found` |
| The user is not an active member of that gym | `404` `not-found` |
| An ID belongs to a different gym | `404` `not-found` |
| The user's role doesn't allow the action | `403` `forbidden` |

Other gyms' objects return `404`, not `403`, so IDs and gym slugs can't be probed.
