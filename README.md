# Gym Service

A platform for running gyms. Each gym gets its own public site and its own admin area, and
the platform takes care of members, payments and the weekly timetable.

- **Members and plans:** admins onboard people and sell student, standard, family and other
  plans. Members get a set-password link by SMS or email.
- **Payments:** cash at the desk, or M-Pesa into the gym's own Paybill or Till, including a
  prompt (STK Push) to the member's phone. Every payment sends a receipt.
- **Public site:** plans, programs, this week's timetable, and a form to book a free visit
  that admins confirm.
- **Schedule:** coached classes and staff shifts, once or weekly, with clash checks.
- **Events:** challenges, hikes and workshops, free or paid by M-Pesa, with optional limits
  and a Share to WhatsApp link.
- **Dashboard:** sign-ups, active memberships, revenue and what needs attention.
- **Notifications:** an inbox for members and staff, push on phones, membership reminders
  and schedule changes sent by themselves, and messages from the gym by SMS within a
  monthly allowance.
- **Inventory:** equipment with repairs the team reports, and stock counted against reorder
  levels. Repair costs and purchases are recorded as expenses.

Still to come: email, an Expenses screen with monthly repeats and receipt photos, reports,
the fingerprint door reader and staff clock-in. [How the platform works](docs/platform.md) describes what
exists and the rules each part follows.

## Run it

You need Docker. This starts everything (API, web app, Keycloak, database, scheduled jobs)
the way it runs when deployed:

```bash
docker compose -f compose.deployed.yml up -d --build
docker compose -f compose.deployed.yml run --rm api python manage.py seed_dev
```

| Open | For |
| --- | --- |
| http://app.localhost | Sign in and pick a gym |
| http://ironworks.app.localhost | A gym's public site (any gym slug works the same way) |
| http://api.localhost/api/v1/docs/ | API docs |
| http://auth.localhost | Keycloak admin console (admin / admin) |

Browsers send `*.localhost` to your own machine, so no `/etc/hosts` changes are needed.
Port 80 must be free. Stop it with `docker compose -f compose.deployed.yml down` (add `-v` to
wipe its data).

`seed_dev` creates two demo gyms, Ironworks and Kilimani. Every demo user's password is
`dev-password-1`:

| Username | Ironworks | Kilimani |
| --- | --- | --- |
| `ironworks-admin` | admin | none |
| `ironworks-coach` | instructor | none |
| `ironworks-desk` | front desk | none |
| `kilimani-admin` | none | admin |
| `member` | member | member |
| `platform-admin` | platform-wide | platform-wide |

Ironworks also gets a year of demo payments, a weekly timetable and a few visit requests.
Nothing is really sent: SMS and email go to the log, and M-Pesa prompts are approved by a
fake gateway after a few seconds.

To change the code with live reload, see
[Set up for development](CONTRIBUTING.md#set-up-for-development).

## What's where

| Path | What |
| --- | --- |
| `backend/` | Django 6 and Django REST Framework API (Python 3.13, uv) |
| `frontend/` | Next.js 16 web app; signs in with Keycloak through Auth.js ([its README](frontend/README.md)) |
| `infra/` | Keycloak realm and image, reverse proxy, Postgres init script |
| `docs/` | Developer docs (MkDocs): how the platform works, and guides for building API clients |
| `scripts/` | Release helpers |
| `render.yaml` | Render Blueprint for the dev environment |
| `CHANGELOG.md` | What changed in each release |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md): setting up, the checks every change must pass,
how pull requests are reviewed, and how releases work.

## Licence

All rights reserved. The code is visible for reading and review, but you may not use,
copy or run it without written permission. See [LICENSE](LICENSE).
