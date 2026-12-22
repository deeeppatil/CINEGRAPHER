# Cinegrapher architecture

## Project layout

```text
compose.yaml
.env.example
backend/
  app/
    main.py                FastAPI application, middleware and routing
    config.py              Settings from the environment
    models.py              SQLAlchemy models for every table
    cli.py                 migrate, seed_demo, seed_meter, expire_* and createsuperuser
    admin.py               Moderation admin (SQLAdmin) at /admin/
    routers/               Account, Google, movie, community and recommendation endpoints
    providers/             MovieProvider protocol, demo and TMDB implementations
    community/             Watch-Worthy Meter
    recommendations/       Next-watch ranking and mood recommendations
      moods.json           Editable mood weights, explanations and target moods
  tests/                   pytest suite
frontend/
  src/
    app/                   React Router and shared layout
    pages/                 Route components
    components/            Reusable UI
    api/                   HTTP requests
docs/
```

The tables and constraints match the schema the earlier Django backend created, so existing databases keep working unchanged; `python -m app.cli migrate` creates only tables that are missing. PostgreSQL uses local primary keys for relationships. The provider and external ID together identify a movie, genre, keyword or person. The backend MovieProvider protocol isolates requests and response mapping. A separate cleanup service expires metadata. The local movie ID remains stable across refreshes.

## Schema

| Entity | Relationships and data |
| --- | --- |
| User | User with a unique username, case-insensitive unique email and required two-letter region. Many-to-many favourites for movies and genres |
| LoginSession | User, current refresh token identifier and expiry. No raw tokens are stored |
| Movie | Title, language, synopsis, optional positive runtime, artwork paths and refresh timestamp. Many-to-many genres and keywords |
| MovieRelease | One first public release date per movie and country. Index on country and date |
| Genre, Keyword, Person | Provider records with names. People also have profile paths |
| Credit | Movie, person, job and character form a unique credit. Optional billing order |
| Trailer | Unique movie, site and video key, plus title and official flag |
| WatchedEntry, WatchlistEntry | Independent user and movie pairs with creation times |
| Rating | Unique user and movie pair with score from 1 through 10 |
| Review | Unique user and movie pair with text, spoiler flag and visible or hidden status |
| ReviewLike | Unique user and review pair |
| ReviewReport | Unique user and review pair with reason and open, resolved or dismissed status |
| MeterVote | Unique user and movie pair with must_watch, timepass or skip |

Join tables hold favourites, genres and keywords, including pair uniqueness. A film's first public release in a country includes limited theatrical, theatrical, digital, physical and television releases. Premiere events are excluded. A missing release row means the date is unknown. The detail endpoint stores verified dates across countries. Voting uses the same dates, with unknown dates keeping voting closed.

## HTTP API

All routes below are relative to `/api/v1/`. Phases 1 through 6 are live. The generated OpenAPI schema describes the implemented endpoints. The catalogue, mood picks, meter, community summaries and visible reviews are public. Other endpoints require authentication. Lists return 20 items per page, and throttles allow 120 anonymous or 300 authenticated requests per minute. The health endpoint returns HTTP 503 when the database is unavailable.

| Phase | Methods | Routes |
| --- | --- | --- |
| 1 | GET | `health/`, `schema/`, `docs/` |
| 2 | GET | `movies/`, `movies/{id}/`, `movies/{id}/similar/`, `genres/`, `people/`, `languages/`, `regions/` |
| 3 | GET | `auth/csrf/`, `movies/{id}/community/` |
| 3 | POST | `auth/signup/`, `auth/login/`, `auth/refresh/`, `auth/logout/` |
| 3 | GET, PATCH | `me/` |
| 3 | GET | `me/ratings/`, `me/reviews/`, `me/watchlist/`, `me/watched/`, `movies/{id}/reviews/` |
| 3 | PUT, DELETE | `me/watchlist/{movie_id}/`, `me/watched/{movie_id}/`, `reviews/{id}/like/` |
| 3 | GET, PUT, DELETE | `movies/{id}/rating/`, `movies/{id}/review/` |
| 3 | POST | `reviews/{id}/report/` |
| 4 | GET | `movies/{id}/meter/` |
| 4 | PUT, DELETE | `movies/{id}/vote/` |
| 5 | GET, PUT | `me/favourites/` |
| 5 | GET | `recommendations/next/` |
| 6 | GET | `recommendations/mood/` |

## Authentication

1. Call `GET auth/csrf/`. Preserve cookies and send the returned `csrf` value as the `X-CSRFToken` header on each auth POST. The `has_session` flag indicates that the browser supplied a refresh cookie.
2. Send username, email, password and region to `auth/signup/`, or username and password to `auth/login/`. Use the returned `access` value in the `Authorization: Bearer <access>` header for authenticated API requests. Both operations share a limit of ten requests per minute per IP.
3. On reload or access expiry, POST to `auth/refresh/` with the cookie and CSRF header. Each successful refresh replaces the previous token identifier inside a locked database transaction. Auth session routes share a limit of 60 requests per minute per IP.
4. POST to `auth/logout/` with the cookie and CSRF header. The backend deletes the session and clears the cookie. Access checks require a live session. Password changes invalidate existing tokens.

Profile collections use `count`, `next`, `previous` and `results`. They contain only the authenticated user's data for the active movie provider. A GET on a film's community endpoint returns rating count and average, plus your list membership, rating and review if signed in. Each user can update their own score and review via PUT, or remove them via DELETE. Reviews accept up to 5,000 characters and report reasons up to 1,000. Hidden reviews are excluded from the public feed. The owner can still edit or delete their hidden review.

