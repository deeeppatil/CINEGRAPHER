import { Check, Clock3, Gauge, LockKeyhole, Popcorn, SkipForward } from 'lucide-react'
import { Link } from 'react-router-dom'
import { dateLabel } from '../api/catalogue'
import { api, useAction, useResource, useUser } from '../api/session'
import { Notice } from './Films'
import './watch-meter.css'

const icons = { must_watch: Popcorn, timepass: Clock3, skip: SkipForward }
type Choice = keyof typeof icons
type Share = { choice: Choice; label: string; count: number; percentage: number }
type Meter = {
  total_votes: number
  minimum_votes: number
  choices: Share[]
  verdict: string
  my_vote: Choice | null
  released: boolean
  can_vote: boolean
  release_date: string | null
  region: string
}

function Status({ meter, id }: { meter: Meter; id: number }) {
  if (!meter.released) {
    return <span className="meter-lock"><LockKeyhole size={15} aria-hidden />
      {meter.release_date
        ? 'Voting opens on ' + dateLabel(meter.release_date) + ' in ' + meter.region + '.'
        : 'Voting is closed until a release date is confirmed in ' + meter.region + '.'}
    </span>
  }
  if (!meter.can_vote) {
    return <span><Link to="/login" state={{ from: '/movies/' + id }}>Log in</Link> to vote.</span>
  }
  const mine = meter.choices.find(item => item.choice === meter.my_vote)
  return <span>{mine ? <>You voted <strong>{mine.label}</strong>. Choose another option to change it.</>
    : 'Is this movie worth watching? Choose your vote.'}</span>
}

export function WatchMeter({ id, region, demo }: { id: number; region: string; demo: boolean }) {
  const user = useUser()
  const path = 'movies/' + id + '/'
  const state = useResource<Meter>(path + 'meter/?region=' + region)
  const { data } = state
  const { run, error, busy } = useAction()

  function vote(choice: Choice | null) {
    run(async () => {
      if (choice) {
        const updated = await api<Meter>(path + 'vote/', 'PUT', { choice })
        state.replace(updated)
      } else {
        await api(path + 'vote/', 'DELETE')
        state.retry()
      }
    })
  }

  if (state.error) return <Notice {...state} />
  if (!data) return <div role="status" aria-label="Loading Watch-Worthy Meter" className="meter-shell h-56 motion-safe:animate-pulse" />

  const remaining = data.minimum_votes - data.total_votes
  const winner = data.choices.find(item => item.label === data.verdict)
  return (
    <section className="meter-shell" aria-labelledby="meter-title" aria-busy={busy}>
      <div className="meter-heading">
        <h2 id="meter-title"><Gauge size={22} aria-hidden /> Watch-Worthy Meter</h2>
        <span>{demo && <small>Demo</small>}{data.total_votes.toLocaleString()} {data.total_votes === 1 ? 'vote' : 'votes'}</span>
      </div>
      <div className="meter-body">
        <div className="meter-result" aria-live="polite" aria-atomic="true">
          <p className="meter-verdict" data-choice={winner?.choice}>{data.verdict}</p>
          <p className="meter-caption">
            {remaining > 0 ? remaining + (remaining === 1 ? ' more vote' : ' more votes') + ' for a verdict'
              : winner ? winner.percentage + '% of voters chose this' : 'Tied for the most votes'}
          </p>
        </div>
        <div className="meter-breakdown">
          <div className="meter-strip" aria-hidden>
            {data.choices.map(item => item.count > 0 &&
              <div key={item.choice} data-choice={item.choice} style={{ flexGrow: item.count }} />)}
          </div>
          <div className="meter-choices" role="group" aria-label="Watch-Worthy votes">
            {data.choices.map(item => {
              const Icon = icons[item.choice]
              const selected = data.my_vote === item.choice
              return (
                <button type="button" key={item.choice} data-choice={item.choice}
                  aria-label={item.label} aria-pressed={selected} aria-describedby={'share-' + item.choice}
                  disabled={!data.can_vote || busy} onClick={() => { if (!selected) vote(item.choice) }}>
                  <span className="meter-option">
                    {selected ? <Check size={17} aria-hidden /> : <Icon size={17} aria-hidden />}
                    {item.label}
                  </span>
                  <span id={'share-' + item.choice} className="meter-share">
                    <strong>{item.percentage}%</strong> · {item.count.toLocaleString()} {item.count === 1 ? 'vote' : 'votes'}
                  </span>
                </button>
              )
            })}
          </div>
        </div>
      </div>
      <div className="meter-status">
        <Status meter={data} id={id} />
        {user && data.my_vote &&
          <button disabled={busy} onClick={() => vote(null)}>Remove vote</button>}
      </div>
      {error && <p className="feedback" role="alert">{error}</p>}
    </section>
  )
}
