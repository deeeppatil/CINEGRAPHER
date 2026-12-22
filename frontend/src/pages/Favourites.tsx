import { useState } from 'react'
import { ArrowRight, Check, Plus, Search, X } from 'lucide-react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useApi, type Movie, type Option, type Page } from '../api/catalogue'
import { api, useAction, useResource, useUser } from '../api/session'
import { Notice, Poster } from '../components/Films'

type Picked = Pick<Movie, 'id' | 'title' | 'poster'>
type Favourites = { movies: Picked[]; genres: Option[] }

function Picker({ initial, region }: { initial: Favourites; region: string }) {
  const navigate = useNavigate()
  const destination = useLocation().state?.after || '/for-you'
  const [selected, setSelected] = useState(initial.movies)
  const [chosen, setChosen] = useState(initial.genres.map(g => g.id))
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ region, page: String(page) })
  if (search.trim()) params.set('q', search.trim())
  else params.set('listing', 'trending')
  const films = useApi<Page<Movie>>('movies/?' + params, search ? 300 : 0)
  const genres = useApi<Option[]>('genres/')
  const { busy, run, error } = useAction()
  const editing = Boolean(initial.movies.length || initial.genres.length)

  function toggle(movie: Picked) {
    setSelected(items => items.some(m => m.id === movie.id)
      ? items.filter(m => m.id !== movie.id) : [...items, movie])
  }

  function save() {
    run(async () => {
      await api('me/favourites/', 'PUT', { movie_ids: selected.map(m => m.id), genre_ids: chosen })
      navigate(destination, { replace: true })
    })
  }

  return (
    <section className="wrap picker">
      <p className="eyebrow">Your favourites</p>
      <h1 className="heading mt-3">{editing ? 'Update your favourites' : 'What do you love watching?'}</h1>
      <p className="muted mt-3">Pick a few films and genres. We’ll use them to find something new for you.</p>
      <h2 className="mt-8 mb-4">Genres</h2>
      {genres.error ? <Notice {...genres} /> : !genres.data ? <p role="status">Loading genres…</p> :
        <div className="taste-chips" role="group" aria-label="Favourite genres">
          {genres.data.map(g => <button key={g.id} aria-pressed={chosen.includes(g.id)}
            onClick={() => setChosen(ids => ids.includes(g.id) ? ids.filter(id => id !== g.id) : [...ids, g.id])}>
            {chosen.includes(g.id) ? <Check size={15} /> : <Plus size={15} />} {g.name}
          </button>)}
        </div>}
      <div className="picker-heading">
        <h2>Films</h2>
        <label className="film-search">
          <Search size={17} />
          <input type="search" value={search} aria-label="Find favourite movies" maxLength={120}
            onChange={e => { setPage(1); setSearch(e.target.value) }} placeholder="Find a favourite…" />
        </label>
      </div>
      {selected.length > 0 && <div className="taste-chips mb-5" aria-label="Selected movies">
        {selected.map(movie => <button key={movie.id} aria-label={'Remove ' + movie.title}
          onClick={() => toggle(movie)}>{movie.title}<X size={14} /></button>)}
      </div>}
      {films.error ? <Notice {...films} /> : !films.data ? <p role="status">Loading films…</p> :
        <>
          {!films.data.results.length && <p className="muted py-10">No films found. Try a different title.</p>}
          <div className="picker-grid">
            {films.data.results.map(movie => {
              const active = selected.some(m => m.id === movie.id)
              return <button key={movie.id} aria-label={movie.title} aria-pressed={active}
                disabled={!active && selected.length >= 30} onClick={() => toggle(movie)}>
                <Poster movie={movie} />
                <span className="pick-icon">{active ? <Check size={18} /> : <Plus size={18} />}</span>
                <span className="mt-2 block truncate">{movie.title}</span>
              </button>
            })}
          </div>
          {(page > 1 || films.data.has_next) && <nav className="mt-6 flex justify-center gap-4" aria-label="Favourite movie pages">
            <button className="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Prev</button>
            <button className="secondary" disabled={!films.data.has_next} onClick={() => setPage(page + 1)}>Next</button>
          </nav>}
        </>}
      <div className="taste-save">
        <div>
          <p aria-live="polite">{selected.length} {selected.length === 1 ? 'film' : 'films'} · {chosen.length} {chosen.length === 1 ? 'genre' : 'genres'}</p>
          {selected.length === 30 && <p className="muted text-sm">30 films selected. Remove one to add another.</p>}
          {error && <p role="alert" className="feedback">{error}</p>}
        </div>
        <div className="flex items-center gap-4">
          <Link className="subtle" to={editing ? '/for-you' : '/'}>{editing ? 'Cancel' : 'Explore first'}</Link>
          <button className="primary" disabled={busy || (!editing && (!selected.length || !chosen.length))}
            onClick={save}>{busy ? 'Saving…' : editing ? 'Save changes' : 'Continue'} <ArrowRight size={16} /></button>
        </div>
      </div>
    </section>
  )
}

function LoadPicker({ region }: { region: string }) {
  const state = useResource<Favourites>('me/favourites/')
  if (state.error) return <div className="wrap"><Notice {...state} /></div>
  if (!state.data) return <p role="status" className="wrap py-12">Loading favourites…</p>
  return <Picker initial={state.data} region={region} />
}

export function FavouritesPage() {
  const user = useUser()
  if (user === undefined) return null
  if (!user) return <Navigate to="/login" state={{ from: '/favourites' }} replace />
  return <LoadPicker key={user.id} region={user.region} />
}
