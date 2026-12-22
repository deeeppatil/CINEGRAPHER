import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, CalendarDays, Clapperboard, Play, Star, UserRound, X } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { dateLabel, useApi, type Details, type Movie, type Page } from '../api/catalogue'
import { Grid, Metadata, Notice, Poster } from '../components/Films'
import { Community } from '../components/Community'
import { WatchMeter } from '../components/WatchMeter'
import { useUser } from '../api/session'

function Trailer({ movie, close }: { movie: Details; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog className="trailer-player" ref={ref} aria-label={movie.title + ' trailer'}
      onCancel={close} onClick={event => { if (event.target === event.currentTarget) close() }}>
      <div>
        <header><h2>{movie.title}</h2><button onClick={close} aria-label="Close trailer"><X /></button></header>
        <iframe title={movie.title + ' trailer'}
          src={'https://www.youtube-nocookie.com/embed/' + movie.trailer + '?autoplay=1'}
          allow="autoplay; encrypted-media; picture-in-picture" allowFullScreen />
      </div>
    </dialog>
  )
}

function Credits({ movie, region }: { movie: Details; region: string }) {
  const [playing, setPlaying] = useState(false)
  const [expanded, setExpanded] = useState(false)
  useEffect(() => { document.title = movie.title + ' · Cinegrapher' }, [movie])
  return (
    <>
      <article className="detail">
        <Poster movie={movie} priority />
        <div className="detail-copy">
          <h1>{movie.title}</h1>
          <Metadata movie={movie} />
          <p className="summary">{movie.synopsis || 'No synopsis available.'}</p>
          <dl>
            <div>
              <dt><Clapperboard size={16} />Director</dt>
              <dd>{movie.directors.join(', ') || 'Unknown'}</dd>
            </div>
            <div>
              <dt><CalendarDays size={16} />Release ({region})</dt>
              <dd>{movie.release_date ? dateLabel(movie.release_date) : 'Date unconfirmed'}</dd>
            </div>
          </dl>
          <div className="feature-actions">
            {movie.trailer && <button className="primary" aria-haspopup="dialog" onClick={() => setPlaying(true)}>
              <Play fill="currentColor" size={16} /> Watch trailer
            </button>}
            <a className={movie.trailer ? 'secondary' : 'primary'} href="#community"><Star size={17} /> Ratings & reviews</a>
            {!movie.trailer && <span className="text-sm text-neutral-300">No trailer available</span>}
          </div>
        </div>
      </article>
      {playing && movie.trailer && <Trailer movie={movie} close={() => setPlaying(false)} />}
      <WatchMeter id={movie.id} region={region} demo={movie.poster.startsWith('demo:')} />
      <div className="mb-5 mt-12 flex items-center justify-between">
        <h2>Cast</h2>
        {movie.cast.length > 6 &&
          <button className="text-accent" onClick={() => setExpanded(!expanded)}>{expanded ? 'Show less' : 'Full cast'}</button>}
      </div>
      {!movie.cast.length && <p className="text-neutral-400">Cast details unavailable.</p>}
      <div className="cast">
        {movie.cast.slice(0, expanded ? undefined : 6).map((actor, index) => (
          <Link key={index} to={'/browse?' + new URLSearchParams({ actor: actor.id, name: actor.name })}>
            {actor.photo ? <img className="avatar" src={actor.photo} loading="lazy" alt="" /> :
              <span className="avatar"><UserRound size={24} /></span>}
            <div className="min-w-0"><p className="font-medium">{actor.name}</p>
              <p className="text-sm text-neutral-400">{actor.character}</p>
            </div>
          </Link>
        ))}
      </div>
    </>
  )
}

function Similar({ id, region }: { id: string; region: string }) {
  const [page, setPage] = useState(1)
  const state = useApi<Page<Movie>>('movies/' + id + '/similar/?region=' + region + '&page=' + page, 0, true)
  return <>
    <h2 className="mt-12 mb-5" id="similar">Similar movies</h2>
    <Grid state={state} paginate={value => {
      setPage(value)
      document.getElementById('similar')?.scrollIntoView()
    }} />
  </>
}

export function MoviePage({ region }: { region: string }) {
  const { id = '' } = useParams()
  const user = useUser()
  const { error, retry, data } = useApi<Details>('movies/' + encodeURIComponent(id) + '/?region=' + region)
  useEffect(() => {
    if (data && window.location.hash === '#community') document.getElementById('community')?.scrollIntoView()
  }, [data])
  return (
    <section className="movie-page">
      {data && <div className="movie-atmosphere" key={data.id} aria-hidden="true">
        {data.poster.startsWith('demo:') ? <Poster movie={data} priority /> :
          <img src={data.poster || data.backdrop || undefined} alt="" fetchPriority="high"
            onError={({ currentTarget }) => {
              if (data.backdrop && currentTarget.src !== data.backdrop) currentTarget.src = data.backdrop
              else currentTarget.hidden = true
            }} />}
      </div>}
      <div className="wrap catalogue movie-content">
        <Link className="detail-back" to="/">
          <ArrowLeft size={17} /> Discover
        </Link>
        {error ? <Notice error={error} retry={retry} /> : !data ?
          <div className="h-96 rounded-xl bg-white/5 motion-safe:animate-pulse" role="status" aria-label="Loading movie" /> :
          <>
            <Credits key={id} movie={data} region={region} />
            <div id="community"><Community key={id + '-' + user?.id} id={data.id} /></div>
            <Similar key={id} id={id} region={region} />
          </>}
      </div>
    </section>
  )
}
