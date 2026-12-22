import { useState } from 'react'
import { ArrowUpRight, Bookmark, Check, ChevronLeft, ChevronRight, Flame, CalendarDays, Clapperboard, SlidersHorizontal } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useApi, type Movie, type Page } from '../api/catalogue'
import { api, useAction, useResource, useUser } from '../api/session'
import { Grid, Metadata, Notice, Poster } from '../components/Films'

const lists = [
  ['trending', 'Trending', Flame], ['released', 'Now released', Clapperboard], ['upcoming', 'Upcoming', CalendarDays],
] as const

function SaveFilm({ id }: { id: number }) {
  const state = useResource<{ watchlist: boolean }>('movies/' + id + '/community/', 200)
  const { run, busy, error } = useAction()
  const saved = state.data?.watchlist
  return <>
    <button className="secondary" aria-pressed={saved} disabled={busy || !state.data} onClick={() => run(async () => {
      await api('me/watchlist/' + id + '/', saved ? 'DELETE' : 'PUT')
      state.replace({ watchlist: !saved })
    })}>
      {saved ? <Check size={18} /> : <Bookmark size={18} />} {saved ? 'In watchlist' : 'Watchlist'}
    </button>
    {state.error && <button className="subtle" onClick={state.retry}>Retry watchlist</button>}
    {error && <p role="alert" className="feedback">{error}</p>}
  </>
}

function Scene({ film }: { film: Movie }) {
  const [failed, setFailed] = useState(false)
  const demo = film.backdrop.startsWith('demo:')
  if (!film.backdrop || failed) return (
    <div className="poster-scene" aria-hidden><Poster movie={film} priority /></div>
  )
  return (
    <div className="scene" aria-hidden>
      {demo ? <div className={'scene-art ' + film.backdrop.slice(5)} /> : <>
        <img className="scene-glow" src={film.backdrop} alt="" />
        <img className="scene-art" src={film.backdrop} alt="" fetchPriority="high" onError={() => setFailed(true)} />
      </>}
    </div>
  )
}

function Spotlight({ films, demo }: { films: Movie[]; demo?: boolean }) {
  const [index, change] = useState(0)
  const user = useUser()
  const withArt = films.filter(m => m.backdrop)
  const slides = (withArt.length ? withArt : films).slice(0, 5)
  if (!slides.length) return null
  const current = index % slides.length
  const film = slides[current]
  const url = '/movies/' + film.id
  const step = (direction: number) => change(i => (i + direction + slides.length) % slides.length)
  return (
    <section className="wrap spotlight" aria-label="Featured movies" aria-roledescription="carousel"
      onKeyDown={e => {
        if (e.key === 'ArrowLeft') step(-1)
        if (e.key === 'ArrowRight') step(1)
      }}>
      <Scene key={film.id} film={film} />
      <div className="feature-text">
        <p className="eyebrow spotlight-label">In the spotlight {demo && <span>Demo</span>}</p>
        <div aria-live="polite" aria-atomic="true">
          <div key={film.id} className="feature-copy">
            <h1 className={film.title.length > 29 ? 'long-title' : ''}>{film.title}</h1>
            <Metadata movie={film} />
            {film.synopsis && <p className="summary line-clamp-3">{film.synopsis}</p>}
          </div>
        </div>
        <div className="feature-actions">
          <Link to={url} className="primary">View details <ArrowUpRight size={19} /></Link>
          {user ? <SaveFilm key={film.id} id={film.id} /> :
            <Link className="secondary" to="/login" state={{ from: url + '#community' }}>
              <Bookmark size={18} /> Watchlist
            </Link>}
        </div>
      </div>
      {slides.length > 1 &&
        <div className="slide-controls" role="group" aria-label="Choose a featured movie">
          <button className="slide-arrow" aria-label="Previous featured movie" onClick={() => step(-1)}><ChevronLeft /></button>
          {slides.map((movie, i) =>
            <button className="slide-poster" key={movie.id} aria-label={'Show ' + movie.title}
              title={movie.title} aria-pressed={current === i} onClick={() => change(i)}>
              <Poster movie={movie} priority />
            </button>)}
          <button className="slide-arrow" aria-label="Next featured movie" onClick={() => step(1)}><ChevronRight /></button>
        </div>}
    </section>
  )
}

export function Home({ region, demo }: { region: string; demo?: boolean }) {
  const [params, setParams] = useSearchParams()
  const listing = lists.find(([id]) => id === params.get('listing'))?.[0] || 'trending'
  const page = params.get('page') || '1'
  const featured = useApi<Page<Movie>>('movies/?listing=trending&region=' + region)
  const isDefault = listing === 'trending' && page === '1'
  const other = useApi<Page<Movie>>(isDefault ? null :
    'movies/?' + new URLSearchParams({ listing, region, page }))
  const state = isDefault ? featured : other
  return (
    <>
      {featured.data ? <Spotlight films={featured.data.results} demo={demo} />
        : featured.error ? !isDefault && <div className="wrap"><Notice {...featured} /></div>
        : <div role="status" aria-label="Loading featured movie" className="wrap spotlight motion-safe:animate-pulse" />}
      <section className="wrap catalogue" id="catalogue">
        <div className="tabs discovery-tabs">
          {lists.map(([id, label, Icon]) =>
            <button key={id} aria-pressed={listing === id} onClick={() => setParams({ listing: id })}>
              <Icon size={19} />{label}
            </button>)}
          <Link className="secondary ml-auto" aria-label="Filters" to="/browse"><SlidersHorizontal size={16} /><span>Filters</span></Link>
        </div>
        <Grid state={state} dates={listing !== 'trending'} paginate={next => {
          setParams({ listing, page: String(next) })
          document.getElementById('catalogue')?.scrollIntoView()
        }} />
      </section>
    </>
  )
}
