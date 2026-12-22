import { Clapperboard, Compass, Drama, Heart, Sparkles, UsersRound } from 'lucide-react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { FilmPick, type Suggestion } from '../components/FilmPick'
import { useResource, useUser } from '../api/session'
import { Notice } from '../components/Films'

const headings = {
  watched: 'Because you watched',
  favourite: 'Because you love',
  rated: 'Because you rated',
  voted: 'Because you voted on',
}
const focuses = [
  ['balanced', 'Best match', Compass], ['actors', 'Same actors', UsersRound],
  ['genre', 'Same genre', Drama], ['director', 'Same director', Clapperboard],
  ['style', 'Similar style', Sparkles],
] as const

type Reference = { id: number; title: string; kind: keyof typeof headings }
type Picks = {
  needs_setup: boolean
  sources: Reference[]
  source: Reference | null
  results: Suggestion[]
  page: number
  has_next: boolean
}

function Suggestions() {
  const [params, change] = useSearchParams()
  const focus = params.get('focus') || 'balanced'
  const state = useResource<Picks>('recommendations/next/?' + params)
  const data = state.data

  if (state.error) return <div className="wrap py-10">
    <Notice {...state} />
    <Link to="/for-you" className="secondary">Reset choices</Link>
    <Link to="/favourites" className="ml-4 subtle">Edit favourites</Link>
  </div>
  if (!data) return <section className="wrap catalogue pt-12">
    <p className="eyebrow mb-6" role="status">Finding films for you…</p>
    <div className="pick-grid">{[1, 2, 3, 4].map(id =>
      <div key={id} className="h-60 rounded-xl bg-white/5 motion-safe:animate-pulse" />)}</div>
  </section>
  if (data.needs_setup || !data.source) return <Navigate to="/favourites" replace />

  const source = data.source
  const select = (value: string, id = String(source.id), page = 1) => {
    change({ focus: value, movie_id: id, page: String(page) })
    window.scrollTo(0, 0)
  }
  return (
    <section className="wrap catalogue pt-10">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="eyebrow"><Sparkles size={16} /> For you</p>
        <Link to="/favourites" className="subtle"><Heart size={16} /> Edit favourites</Link>
      </div>
      <h1 className="heading mt-5">{headings[source.kind]} <span className="text-accent">{source.title}</span></h1>
      <div className="taste-controls">
        <label>Based on
          <select aria-label="Based on" value={source.id} onChange={event => select(focus, event.target.value)}>
            {data.sources.map(film => <option key={film.id} value={film.id}>{film.title}</option>)}
          </select>
        </label>
        <div>
          <p className="mb-2">What matters most?</p>
          <div className="taste-chips" role="group" aria-label="What matters most?">
            {focuses.map(([id, label, Icon]) => <button key={id} onClick={() => select(id)}
              aria-pressed={focus === id}><Icon size={16} />{label}</button>)}
          </div>
        </div>
      </div>
      {!data.results.length && <div className="empty-picks">
        <h2>No unseen matches for this selection</h2>
        <p className="muted my-4">Try another film or change what matters most.</p>
        {focus !== 'balanced' && <button className="secondary mr-3" onClick={() => select('balanced')}>Show best matches</button>}
        <Link className="secondary" to="/browse">Browse movies</Link>
      </div>}
      <div className="pick-grid">{data.results.map(film => <FilmPick key={film.id} film={film} />)}</div>
      {(data.page > 1 || data.has_next) && <nav className="mt-7 flex items-center justify-center gap-4">
        <button className="secondary" disabled={data.page === 1} onClick={() => select(focus, undefined, data.page - 1)}>Prev</button>
        {data.page}
        <button className="secondary" disabled={!data.has_next} onClick={() => select(focus, undefined, data.page + 1)}>Next</button>
      </nav>}
    </section>
  )
}

export function ForYou() {
  const user = useUser()
  const { pathname, search } = useLocation()
  if (user === undefined) return null
  if (!user) return <Navigate to="/login" state={{ from: pathname + search }} replace />
  return <Suggestions key={user.id} />
}
