"""Cron entry point: scheduled-ride reminders, activation, expiry.

Run every minute, e.g.:
    * * * * * cd backend && python manage.py activate_scheduled_rides

Idempotent: reminder flags + conditional updates + activate_due()'s
row lock mean overlapping runs never double-notify or double-create Rides.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.ops.api_schedule import parse_scheduled_for, run_scheduled_maintenance


class Command(BaseCommand):
    help = ("Send 60/15-minute scheduled-ride reminders, activate rides due "
            "within 10 minutes, expire stale unclaimed rides.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--now", default=None,
            help="ISO 8601 override for the current time (testing/ops). "
                 "Naive values are read as Africa/Lagos.")

    def handle(self, *args, **options):
        now = None
        if options["now"]:
            now = parse_scheduled_for(options["now"])
            if now is None:
                raise CommandError("--now must be an ISO 8601 datetime.")
        counts = run_scheduled_maintenance(now=now)
        self.stdout.write(
            "scheduled rides: reminder_60={reminder_60} "
            "reminder_15={reminder_15} activated={activated} "
            "expired={expired}".format(**counts))