## Watch-Worthy Meter

The public `GET movies/{id}/meter/` endpoint returns `total_votes`, `minimum_votes`, `verdict`, and all three `choices` with counts and percentages. It also includes the applicable region, release date, release status, voting eligibility and the caller's own vote. Anonymous requests may select a region. Authenticated requests use the account's saved region.

Use `PUT movies/{id}/vote/` with `{"choice":"must_watch"}`, `{"choice":"timepass"}` or `{"choice":"skip"}`. The server checks the release through MovieProvider and returns the updated meter, or HTTP 403 for unknown or future dates. The TMDB adapter reuses the detail response cache for this check. A provider outage blocks submissions. A successful DELETE returns 204 and removes only the caller's vote.

The database enforces one vote per user and film. One grouped query calculates totals and the viewer's selection. The verdict compares raw counts after applying the minimum. Percentages are rounded separately to two decimal places and may differ from 100 in aggregate by a rounding unit.

## Next-watch recommendations

Both endpoints require authentication and send private, non-cacheable responses. `PUT me/favourites/` replaces the active catalogue's selection. Pass `movie_ids` with up to 30 local film IDs and `genre_ids` with up to 50 string IDs from `genres/`. Empty arrays clear the selection. Switching providers preserves the previous catalogue's choices.

`GET recommendations/next/?focus=actors&movie_id=4&page=1` returns the selected source, possible sources, up to 12 suggestions with reasons and regional dates, and `has_next`. The optional movie ID must belong to the viewer's history or favourites. The default source is the latest positively weighted watch, then a favourite or another positive signal. Without a source the API returns `needs_setup`. The focus options are `balanced` (default), `actors`, `genre`, `director` and `style`. The three exact match options require at least one shared ID in the requested field.

The provider prepares metadata for ranking. The demo provider uses all nine films. TMDB uses similar or discover results with a trending fallback, fills missing details for up to six reference films and twelve candidates, and includes up to 180 recently cached films with genre data. These limits keep requests bounded and can leave a narrow focus with no matches. No user identifiers, ratings or votes are sent to TMDB.

`ContentRecommender` computes per-field TF-IDF cosine similarity over cast, directors, genres, keywords and synopsis words and word pairs. It compares candidates with up to 40 reference films, mixing recent viewing with strong positive and negative signals. The full known set is excluded regardless of that limit. Ranking combines 70% focus-weighted similarity to the selected film, 25% signed profile similarity and a 5% favourite genre bonus. Every suggestion needs a direct connection to the source. A future collaborative ranker can implement the `Recommender` protocol and replace the engine in `NextView`.

## Mood recommendations

`GET recommendations/mood/?mood=sad&mode=change&language=ta&max_minutes=105&era=2020s&region=IN` returns `mood`, `mode`, `target`, `partial`, `results`, `page` and `has_next`. Each page contains up to 12 cards with a reason and regional release date. Responses are private and non-cacheable. Guests can use the endpoint. Signed-in viewers' watched movies are excluded.

The TMDB client retries dropped connections with bounded backoff. If some detail requests fail, the endpoint ranks the available films and sets `partial` to true. If a temporary outage prevents discovery, it checks up to 180 TMDB records refreshed within the last 15 minutes using the same filters. When an outage leaves no usable matches, the API returns HTTP 503 so the viewer can retry.

| Parameter | Meaning |
| --- | --- |
| `mood` | Required. One of `happy`, `sad`, `excited`, `relaxed`, `romantic`, `scared`, `thoughtful` |
| `mode` | `match` by default or `change` to use the profile's `change_to` target |
| `language` | Two lowercase letters for the original language |
| `max_minutes` | Runtime at most this many minutes, from 1 to 1440 |
| `era` | `before-1980` or a decade from `1980s` through `2020s`, using the first regional release |
| `region` | Two-letter country code. Defaults to the account country or IN for a guest |
| `page` | From 1 to 500, defaults to 1 |

The demo provider supplies the full demo catalogue. The TMDB provider maps configured genre names to catalogue IDs and narrows a [Discover request](https://developer.themoviedb.org/reference/discover-movie) by genre and any active filters. To bound network work, the ranker uses up to 20 candidates from the first provider page. This can miss films outside that pool, including keyword matches in other genres.

The service verifies active filters on stored movie details, sums weights for each distinct matching genre and keyword, removes zero scores and breaks ties by local movie ID. An explanation uses the strongest matching keyword or genres. Configuration loads at backend startup. These suggestions are heuristic and do not depend on a trained mood classifier.

## Catalogue queries

Use `listing=trending` for weekly global trends, `released` for the last 45 days including today, `upcoming` for future dates, or `discover` for general browsing. Select a country using `region`, which defaults to the account region or IN. The browser remembers the selection. Date comparisons use the server's UTC calendar.

Combine title text in `q` with `genre`, `language`, regional release `year` and `actor`. Use option IDs from the lookup endpoints, including `people/?q=...` for actors. Supply a page from 1 to 500. Results include `page`, `has_next` and `results`. Title search takes precedence over trending order. Some filters run on each provider page, so an empty page with `has_next=true` can have later matches.

TMDB search can substitute a worldwide release date for a missing local date. Undated live lists therefore omit unverified dates. Date filters and release windows look up country records with bounded concurrency. The detail endpoint combines the film with credits, keywords, videos and releases, and prefers an official YouTube trailer. See [regional behavior](https://developer.themoviedb.org/docs/region-support) and [appended responses](https://developer.themoviedb.org/docs/append-to-response).
