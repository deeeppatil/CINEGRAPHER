import { useState } from 'react'
import { Bookmark, Check, LogOut, MessageSquare, Star } from 'lucide-react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { api, logout, updateProfile, useAction, useResource, useUser, type Paginated, type Review, type User } from '../api/session'
import { Notice, Poster } from '../components/Films'
import { Pager, ReviewText } from '../components/Community'

type Entry = {
  movie: { id: number; title: string; poster: string }
  score: number | null
  review: Review | null
}
const sections = [
  ['watchlist', 'Watchlist', Bookmark], ['watched', 'Watched', Check],
  ['ratings', 'Ratings', Star], ['reviews', 'Reviews', MessageSquare],
] as const

function Identity({ user }: { user: User }) {
  const [editing, edit] = useState(false)
  const { run, busy, error } = useAction()
  return (
    <>
      <div className="profile-header">
        <span className="monogram">{user.username[0].toUpperCase()}</span>
        <div className="min-w-0">
          <h1 className="heading">{user.username}</h1>
          <p className="mt-2 text-neutral-400">{user.email} · {user.region}</p>
        </div>
        <div className="flex flex-wrap items-center gap-5 sm:ml-auto">
          <Link to="/favourites" className="subtle">Edit favourites</Link>
          <button className="subtle" onClick={() => edit(!editing)}>{editing ? 'Cancel' : 'Edit username'}</button>
          <button className="secondary" disabled={busy} onClick={() => run(logout)}><LogOut size={16} /> Log out</button>
        </div>
      </div>
      {editing && <form className="account-form my-5 max-w-sm" onSubmit={event => {
        event.preventDefault()
        const username = String(new FormData(event.currentTarget).get('username'))
        run(async () => { await updateProfile({ username }); edit(false) })
      }}>
        <label>Username<input name="username" defaultValue={user.username} maxLength={150} required /></label>
        <button className="primary" disabled={busy}>Save username</button>
      </form>}
      {error && <p className="feedback" role="alert">{error}</p>}
    </>
  )
}

function Collection({ tab }: { tab: string }) {
  const [page, setPage] = useState(1)
  const state = useResource<Paginated<Entry>>('me/' + tab + '/?page=' + page)
  const { run, busy, error } = useAction()
  const data = state.data
  if (state.error) return <Notice {...state} />
  if (!data) return <p role="status">Loading your movies…</p>
  if (!data.count) return (
    <div className="py-14 text-center">
      <p className="mb-5 text-neutral-400">No movies here yet.</p>
      <Link className="secondary" to="/browse">Browse movies</Link>
    </div>
  )
  return <>
    {error && <p className="feedback" role="alert">{error}</p>}
    <div className={tab === 'reviews' ? 'profile-reviews' : 'film-grid'}>
      {data.results.map(({ movie, score, review }) =>
        <article key={movie.id} className="saved-entry">
          <Link to={'/movies/' + movie.id} className="film-link">
            <Poster movie={movie} />
            <h3 className="mt-3 truncate font-semibold">{movie.title}</h3>
          </Link>
          <div>
            {tab === 'watched' &&
              <Link className="subtle mt-2 block text-accent" to={'/for-you?movie_id=' + movie.id}>Find my next film</Link>}
            {review && <>
              {review.status === 'hidden' && <p className="text-amber-300">Hidden by a moderator</p>}
              <ReviewText key={review.updated_at} review={review} />
            </>}
            {score && <p className="score"><Star fill="currentColor" size={16} />{score} / 10</p>}
            {review || score ?
              <Link to={'/movies/' + movie.id + '#community'} className="subtle mt-2">
                Edit {review ? 'review' : 'rating'}
              </Link> :
              <button className="subtle mt-2" disabled={busy} onClick={() => run(async () => {
                await api('me/' + tab + '/' + movie.id + '/', 'DELETE')
                if (page > 1 && data.results.length === 1) setPage(page - 1)
                else state.retry()
              })}>Remove from {tab}</button>}
          </div>
        </article>
      )}
    </div>
    <Pager data={data} page={page} change={setPage} />
  </>
}

export function Profile() {
  const user = useUser()
  const [params, select] = useSearchParams()
  if (user === undefined) return <p className="wrap py-12">Loading profile…</p>
  if (!user) return <Navigate to="/login" replace />
  const tab = sections.find(([key]) => key === params.get('tab'))?.[0] || 'watchlist'
  return (
    <section className="wrap catalogue pt-10">
      <Identity user={user} />
      <nav className="tabs profile-tabs" aria-label="Profile">
        {sections.map(([key, title, Icon]) =>
          <button key={key} aria-pressed={tab === key} onClick={() => select({ tab: key })}>
            <Icon size={17} /> {title}
          </button>)}
      </nav>
      <Collection key={tab} tab={tab} />
    </section>
  )
}
