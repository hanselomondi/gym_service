# State machines

Stateful resources (memberships, payments, assets, …) have a `state` field that
**cannot be written directly**. Sending `state` in a `PATCH` is ignored. States change
only through named transitions, which check that the move makes sense and that your
role allows it. Every transition is recorded with who made it, when, and why.

## What can I do with this object?

Each stateful object lists the transitions **you** may run on it right now:

```json
{ "id": "1d0e…", "state": "active", "available_transitions": ["deactivate"] }
```

Use it to decide which actions to show. It already accounts for the object's state
and your role, so your client doesn't need to copy those rules.

## Running a transition

```bash
curl -X POST https://api.dev.gymplatform.co.ke/api/v1/memberships/1d0e…/transitions/deactivate/ \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "X-Gym: ironworks" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Moved to another city"}'
```

The response is the updated object.

| Result | Meaning |
| --- | --- |
| `200` | Done. |
| `409` `invalid-transition` | Not allowed from the current state. The body includes `current_state`. |
| `403` `forbidden` | Your role doesn't allow it. |
| `404` | No such transition, or no such object in this gym. |

## Gym memberships

```
invited ──activate──▶ active ──deactivate──▶ deactivated
                        ▲                         │
                        └────────reactivate───────┘
```

Admins can deactivate and reactivate people, but not themselves.
