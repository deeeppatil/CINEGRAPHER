from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from community.meter import is_released
from community.models import MeterVote, VoteChoice
from movies.providers.demo import DemoProvider


# Film key, voter country, votes in Must Watch / Timepass / Skip order.
EXAMPLES = (
    ("signal", "US", (5, 2, 1)),
    ("last-ferry", "US", (3, 3, 0)),
    ("orbit", "US", (7, 2, 1)),
    ("petals", "US", (2, 1, 1)),
    ("tide", "US", (1, 2, 4)),
    ("night", "IN", (2, 4, 1)),
)


class Command(BaseCommand):
    help = "Add sample votes from disabled demo accounts to fictional films only."

    @transaction.atomic
    def handle(self, *args, **options):
        provider = DemoProvider()
        movies = {m.external_id: m for m in provider.catalogue()}
        if not movies:
            raise CommandError("Run seed_demo first.")
        created = 0
        for key, region, counts in EXAMPLES:
            movie = movies.get(key)
            if not movie or not is_released(provider.release_date(movie, region)):
                continue
            choices = [choice for choice, count in zip(VoteChoice, counts) for _ in range(count)]
            for index, choice in enumerate(choices, start=1):
                name = f"demo_meter_{region.lower()}_{index}"
                email = name + "@example.invalid"
                user = User.objects.filter(username=name).first()
                if user is None:
                    user = User.objects.create_user(name, email, region=region, is_active=False)
                elif (user.is_active or user.has_usable_password() or user.email != email
                      or user.region.code != region or user.is_staff or user.is_superuser):
                    raise CommandError(f"Demo account name {name} is in use.")
                _, added = MeterVote.objects.get_or_create(
                    user=user, movie=movie, defaults={"choice": choice},
                )
                created += int(added)
        self.stdout.write(self.style.SUCCESS(f"Added {created} demo votes."))
