from django.core.management.base import BaseCommand

from movies.providers import expire_catalogues


class Command(BaseCommand):
    help = "Remove old provider metadata without deleting user activity."

    def handle(self, *args, **options):
        expire_catalogues()
