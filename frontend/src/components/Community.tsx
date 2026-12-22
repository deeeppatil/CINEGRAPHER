import { useState } from 'react'
import { Bookmark, Check, Eye, EyeOff, Flag, Heart, Star } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { api, useAction, useResource, useUser, type Paginated, type Review } from '../api/session'
import { dateLabel } from '../api/catalogue'
import { Notice } from './Films'

type Summary = {
  average: number | null
  count: number
  watchlist: boolean
  watched: boolean
  rating: number | null
  review: Review | null
}
type PublicReview = Review & { author: string; mine: boolean; liked: boolean; like_count: number; reported: boolean }

export function ReviewText({ review }: { review: Review }) {
  const [shown, setShown] = useState(false)
  return (
    <>
      {review.spoiler && <button className="spoiler" aria-expanded={shown} onClick={() => setShown(!shown)}>
        {shown ? <EyeOff size={15} /> : <Eye size={15} />}
        {shown ? 'Hide spoiler' : 'Reveal spoiler'}
      </button>}
      {(!review.spoiler || shown) && <p className="review-text">{review.text}</p>}
    </>
  )
}

export function Pager({ page, data, change }: { page: number; data: Paginated<unknown>; change: (page: number) => void }) {
  if (!data.next && !data.previous) return null
  return <nav className="mt-6 flex items-center justify-center gap-4" aria-label="Pages">
    <button className="secondary" disabled={!data.previous} onClick={() => change(page - 1)}>Prev</button>
    {page}
    <button className="secondary" disabled={!data.next} onClick={() => change(page + 1)}>Next</button>
  </nav>
}

function LoginLink({ children }: { children: string }) {
  const location = useLocation()
  return <Link to="/login" state={{ from: location.pathname }} className="text-accent hover:underline">{children}</Link>
}

function ReviewEditor({ review, path, refresh }: {
  review: Review | null; path: string; refresh: () => void
}) {
  const [editing, edit] = useState(false)
  const [confirm, remove] = useState(false)
  const { run, busy, error } = useAction()
  return (
    <div className="review-editor">
      {review?.status === 'hidden' && <p className="mb-3 text-sm text-amber-300">A moderator has hidden your review.</p>}
      {!editing && !confirm && <div className="flex flex-wrap gap-3">
        <button className="secondary" onClick={() => edit(true)}>{review ? 'Edit review' : 'Write a review'}</button>
        {review && <button className="subtle" onClick={() => remove(true)}>Delete review</button>}
      </div>}
      {confirm && <div className="flex flex-wrap items-center gap-4">
        Delete your review?
        <button disabled={busy} className="text-accent" onClick={() => run(async () => {
          await api(path, 'DELETE')
          remove(false)
          refresh()
        })}>Confirm delete</button>
        <button className="subtle" onClick={() => remove(false)}>Cancel</button>
      </div>}
      {editing && <form className="account-form" onSubmit={e => {
        e.preventDefault()
        const data = new FormData(e.currentTarget)
        run(async () => {
          await api(path, 'PUT', { text: data.get('text'), spoiler: data.has('spoiler') })
          edit(false)
          refresh()
        })
      }}>
        <label>Your review<textarea required name="text" rows={5} maxLength={5000}
          defaultValue={review?.text} placeholder="What made this film worth watching, or worth skipping?" /></label>
        <label className="spoiler-toggle">
          <input type="checkbox" name="spoiler" defaultChecked={review?.spoiler} /> Contains spoilers
        </label>
        <div className="flex gap-4">
          <button disabled={busy} className="primary">{review ? 'Save changes' : 'Post review'}</button>
          <button type="button" className="subtle" onClick={() => edit(false)}>Cancel</button>
        </div>
      </form>}
      {error && <p role="alert" className="feedback">{error}</p>}
    </div>
  )
}

