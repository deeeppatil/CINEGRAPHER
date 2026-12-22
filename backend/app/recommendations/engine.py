"""Content ranking independent of HTTP, database models and catalogue providers."""
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


@dataclass
class Film:
    id: int
    title: str
    genres: dict[str, str] = field(default_factory=dict)
    keywords: dict[str, str] = field(default_factory=dict)
    actors: dict[str, str] = field(default_factory=dict)
    directors: dict[str, str] = field(default_factory=dict)
    synopsis: str = ""


@dataclass
class Preferences:
    user_id: int
    watched: set[int] = field(default_factory=set)
    favourites: set[int] = field(default_factory=set)
    genres: set[str] = field(default_factory=set)
    ratings: dict[int, int] = field(default_factory=dict)
    votes: dict[int, str] = field(default_factory=dict)

    @property
    def known(self):
        return self.watched | self.favourites | self.ratings.keys() | self.votes.keys()

    def affinity(self, movie_id):
        value = 0.25 if movie_id in self.watched else 0.0
        if movie_id in self.favourites:
            value += 1.0
        if movie_id in self.ratings:
            value += (self.ratings[movie_id] - 5.5) / 4.5
        value += {"must_watch": 1.0, "timepass": 0.1, "skip": -1.0}.get(
            self.votes.get(movie_id), 0.0
        )
        return value


@dataclass(frozen=True)
class Suggestion:
    movie_id: int
    score: float
    reason: str


class Recommender(Protocol):
    def rank(self, films: list[Film], preferences: Preferences,
             source: int, focus: str) -> list[Suggestion]: ...


FIELDS = ("actors", "genres", "directors", "keywords", "synopsis")
WEIGHTS = {
    "balanced": (0.20, 0.25, 0.15, 0.20, 0.20),
    "actors": (0.75, 0.10, 0.05, 0.05, 0.05),
    "genre": (0.05, 0.75, 0.05, 0.08, 0.07),
    "director": (0.06, 0.08, 0.75, 0.06, 0.05),
    "style": (0.00, 0.20, 0.10, 0.35, 0.35),
}
REQUIRED = {"actors": "actors", "genre": "genres", "director": "directors"}


def similarities(documents, sources):
    if not any(documents):
        return np.zeros((len(documents), len(sources)))
    # Input tokens are complete catalogue IDs or already-tokenized synopsis terms.
    matrix = TfidfVectorizer(analyzer=lambda tokens: tokens, sublinear_tf=True).fit_transform(documents)
    return cosine_similarity(matrix, matrix[sources])


def explanation(film, source, field_name, terms):
    if field_name == "synopsis":
        shared = set(terms[film.id]).intersection(terms[source.id])
        phrase = max(sorted(shared), key=len)
        return f'Both synopses mention “{phrase}”.'
    values = getattr(film, field_name)
    common = [name for key, name in values.items() if key in getattr(source, field_name)]
    if field_name == "actors":
        return f'Both films feature {" and ".join(common[:2])}.'
    if field_name == "directors":
        return f"{common[0]} directed both films."
    if field_name == "genres":
        if len(common) > 1:
            return f"Both blend {common[0].lower()} and {common[1].lower()}."
        return f"Both are {common[0].lower()} films."
    return f'Both explore the theme of {common[0]}.'


class ContentRecommender:
    def rank(self, films, preferences, source, focus):
        index = {film.id: i for i, film in enumerate(films)}
        if source not in index:
            return []
        known = preferences.known
        anchor = films[index[source]]
        references = [anchor] + [f for f in films if f.id in known and f.id != source]
        sources = [index[f.id] for f in references]
        analyze = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).build_analyzer()
        terms = {film.id: analyze(film.synopsis) for film in films}
        weights = dict(zip(FIELDS, WEIGHTS[focus]))
        parts = {}
        for name, weight in weights.items():
            documents = [terms[f.id] if name == "synopsis" else list(getattr(f, name)) for f in films]
            parts[name] = similarities(documents, sources) * weight

        # Only compare candidates against this viewer's reference films, never
        # construct a catalogue-wide square matrix. Keep the selected film dominant.
        similarity = sum(parts.values())
        affinity = np.array([preferences.affinity(f.id) for f in references])
        profile = similarity @ affinity / max(1.0, np.abs(affinity).sum())
        ranked = []
        for row, film in enumerate(films):
            if film.id in known or film.id == source:
                continue
            required = REQUIRED.get(focus)
            if required and not parts[required][row, 0]:
                continue
            direct = similarity[row, 0]
            if direct <= 0:
                continue
            favourite = next((title for key, title in film.genres.items()
                              if key in preferences.genres), None)
            score = 0.7 * direct + 0.25 * profile[row] + (0.05 if favourite else 0)
            reason_field = required or max(parts, key=lambda name: parts[name][row, 0])
            reason = explanation(film, anchor, reason_field, terms)
            if favourite and reason_field != "genres":
                reason += f" {favourite} is one of your favourites."
            ranked.append(Suggestion(film.id, float(score), reason))
        return sorted(ranked, key=lambda item: (-item.score, item.movie_id))
