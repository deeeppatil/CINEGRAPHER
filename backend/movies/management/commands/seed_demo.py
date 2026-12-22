from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from movies.models import Credit, Genre, Keyword, Movie, MovieRelease, Person

# Keys remain stable if a user saves a demo film. Artwork uses the order below.
FILMS = [
    ("signal", "A Signal in the Rain", "en", 116, "Mystery|Thriller", "radio",
     "During a monsoon blackout, a late-night radio host picks up a broadcast from tomorrow. "
     "The next name on the missing persons list is her own.", 7, -3),
    ("last-ferry", "The Last Ferry", "hi", 104, "Drama|Music", "homecoming",
     "A musician returns to her island on the final ferry of the season. On deck, she hears "
     "a stranger playing an unfinished song she left behind years ago.", -30, -10),
    ("june", "Borrowed June", "ta", 92, "Comedy|Adventure", "road trip",
     "Two friends borrow a bus for a wedding and lose the map. Every wrong turn adds "
     "another passenger to their improbable procession.", 28, 42),
    ("orbit", "Orbit Zero", "en", 135, "Science Fiction|Adventure", "isolation",
     "A stranded astronaut has one orbit left to repair her ship. Then a voice on the radio "
     "offers a shortcut through the storm.", -4, -8),
    ("night", "Night Run", "ja", 108, "Action|Thriller", "chase",
     "A courier races through Tokyo with a single roll of film, a broken watch and a city "
     "full of people who want to stop him.", -13, 8),
    ("petals", "Petals", "hi", 122, "Romance|Drama", "homecoming",
     "Two childhood friends meet again at a flower market on the last day of spring. "
     "One is about to leave the city for good.", -1, -15),
    ("hollow", "The Hollow", "en", 98, "Horror|Mystery", "isolation",
     "A surveyor finds a cabin in the woods that appears on no map. Inside, someone "
     "has set a place for her at the table.", 16, 30),
    ("tide", "High Tide", "pt", 89, "Adventure|Drama", "ocean",
     "After a long absence, a competitive surfer returns to the coast to face the wave "
     "that ended his career.", -22, -11),
    ("hours", "After Hours", "fr", 111, "Music|Drama", "jazz",
     "A trumpet player spends one final night in a Paris jazz club, searching for "
     "the friend who taught him to improvise.", 3, -12),
]
CAST = [
    ("Mira Shah", "Anya"), ("Dev Rao", "Jay"), ("Nina Bell", "Eva"),
    ("Ren Ito", "Haruto"), ("Sara Iyer", "Leela"), ("Leo Cruz", "Alex"),
]


def named(model, name):
    obj, _ = model.objects.update_or_create(
        provider="demo", external_id=name.lower().replace(" ", "-"), defaults={"name": name}
    )
    return obj


class Command(BaseCommand):
    help = "Create or refresh nine fictional films and their regional releases."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        for i, film in enumerate(FILMS):
            key, title, language, minutes, genres, keyword, synopsis, india, usa = film
            movie, _ = Movie.objects.update_or_create(
                provider="demo", external_id=key,
                defaults={
                    "title": title, "language": language,
                    "runtime_minutes": minutes, "synopsis": synopsis,
                    "poster_path": f"demo:{i}",
                    "backdrop_path": f"demo:{key}" if i in (0, 1, 3) else "",
                },
            )
            movie.genres.set([named(Genre, name) for name in genres.split("|")])
            movie.keywords.set([named(Keyword, keyword)])
            movie.credits.all().delete()
            director = ("Riya Vale", "Theo Park", "Elena Dias")[i % 3]
            Credit.objects.create(movie=movie, person=named(Person, director), job="Director")
            for order in range(3):
                actor, role = CAST[(i + order) % len(CAST)]
                Credit.objects.create(movie=movie, person=named(Person, actor), job="Actor",
                                      character=role, billing_order=order)
            for country, offset in (("IN", india), ("US", usa)):
                MovieRelease.objects.update_or_create(
                    movie=movie, country=country, defaults={"release_date": today + timedelta(days=offset)},
                )
        self.stdout.write(self.style.SUCCESS(f"Prepared {len(FILMS)} demo movies."))