function Reaction({ review, reload }: { review: PublicReview; reload: () => void }) {
  const [report, showReport] = useState(false)
  const { busy, error, run } = useAction()
  const path = 'reviews/' + review.id + '/'
  return (
    <>
      <div className="mt-4 flex gap-5">
        <button className="subtle" aria-pressed={review.liked} disabled={busy} onClick={() => run(async () => {
          await api(path + 'like/', review.liked ? 'DELETE' : 'PUT')
          reload()
        })}>
          <Heart size={16} fill={review.liked ? 'currentColor' : 'none'} />
          {review.liked ? 'Unlike' : 'Like'} · {review.like_count}
        </button>
        {!review.mine && <button disabled={review.reported} className="subtle" onClick={() => showReport(!report)}>
          <Flag size={15} /> {review.reported ? 'Reported' : 'Report'}
        </button>}
      </div>
      {report && <form className="account-form mt-4" onSubmit={event => {
        event.preventDefault()
        const reason = new FormData(event.currentTarget).get('reason')
        run(async () => {
          await api(path + 'report/', 'POST', { reason })
          showReport(false)
          reload()
        })
      }}>
        <label>Reason for reporting<textarea name="reason" rows={2} required maxLength={1000} /></label>
        <div className="flex gap-4">
          <button className="secondary" disabled={busy}>Submit report</button>
          <button type="button" className="subtle" onClick={() => showReport(false)}>Cancel</button>
        </div>
      </form>}
      {error && <p className="feedback" role="alert">{error}</p>}
    </>
  )
}

export function Community({ id }: { id: number }) {
  const user = useUser()
  const path = 'movies/' + id + '/'
  const summary = useResource<Summary>(path + 'community/')
  const [page, setPage] = useState(1)
  const feed = useResource<Paginated<PublicReview>>(path + 'reviews/?page=' + page)
  const { busy, run, error } = useAction()
  const data = summary.data

  function toggle(list: string, active: boolean) {
    run(async () => {
      await api('me/' + list + '/' + id + '/', active ? 'DELETE' : 'PUT')
      summary.retry()
    })
  }

  function rate(score: number | null) {
    run(async () => {
      await api(path + 'rating/', score ? 'PUT' : 'DELETE', score ? { score } : undefined)
      summary.retry()
    })
  }

  return (
    <section className="community">
      <h2>Ratings & reviews</h2>
      {summary.error && <Notice {...summary} />}
      {!data && !summary.error && <p role="status">Loading ratings…</p>}
      {data && <>
        <div className="actions">
          <div className="score">
            <Star fill="currentColor" size={18} />
            {data.average !== null ? <><b>{data.average.toFixed(1)}</b><span>/ 10 · {data.count} {data.count === 1 ? 'rating' : 'ratings'}</span></> : 'No ratings yet'}
          </div>
          {user && <>
            <button className="secondary" disabled={busy} aria-pressed={data.watchlist}
              onClick={() => toggle('watchlist', data.watchlist)}>
              <Bookmark size={17} fill={data.watchlist ? 'currentColor' : 'none'} />
              {data.watchlist ? 'In watchlist' : 'Add to watchlist'}
            </button>
            <button className="secondary" disabled={busy} aria-pressed={data.watched}
              onClick={() => toggle('watched', data.watched)}>
              <Check size={18} />{data.watched ? 'Watched' : 'Mark watched'}
            </button>
          </>}
        </div>
        {user ? <>
          <div className="flex flex-wrap items-center gap-4">
            <b>Your rating</b>
            {data.rating && <button className="subtle" disabled={busy} onClick={() => rate(null)}>Remove rating</button>}
          </div>
          <div className="rating-buttons" aria-label="Your rating" role="group">
            {Array.from({ length: 10 }, (_, i) => i + 1).map(score =>
              <button key={score} aria-label={'Rate ' + score} aria-pressed={data.rating === score}
                disabled={busy} onClick={() => rate(score)}>{score}</button>)}
          </div>
          {error && <p className="feedback" role="alert">{error}</p>}
          <ReviewEditor review={data.review} path={path + 'review/'} refresh={() => {
            summary.retry()
            setPage(1)
            feed.retry()
          }} />
        </> : <p className="text-neutral-400"><LoginLink>Log in</LoginLink> to save this movie, rate it or write a review.</p>}
      </>}
      {feed.error && <Notice {...feed} />}
      {feed.data && <div className="review-feed">
        {feed.data.results.map(review => (
          <article key={review.id}>
            <p className="flex flex-wrap items-center gap-3">
              <b>{review.author}{review.mine && ' (you)'}</b>
              <span className="text-sm text-neutral-400">{dateLabel(review.updated_at.slice(0, 10))}</span>
            </p>
            <ReviewText key={review.updated_at} review={review} />
            {user ? <Reaction review={review} reload={feed.retry} /> :
              <p className="mt-4 text-sm text-neutral-400">{review.like_count} likes · <LoginLink>Log in to like or report</LoginLink></p>}
          </article>
        ))}
        {!feed.data.count && <p className="pt-5 text-neutral-400">No public reviews yet.</p>}
        <Pager data={feed.data} page={page} change={setPage} />
      </div>}
    </section>
  )
}
