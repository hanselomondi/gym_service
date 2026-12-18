"""Show the latest SMS and emails, e.g. to pick up an activation link locally.

python manage.py outbox              # last 10 messages
python manage.py outbox --to 0712345678 --last 1 --body-only
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.messaging.models import OutboundMessage


class Command(BaseCommand):
    help = "Show the latest SMS and emails sent by the platform (not in prod)."

    def add_arguments(self, parser):
        parser.add_argument("--to", help="Only messages to this phone number or email")
        parser.add_argument("--last", type=int, default=10, help="How many messages (default 10)")
        parser.add_argument("--body-only", action="store_true", help="Print only the message bodies")

    def handle(self, *args, **options):
        if settings.APP_ENV == "prod":
            raise CommandError("outbox shows message contents and must not run in prod.")
        messages = OutboundMessage.all_tenants.order_by("-created_at")
        if options["to"]:
            to = options["to"]
            try:
                to = normalise_phone(to)
            except InvalidPhoneNumber:
                to = to.lower()
            messages = messages.filter(recipient=to)
        for message in messages[: options["last"]]:
            if options["body_only"]:
                self.stdout.write(message.body)
                continue
            self.stdout.write(
                f"{message.created_at:%Y-%m-%d %H:%M} {message.channel:5} {message.state:6} to {message.recipient}"
            )
            self.stdout.write(f"  {message.body}\n")
