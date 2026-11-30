from django.core.management.base import BaseCommand

from foods.autofill import fill_missing_nutrition


class Command(BaseCommand):
    help = "Lets Claude Haiku fill in missing nutritional values now, like the background job does every 5 minutes."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="At most this many foods")

    def handle(self, *args, limit=None, **options):
        report = fill_missing_nutrition(limit=limit)
        for title in report.filled:
            self.stdout.write(f"Filled {title}")
        for title in report.failed:
            self.stderr.write(f"Failed {title}")
        self.stdout.write(self.style.SUCCESS(str(report).capitalize()))
