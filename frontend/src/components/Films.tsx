import { ArrowLeft, ArrowRight, Film, RefreshCw } from 'lucide-react'
import { Link } from 'react-router-dom'
import { dateLabel, localeName, type Movie, type Page, type State } from '../api/catalogue'

export function Notice({ error, retry }: Pick<State<unknown>, 'error' | 'retry'>) {
  return (
    <div role="alert" className="my-6 flex flex-wrap items-center gap-4 text-stone-300">
      {error}
      <button className="secondary" onClick={retry}><RefreshCw size={15} /> Retry</button>
    </div>
  )
}

export function Poster({ movie, priority = false }: { movie: Pick<Movie, 'title' | 'poster'>; priority?: boolean }) {
  const index = Number(movie.poster.split(':')[1])
  return (
    <div className="poster" aria-hidden="true">
      <div className="absolute inset-0 grid place-content-center gap-3 px-3 text-center text-sm">
        <Film className="mx-auto" /><span aria-hidden="true">{movie.title}</span>
      </div>
      {movie.poster.startsWith('demo:') ?
        <div className="sprite absolute inset-0" style={{
          backgroundPosition: (index % 3) * 50 + '% ' + Math.floor(index / 3) * 50 + '%',
        }} /> :
        movie.poster && <img className="absolute inset-0 size-full object-contain" alt="" loading={priority ? 'eager' : 'lazy'}
          key={movie.poster} src={movie.poster} onError={e => { e.currentTarget.hidden = true }} />}
    </div>
  )
}

export function Metadata({ movie }: { movie: Movie }) {
  const minutes = movie.runtime_minutes
  const parts = [
    movie.release_date?.slice(0, 4),
    minutes && [Math.floor(minutes / 60) ? Math.floor(minutes / 60) + 'h' : '', minutes % 60 ? minutes % 60 + 'm' : ''].join(' ').trim(),
    movie.genres.slice(0, 3).join(', '), localeName(movie.language),
  ].filter(Boolean)
  return <div className="metadata">{parts.map((part, i) => <span key={i}>{part}</span>)}</div>
}

export function Grid({ state, paginate, dates = false, skip }: {
  state: State<Page<Movie>>
  paginate?: (page: number) => void
  dates?: boolean
  skip?: number
}) {
  const { data, error } = state
  if (error) return <Notice {...state} />
  if (!data) return (
    <div role="status" aria-label="Loading movies" className="film-grid">
      {Array.from({ length: 6 }, (_, i) => <div key={i} className="film-link motion-safe:animate-pulse">
        <div className="poster" /><div className="film-copy"><p className="film-meta">&nbsp;</p><h3>&nbsp;</h3></div>
      </div>)}
    </div>
  )
  const movies = data.results.filter(m => m.id !== skip)
  return (
    <>
      {!movies.length && <p className="py-12 text-center text-neutral-400">
        {data.has_next ? 'No matches on this page. Try the next one.' : 'No movies found here.'}
      </p>}
      <div className="film-grid">
        {movies.map(movie => (
          <Link className="film-link" to={'/movies/' + movie.id} key={movie.id}>
            <Poster movie={movie} />
            <div className="film-copy">
              <p className="film-meta">
                {dates && movie.release_date ? dateLabel(movie.release_date)
                  : [movie.genres[0], localeName(movie.language),
                     movie.runtime_minutes && movie.runtime_minutes + ' min'].filter(Boolean).join(' · ')}
              </p>
              <h3>{movie.title}</h3>
            </div>
          </Link>
        ))}
      </div>
      {paginate && (data.has_next || data.page > 1) &&
        <nav className="mt-9 flex items-center justify-center gap-4" aria-label="Movie pages">
          <button className="secondary" disabled={data.page <= 1} onClick={() => paginate(data.page - 1)}>
            <ArrowLeft size={16} /> Prev
          </button>
          {data.page}
          <button className="secondary" disabled={!data.has_next} onClick={() => paginate(data.page + 1)}>
            Next <ArrowRight size={16} />
          </button>
        </nav>}
    </>
  )
}
