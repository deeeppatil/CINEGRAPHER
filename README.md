# Cinegrapher

Cinegrapher helps people decide what to watch and whether a film is worth their time.

Discover movies, compare reviews and check the Watch-Worthy Meter. Save a watchlist, track films you’ve watched and get suggestions based on your mood or viewing history. React talks to Django REST Framework through a versioned API. PostgreSQL stores the catalogue and user relationships. See the [architecture and API](docs/architecture.md) or [deployment instructions](#deployment).

## Start locally

Use Docker Desktop with Linux containers and Docker Compose. Run commands from the project root.

1. On a fresh checkout, copy the sample settings once. Skip this if you already have a local `.env`.

   ```powershell
   Copy-Item .env.example .env
   ```

   On macOS or Linux use `cp .env.example .env`. Replace both example signing keys and the database password before first startup. Generate a separate random value for each with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. When upgrading from Phase 2, add just the missing `JWT_SIGNING_KEY` to your existing settings.

2. Start the services and load the optional demo films.

   ```sh
   docker compose up --build -d --wait
   docker compose exec backend python manage.py seed_demo
   docker compose exec backend python manage.py seed_meter
   ```

   PostgreSQL runs on port 5433 on the host. Django applies migrations on startup. Vite proxies requests under `/api` to Django. All published ports bind to the local machine.

3. Open the [preview](http://127.0.0.1:5173/), [Swagger UI](http://127.0.0.1:8000/api/v1/docs/), [OpenAPI schema](http://127.0.0.1:8000/api/v1/schema/?format=json) or [health check](http://127.0.0.1:8000/api/v1/health/).

The seed command creates nine fictional movies with original illustrative artwork and sample credits. It updates only the demo catalogue, including dates relative to the day you run it. Running it again keeps the same movie IDs. The fictional films have no trailers. Switch from India to the US in the header to see *A Signal in the Rain* move from Upcoming to Now released. Other regions have no demo release dates.

Use `docker compose logs -f` to inspect services and `docker compose down` to stop them. PostgreSQL data persists in a named volume. Changing the password in the environment after initialization does not change an existing database role's password.

## Environment

Keep `.env` at the project root and out of version control. It is read by Django and Compose. The frontend receives only a development proxy target.

| Variable | Purpose |
| --- | --- |
| DJANGO_SECRET_KEY | Required private Django signing key |
| JWT_SIGNING_KEY | Required separate private signing key for API tokens |
| CSRF_TRUSTED_ORIGINS | Optional comma-separated origins for trusted proxies. The development proxy preserves the original host |
| DJANGO_DEBUG | Enable only for local development |
| DJANGO_ALLOWED_HOSTS | Comma-separated hostnames, including the Compose service name `backend` for Vite |
| POSTGRES_PASSWORD | Local database password used when creating the volume |
| DATABASE_URL | PostgreSQL connection string. The sample points to the host port. Compose supplies the internal database address to Django |
| TMDB_READ_ACCESS_TOKEN | Backend-only TMDB API Read Access Token. Leave empty for local demo mode |
| MOVIE_PROVIDER | `auto` selects TMDB when a token is present and demo when debugging without one. Set `demo` or `tmdb` to force a source |
| METER_MIN_VOTES | Positive integer, default 5. Run `docker compose up -d --wait` after changing it in `.env` |
| API_PROXY_TARGET | Optional Vite server setting. Defaults to http://127.0.0.1:8000 outside Docker |
| API_ORIGIN | Vercel build setting only. Use the Render API HTTPS origin without a trailing slash |

## Live catalogue

Copy the API Read Access Token from [TMDB account settings](https://www.themoviedb.org/settings/api) into `TMDB_READ_ACCESS_TOKEN` in the root `.env`. Omit the Bearer prefix. Keep the token out of frontend settings and version control. Apply the change with `docker compose up -d --wait`. With debug off, automatic mode requires a token. A provider error returns an error to the UI instead of switching to demo data.

Use the [discovery endpoint](http://127.0.0.1:8000/api/v1/movies/?listing=trending&region=IN) and open a result in the browser to check live data, posters and credits. Video availability varies by film. The browser loads artwork from the image CDN and only opens a YouTube embed on request. API authentication stays on the Django server.

The backend uses a process-local response cache with a 15-minute ceiling. It respects shorter Cache-Control lifetimes and skips private, no-cache and no-store responses. Normalized movie metadata is refreshed on detail lookup. Compose runs `python manage.py expire_catalogue` at startup and hourly to clear metadata over 24 hours old. Keep this job running when hosting Django elsewhere. It retains identity keys and user activity. Check the [current API terms](https://www.themoviedb.org/api-terms-of-use) before deployment. The current terms page was inaccessible during development, so the retention limit still needs verification.

The footer credits follow [TMDB's attribution guidance](https://developer.themoviedb.org/docs/faq). This product uses the TMDB API but is not endorsed or certified by TMDB.

## Accounts and reviews

Open [Create account](http://127.0.0.1:5173/signup) or [Log in](http://127.0.0.1:5173/login) using your username and password. The country selector updates your profile when signed in. Open a film and scroll to Ratings & reviews. You can save it to either or both lists, set a 1–10 rating, write a review and mark spoilers. Your profile shows four private collections. Public reviews show your username. A spoiler flag hides the text in the UI until clicked.

To set up a local moderator, run `docker compose exec backend python manage.py createsuperuser`, choose a username, email, two-letter country code and password, then visit [Django admin](http://127.0.0.1:8000/admin/). Reviewers with staff access and change permissions for both reviews and reports can hide a review and resolve a report together. Staff can also dismiss reports, hide reviews or restore them. Edits preserve moderation status.

The frontend uses same-origin requests and keeps the five-minute access JWT in memory. Django rotates the seven-day refresh JWT in an HttpOnly, SameSite=Strict cookie scoped to the auth routes. Secure cookies are required when debug is off. Each browser login has a server-side session. Logout invalidates that session immediately. The cleanup service removes expired sessions hourly. For API client instructions see [authentication](docs/architecture.md#authentication).

## Watch-Worthy Meter

Open a movie to see the total and the percentage and count for Must Watch, Timepass and Skip. The verdict uses votes from all countries. Before the minimum the meter says “Not enough votes yet”. After that, the option with the most votes wins. A tie for first gives “Mixed”.

Sign in to vote. The server checks your account's country against the first public release date, using the same UTC calendar as the listings. Voting opens on that date. A missing country date keeps voting closed. Changing your choice replaces the previous vote. You can withdraw it even if you move to a country where the movie hasn't opened.

The optional `seed_meter` command adds 42 sample votes to the fictional catalogue using disabled accounts with unusable passwords. It leaves live provider movies untouched. With the default threshold, *Orbit Zero* starts at 70% Must Watch, *The Last Ferry* has a tie and *Petals* needs one more vote. Select India and then the US on *A Signal in the Rain* to compare voting availability.

## Next-watch recommendations

New accounts start with a [favourites picker](http://localhost:5173/favourites). Choose at least one film and one genre to continue or select **Explore first** to browse. You can edit favourites later from your profile or [For you](http://localhost:5173/for-you).

Try **Orbit Zero** and **Adventure** with the demo catalogue. Select **Same director** to find other films directed by Riya Vale. Switch to **Same actors**, **Same genre**, **Similar style** or **Best match** to compare suggestions. Each card explains the connection. Use **Based on** to change the starting film or **Find my next film** beside a watched title in your profile.

The scikit-learn ranker uses your watched history, ratings, meter votes and favourites. It leaves out all films in those four groups. Watchlist-only films remain eligible. Upcoming films display their opening date in your account's release country. A missing date is shown as unconfirmed.

After upgrading from Phase 4, run `docker compose up -d --build --wait` to install the new Python dependencies. No new environment variables or database migrations are required.

## Mood recommendations

Open [Moods](http://127.0.0.1:5173/moods) and choose Happy, Sad, Excited, Relaxed, Romantic, Scared or Thoughtful. **Match my mood** looks for films that fit your selection. **Change my mood** shows the target mood and ranks films for it. Try [Sad to Happy](http://127.0.0.1:5173/moods?mood=sad&mode=change) in the demo to see the road trip comedy *Borrowed June*.

Anyone can try mood picks. Signing in removes watched films from your results. Language means original language, available time is an inclusive runtime limit, and era uses the first public release in the selected country. Films missing a runtime or regional date drop out when you apply the corresponding filter. Upcoming films show their local opening date.

Edit [moods.json](backend/recommendations/moods.json) to adjust genre and keyword weights, the target for each mood, and optional explanations. Use lowercase catalogue names and positive integer weights. Higher weights contribute more to the score. Keep each custom reason keyed to a keyword in the same profile.

After editing, validate the profiles and reload the backend.

```sh
docker compose exec backend python manage.py check
docker compose restart backend
```

## Checks

```sh
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test
docker compose exec backend python manage.py spectacular --validate --fail-on-warn --file /tmp/schema.yml
docker compose exec frontend npm run build
docker compose run --rm --no-deps -T backend python smoke_production.py
```

Django creates and removes a separate test database. The local Compose role can create it. The frontend build runs TypeScript checks before bundling. Source edits in `backend/` and `frontend/src/` are mounted into the containers. Rebuild after changing dependencies or the Vite configuration.

The smoke test runs Gunicorn with disposable signing keys and the demo provider in a temporary container. It checks database connectivity, migration status, HTTPS redirects and HSTS via simulated proxy headers, hashed admin CSS, CSRF, docs and API responses. It requires the local Compose database to be running and migrated.

For desktop and mobile browser tests, start the local services with the demo provider and refresh the date-relative fixtures using `docker compose exec backend python manage.py seed_demo`. Use Node.js 22.12+ and run the following from `frontend/`.

```sh
npm ci
npx playwright install chromium
npm run test:e2e
```

On Windows with Microsoft Edge, skip the Chromium install and run `$env:PLAYWRIGHT_CHANNEL='msedge'` before `npm run test:e2e`. The tests visit the local Vite server and leave viewer accounts untouched.

## Deployment

The [Render Blueprint](render.yaml) defines a Django web service, managed PostgreSQL 17 and an hourly cleanup job. [Vercel configuration](frontend/vercel.mjs) routes API calls to Render and browser navigation to React. Review the paid Render plans and current [TMDB API terms](https://www.themoviedb.org/api-terms-of-use) before publishing. The hosting resources are created only when you apply the configuration.

1. Push the project to a repository accessible to both providers. Keep the root `.env` private. Decide on a stable HTTPS frontend origin such as `https://your-app.vercel.app`. Avoid wildcard preview origins.
2. On Render, create a [Blueprint](https://render.com/docs/blueprint-spec) from the repository root. Review the web, database and cron plans. Set `DJANGO_SECRET_KEY` and `JWT_SIGNING_KEY` to two independent values generated with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Set `TMDB_READ_ACCESS_TOKEN` to your TMDB API read token and `CSRF_TRUSTED_ORIGINS` to the exact frontend origin without a trailing slash. The Blueprint injects the internal `DATABASE_URL` into both services. To use an existing PostgreSQL database, remove the `databases` block and replace both `fromDatabase` mappings with `sync: false`. Set the same private database URL on both services.
3. Check the migration and startup logs, then open `https://YOUR-API.onrender.com/api/v1/health/`. Expect an HTTP 200 with `{"status":"ok"}`. Render supplies `RENDER_EXTERNAL_HOSTNAME`. For a custom backend hostname, add it to `DJANGO_ALLOWED_HOSTS`. Run `python manage.py createsuperuser` in the Render web shell for moderation. Open `/admin/` directly on Render.
4. On Vercel, import the repository, choose `frontend` as the root and Vite as the framework. Set `API_ORIGIN=https://YOUR-API.onrender.com` for the build. Do not append `/api` or a trailing slash. Keep all database, JWT and TMDB credentials on Render. Deploy with the committed lockfile and [programmatic configuration](https://vercel.com/docs/project-configuration/vercel-ts). If Vercel assigns a different domain, update the exact trusted origin on Render. Redeploy Vercel after changing its API origin.
5. Verify `/api/v1/health/` through Vercel, reload a deep link such as `/moods?mood=happy`, sign up, refresh the page and log out. Confirm that cookies rotate and the session ends. Check a live poster, trailer, regional date, recommendation and vote. Verify the hourly cleanup job succeeds. Do not run demo seeds against the hosted catalogue.

The web service runs migrations before deployment. Its [startup script](backend/start.sh) runs Django deployment checks, collects static files and starts Gunicorn with one threaded worker. The [production settings](backend/config/production.py) assume a trusted HTTPS proxy that overwrites `X-Forwarded-Proto`. HSTS applies to the API host for one year. Django checks W005 and W021 are explicitly silenced because subdomain coverage and preload require a domain owner's decision. Other deployment warnings block startup. Cache and throttle counters are process-local. Configure shared caching before scaling to multiple workers or instances.
