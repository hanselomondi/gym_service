# How the platform works

What each part of the platform does and the rules it follows. For setting up a local copy,
see `CONTRIBUTING.md` in the repository.

## Gyms and their addresses

Every gym has its own site at `<slug>.<platform host>`: `ironworks.app.localhost` locally,
`ironworks.dev.gymplatform.co.ke` on the dev environment. The platform host itself holds
sign-in, the gym picker and set-password links.

- The web app serves a gym's host from `app/g/[slug]`, so `/admin` on
  `ironworks.app.localhost` is `app/g/[slug]/admin`. Old `/g/<slug>/…` links redirect to the
  gym's host.
- Everyone signs in on the platform host, the only one registered with Keycloak, and comes
  back to the gym page they asked for. The session cookie is set for the platform's domain,
  so it also counts on every gym's subdomain. Logging out on a gym's site returns there.
- Slugs that the platform uses as subdomains (`www`, `api`, `auth`, `docs`, `app`, …) can't
  be gym slugs.
- The API learns the gym from the `X-Gym` header (see [Gyms (tenancy)](guides/tenancy.md)).

Custom domains (`www.ironworksgym.co.ke`) come later. They can't share the platform's
session cookie, so they will need their own sign-in round trip.

## People and roles

A person can belong to several gyms, with one role in each: **admin**, **instructor**,
**staff** (front desk) or **client** (member). Only admins add people, from **People →
Onboard person**.

Someone new gets a login and a set-password link by SMS or email, valid for 48 hours.
Their username is their phone number without the `+`, or their email if they only gave an
email.

## Plans and memberships

Admins set up what the gym sells under **Plans**: standard, student, family and other
plans, each with a fixed length and a price. They put people on a plan from the person's
details in **People**.

- A membership starts when its first payment is recorded.
- Each payment adds one period, starting the day after the paid-until date, or today if
  the membership has lapsed.
