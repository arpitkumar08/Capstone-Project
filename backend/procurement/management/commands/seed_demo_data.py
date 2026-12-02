from django.core.management.base import BaseCommand

class Command(BaseCommand):
    help = "Deprecated: demo bid records are no longer seeded."

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING("No demo bids were loaded. The bid register starts empty."))
