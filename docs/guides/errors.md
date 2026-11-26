# Errors

Every error is an [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem-details
document with content type `application/problem+json`:

```json
{
  "type": "https://docs.gymplatform.dev/errors/invalid-transition",
  "title": "Transition not allowed",
  "status": 409,
  "detail": "Cannot 'reactivate' a gym membership that is 'active'.",
  "instance": "/api/v1/memberships/1d0e…/transitions/reactivate/",
  "current_state": "active"
}
```

Switch on `type`; it is stable. `title` and `detail` are for people and may change.

| `type` (suffix) | Status | Meaning |
| --- | --- | --- |
| `validation-error` | 400 | Fields are invalid. `errors` maps each field to its messages. |
| `malformed-request` | 400 | The body isn't valid JSON. |
| `gym-required` | 400 | The endpoint needs a gym; send `X-Gym`. |
| `not-authenticated` | 401 | No token was sent. |
| `authentication-failed` | 401 | The token is invalid or expired. |
| `forbidden` | 403 | Your role doesn't allow this. |
| `not-found` | 404 | No such object here (or it belongs to another gym). |
| `gym-not-found` | 404 | No active gym has that slug or domain. |
| `method-not-allowed` | 405 | The endpoint doesn't support this method. |
| `invalid-transition` | 409 | The object's state doesn't allow this transition. |
| `rate-limited` | 429 | Too many requests; retry later. |

Validation example:

```json
{
  "type": "https://docs.gymplatform.dev/errors/validation-error",
  "title": "Your request has invalid fields",
  "status": 400,
  "detail": "Fix the fields listed in `errors` and try again.",
  "errors": { "role": ["\"wizard\" is not a valid choice."] }
}
```
