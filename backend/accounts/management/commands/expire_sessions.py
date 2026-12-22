from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import LoginSession


class Command(BaseCommand):
    help = "Remove expired JWT sessions."

    def handle(self, *args, **options):
        LoginSession.objects.filter(expires_at__lte=timezone.now()).delete()