- A month runs to the day before the same date next month (15 Jan to 14 Feb).
- Price changes and retired plans only take effect at a member's next renewal.
- Student plans need proof (a student ID, or a national ID under the gym's age limit). When
  the proof ends, the member moves to the plan the student plan graduates to.
- Family plans have a fixed number of seats for the length of a period.

Memberships past their paid-until date are marked expired by a
[scheduled job](#scheduled-jobs) within minutes of the gym's midnight. Door access checks
the paid dates directly, so it doesn't wait for that job.

## Payments

A payment is always for a plan and a number of periods. The amount is the plan's price
times the periods; nobody types it in. Payments come in three ways:

- **Cash**, recorded by an admin (People) or by front-desk staff (**Front desk**). They
  confirm they received exactly the amount shown.
- **An M-Pesa code** typed in at the desk, for money sent to the gym's Paybill or Till
  outside the app.
- **An M-Pesa prompt** (STK Push) to the member's phone, sent by the member from their home
  page or by the desk.

Each payment adds its periods and sends a receipt by SMS or email. An admin can void a
membership's latest payment, with a reason: its periods are removed and the paid-until date
moves back. Voiding doesn't refund M-Pesa money; that's done in M-Pesa.

Each gym is paid into its own Paybill or Till. Platform operators set it up in Django
admin under **Payments → M-Pesa accounts**: the shortcode, the Till number for Buy Goods,
the environment and the Go Live keys. The keys are stored encrypted and never shown again.

A prompt whose result never arrives is settled by a [scheduled job](#scheduled-jobs), or as
soon as someone opens the payment.

## Visit requests

People who aren't members yet use **Book a free visit** on the gym's public site. They give
a name, a phone number, a day in the next two weeks and a part of the day. Nothing is sent
until an admin answers on **Visit requests**:

- **Confirm** with an exact time: the visitor gets an SMS with the time and address.
  Confirming again moves the visit and texts the new time.
- **Decline** (or **Cancel visit** once booked): the visitor gets an SMS saying so.
- After the time: **They visited** or **No-show**.

Only admins see and answer requests. One phone number has at most one open request per
gym; asking again before an answer updates it. The form is rate-limited per visitor, and
each gym takes a limited number of new requests a day. Requests nobody answers close after
their day.

A request becomes **Joined** when the visitor becomes a member. That happens either from
the request's **Onboard as member** button, or when someone with the same phone number is
onboarded as a member. That has to be within 60 days of the visit, or of the request if
they never came.

## Schedule and classes

Admins plan the week at **Schedule**: coached classes and staff shifts.

- **Class types** (Strength, HIIT) are kept by the admin. Each has a description and a
  usual length. Active ones are listed on the public site as Programs. A retired type
  can't be scheduled again, but its classes already on the schedule stay.
- **Once or weekly.** A weekly class or shift is filled in 12 weeks ahead, and a
  [scheduled job](#scheduled-jobs) keeps that window full. A week that would clash is
  skipped and logged.
- **Clashes.** Nobody can have two classes, or two shifts, at the same time. A class
  during the same person's own shift is fine. The API names the clash (409
  `schedule-clash`).
- **Changes.** Changing a weekly item asks: just this one, or this and every week after?
  Cancel and Reinstate apply to one day only. Stop repeating removes this one and every
  later one. Past items never change.
- **Who sees what.** Admins see the whole gym. Instructors and staff see only their own,
  on My week. Members see classes on their Classes tab. The public timetable shows the
  next seven days of classes and never shows shifts.
- There is no booking or capacity: members just turn up.

Times are stored in UTC and shown in the gym's time zone. A weekly series keeps its local
time, so a 06:00 class stays at 06:00.

## Events

Admins add challenges, hikes and workshops at **Events**. Each has a start and an end,
which can be hours or weeks apart: a month-long challenge is just a long event, with no
progress tracking.

- **Draft, then published.** A new event is a draft that only staff see. Publishing puts
  it in members' Events tab and on the public site. Featured events lead both lists.
- **Who can register.** Members whose membership is active today (the same rule as the
  door). Others see events and are told to renew. Registration closes when the event
  starts, or at an earlier time the admin sets.
- **Spots.** A limit is optional. When it's reached the button says Full; there is no
  waiting list. Once someone has a spot, the price can't change and the limit can't drop
  below the spots taken.
- **Paid events** are paid with an M-Pesa prompt from the member's phone. The spot is held
  while the prompt is out and given up if it fails. The desk can also give a spot for cash
  or an M-Pesa code. Each payment sends a receipt.
- **Cancelling.** A member who gives up a paid spot gets no refund. When the gym cancels
  someone's spot, or the whole event (with a reason, sent to everyone by SMS and to their
inbox), each payment
  becomes a refund to send. The app can't send money back, so admins send it themselves and
  mark each one refunded with a note, such as the M-Pesa code. Money that arrives after a
  spot was lost is listed the same way.
- **Share to WhatsApp.** After publishing or cancelling, the event page offers a WhatsApp
  link with the announcement filled in, for the gym's own group. Nothing is sent until the
  admin picks the chat and presses send.

Event payments are kept apart from membership payments: they don't count as sign-ups, and
they show on their event rather than under Payments. Revenue counts them until refunded.
The admin schedule shows events starting that week.

## Notifications

Everyone has an **Inbox** (members in their tabs, staff and instructors in theirs), with
the unread count on the tab. Opening a notification marks it read and goes to what it's
about. Members can turn on **push** for each phone or computer from the Inbox; on an iPhone
that works only once the app is added to the home screen.

Some go by themselves, only between 08:00 and 20:00 gym time, once each:

| When | Who | How |
| --- | --- | --- |
| 7 to 2 days before a membership ends | the member | inbox and push |
| The day before | the member | inbox, push and SMS |
| The day it ends, and up to 3 days after | the member | inbox and push |
| 14 days before a student moves to a standard plan | the member | inbox and push |
| A class in the next 7 days is cancelled, moved or changed | active members and the coach | inbox and push |
| A shift is added, changed or cancelled | the person on it | inbox and push |
| An event's time or place changes, or it's cancelled | people going | inbox and push |

Admins send their own at **Notifications**: to everyone, active or expired members, a type
of plan, members whose plan ends soon, the people going to an event, or staff. A message
goes now or at a set time (scheduled ones can be cancelled until then), always to the inbox
and by push, and by SMS when the admin ticks it.

- **SMS allowance.** Each gym has 400 campaign SMS parts a month (`CAMPAIGN_SMS_PER_MONTH`).
  A message that needs more than what's left goes by inbox and push only, and the composer
  says so before sending. Receipts, reminders and set-password links never count.
- **Opting out.** Members can turn off gym news by SMS in their Inbox. Receipts and the
  day-before reminder still come.
- Each SMS starts with the gym's name. Long or non-Latin text takes more parts; the
  composer counts them.

## Inventory

**Inventory** lists the gym's equipment and its stock. Admins, front-desk staff and
instructors all see it.

- **Equipment** is in service, under maintenance or retired. Anyone on the team can report
  a problem, which takes it out of service and opens a repair saying what's wrong. Only an
  admin puts it back in service or retires it; retiring is final.
- **Repair costs.** Putting equipment back in service asks what the repair cost and how it
  was paid. A cost becomes a Repairs expense. A free repair records nothing.
- **Buying equipment.** Adding equipment with a price can record it as an Equipment
  expense. Leave that off for equipment bought before the gym used the app.
- **Stock** is anything counted and reordered. The team records stock received, used, or
  recounted, and each change is kept in the item's history. Using more than is on hand is
  refused; a recount fixes a wrong number. An item below its reorder level is flagged.
- **Stock bought.** When an admin records stock received with what it cost, the cost
  becomes a Supplies expense. The desk records quantities only.

Equipment under maintenance and stock to reorder show under Needs attention on the
dashboard. Expenses are listed in Django admin for now; their own screen comes next.

## Dashboard

The admin home shows, in the gym's time zone:

- **Sign-ups**: members counted on the day of their first paid payment. People onboarded
  who haven't paid don't count, and neither do voided payments.
- **Active memberships**: memberships with a paid period covering the day, by plan
  category. A family membership counts once; the plan row also says how many people it
  covers.
- **Revenue**: paid payments by the month they were paid, split M-Pesa and cash.
- **Needs attention**: visit requests waiting, M-Pesa prompts unanswered after 3 minutes,
  event refunds to send, memberships ending within 7 days, equipment under maintenance and
  stock to reorder.

## Scheduled jobs

One command, `run_scheduled_jobs`, runs every job. Each run does all of them. They're
idempotent and cheap, so they run every 5 minutes, and a gym's memberships expire within
minutes of its own midnight wherever it is.

| Job | Does |
| --- | --- |
| `expire_subscriptions` | Marks memberships whose paid time has ended as expired |
| `expire_visit_requests` | Closes visit requests nobody answered before their day |
| `check_payments` | Asks M-Pesa about prompts still unanswered after a minute |
| `extend_schedules` | Fills weekly classes and shifts in 12 weeks ahead |
| `send_due_campaigns` | Sends scheduled messages whose time has come |
| `send_alerts` | Sends the membership reminders above, in each gym's daytime |
| `deliver_queued` | Retries SMS and push still waiting after 2 minutes |

- A Postgres advisory lock skips a run while another is still going.
- A failing job is logged and reported to Sentry. The others still run, and the run exits
  non-zero so it shows as failed.
- In Docker it runs as the `scheduler` service; on Render, as the `gym-jobs-dev` Cron Job
  in `render.yaml`.

## Still to come

Email (once a provider is chosen), an Expenses screen with monthly repeats and receipt
photos, reports, the ZKTeco door reader and staff clock-in.
