import { Check, Clock3, Gauge, LockKeyhole, Popcorn, SkipForward } from 'lucide-react'
import { useEffect, useState, type CSSProperties } from 'react'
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

// Speedometer geometry: half dial, 180° (left, score 0) to 0° (right, score 100).
const CX = 120, CY = 122, R = 96
const point = (deg: number, r = R) => {
  const rad = deg * Math.PI / 180
  return [CX + r * Math.cos(rad), CY - r * Math.sin(rad)]
}
const arc = (from: number, to: number, r = R) => {
  const [x1, y1] = point(from, r), [x2, y2] = point(to, r)
  return `M ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2}`
}
const zones: { choice: Choice; from: number; to: number }[] = [
  { choice: 'skip', from: 180, to: 121.5 },
  { choice: 'timepass', from: 118.5, to: 61.5 },
  { choice: 'must_watch', from: 58.5, to: 0 },
]

function Speedometer({ choices, total }: { choices: Share[]; total: number }) {
  const count = (c: Choice) => choices.find(item => item.choice === c)?.count ?? 0
  const score = total ? Math.round((count('must_watch') + count('timepass') * 0.5) / total * 100) : 0
  // Start at rest (0) and sweep to the score after mount, like a dial on ignition.
  const [shown, setShown] = useState(0)
  useEffect(() => {
    const frame = requestAnimationFrame(() => setShown(score))
    return () => cancelAnimationFrame(frame)
  }, [score])
  const zone = score >= 66.7 ? 'must_watch' : score >= 33.3 ? 'timepass' : 'skip'
  return (
    <figure className="speedometer" role="img"
      aria-label={total ? `Watch score ${score} out of 100` : 'No votes yet'}>
      <svg viewBox="0 0 240 140" aria-hidden>
        <path className="dial-track" d={arc(180, 0)} />
        {zones.map(z => <path key={z.choice} className="dial-zone" data-choice={z.choice}
          data-active={total > 0 && zone === z.choice} d={arc(z.from, z.to)} />)}
        {Array.from({ length: 21 }, (_, i) => {
          const deg = 180 - i * 9, major = i % 5 === 0
          const [x1, y1] = point(deg, R - 15), [x2, y2] = point(deg, R - (major ? 26 : 20))
          return <line key={i} className={major ? 'dial-tick major' : 'dial-tick'} x1={x1} y1={y1} x2={x2} y2={y2} />
        })}
        {[0, 50, 100].map(v => {
          const [x, y] = point(180 - v * 1.8, R - 38)
          return <text key={v} className="dial-label" x={x} y={y + 4}>{v}</text>
        })}
        <g className="dial-needle" data-choice={total ? zone : undefined}
          style={{ transform: `rotate(${(shown / 100) * 180 - 90}deg)` }}>
          <path d={`M ${CX - 4.5} ${CY} L ${CX} ${CY - R + 22} L ${CX + 4.5} ${CY} Z`} />
        </g>
        <circle className="dial-hub" cx={CX} cy={CY} r="10" />
        <circle className="dial-hub-dot" cx={CX} cy={CY} r="3.5" />
      </svg>
      <figcaption className="dial-readout">
        <strong data-choice={total ? zone : undefined}>{total ? score : '–'}</strong>
        <span>watch score</span>
      </figcaption>
    </figure>
  )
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
          <Speedometer choices={data.choices} total={data.total_votes} />
          <p className="meter-verdict" data-choice={winner?.choice}>{data.verdict}</p>
          <p className="meter-caption">
            {remaining > 0 ? remaining + (remaining === 1 ? ' more vote' : ' more votes') + ' for a verdict'
              : winner ? winner.percentage + '% of voters chose this' : 'Tied for the most votes'}
          </p>
        </div>
        <div className="meter-breakdown">
          <div className="meter-choices" role="group" aria-label="Watch-Worthy votes">
            {data.choices.map(item => {
              const Icon = icons[item.choice]
              const selected = data.my_vote === item.choice
              return (
                <button type="button" key={item.choice} data-choice={item.choice}
                  aria-label={item.label} aria-pressed={selected} aria-describedby={'share-' + item.choice}
                  disabled={!data.can_vote || busy} onClick={() => { if (!selected) vote(item.choice) }}
                  style={{ '--share': item.percentage + '%' } as CSSProperties}>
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
