import type { CSSProperties } from 'react'
import { Check, CloudRain, Ghost, Heart, Orbit, Shuffle, Sparkles, Sun, Waves, Zap } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { localeName, useApi, type Option, type Page } from '../api/catalogue'
import { useResource } from '../api/session'
import { FilmPick, type Suggestion } from '../components/FilmPick'
import { Notice } from '../components/Films'

const moods = [
  ['Happy', Sun, '#ffce63'], ['Sad', CloudRain, '#83baff'], ['Excited', Zap, '#ff865f'],
  ['Relaxed', Waves, '#64ddc3'], ['Romantic', Heart, '#ff8cb3'], ['Scared', Ghost, '#bc99ff'],
  ['Thoughtful', Orbit, '#97aaff'],
] as const
const eras = ['2020s', '2010s', '2000s', '1990s', '1980s']
const durations = [60, 75, 90, 105, 120, 135, 150, 180, 240]
type Results = Page<Suggestion> & { target: string; mood: string; mode: 'match' | 'change'; partial: boolean }

export function Moods({ region }: { region: string }) {
  const [params, setParams] = useSearchParams()
  const mood = params.get('mood') ?? 'happy'
  const mode = params.get('mode') ?? 'match'
  const minutes = Number(params.get('max_minutes'))
  const filtered = ['language', 'max_minutes', 'era'].some(key => params.has(key))
  const languages = useApi<Option[]>('languages/')
  const query = new URLSearchParams(params)
  query.set('region', region)
  query.set('mood', mood)
  const state = useResource<Results>('recommendations/mood/?' + query, 220)
  const picks = state.data

  function update(values: Record<string, string>) {
    const next = new URLSearchParams(params)
    next.delete('page')
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setParams(next)
  }
  const clear = () => update({ language: '', max_minutes: '', era: '' })
  function page(number: number) {
    update({ page: String(number) })
    document.getElementById('mood-results')?.scrollIntoView()
  }

  return (
    <section className="wrap catalogue mood-page" style={{
      '--mood-color': moods.find(([name]) => name.toLowerCase() === mood)?.[2],
    } as CSSProperties}>
      <p className="eyebrow"><Sparkles size={16} /> Mood picks</p>
      <div className="mood-heading">
        <h1 className="heading">How are you feeling?</h1>
        <div className="mood-switch" role="group" aria-label="Mood preference">
          <button aria-pressed={mode === 'match'} onClick={() => update({ mode: 'match' })}>
            <Sparkles size={16} /> Match my mood
          </button>
          <button aria-pressed={mode === 'change'} onClick={() => update({ mode: 'change' })}>
            <Shuffle size={16} /> Change my mood
          </button>
        </div>
      </div>
      <div className="mood-options" role="group" aria-label="Current mood">
        {moods.map(([label, Icon, tone]) => {
          const id = label.toLowerCase()
          return <button key={id} style={{ '--tone': tone } as CSSProperties}
            aria-pressed={mood === id} onClick={() => update({ mood: id })}>
            {mood === id && <Check className="mood-check" size={16} />}
            <Icon size={36} strokeWidth={1.7} />
            {label}
          </button>
        })}
      </div>
      <div className="taste-controls mood-filters">
        <label>Language
          <select value={params.get('language') || ''} onChange={e => update({ language: e.target.value })}>
            <option value="">Any language</option>
            {languages.data?.map(l => <option key={l.id} value={l.id}>
              {l.name === l.id ? localeName(l.id) : l.name}
            </option>)}
          </select>
        </label>
        <label>Available time
          <select value={params.get('max_minutes') || ''} onChange={e => update({ max_minutes: e.target.value })}>
            <option value="">Any runtime</option>
            {Number.isInteger(minutes) && minutes > 0 && minutes <= 1440 && !durations.includes(minutes) &&
              <option value={minutes}>Up to {minutes} min</option>}
            {durations.map(n => <option key={n} value={n}>Up to {n} min</option>)}
          </select>
        </label>
        <label>Era
          <select value={params.get('era') || ''} onChange={e => update({ era: e.target.value })}>
            <option value="">Any era</option>
            {eras.map(era => <option key={era} value={era}>{era}</option>)}
            <option value="before-1980">Before 1980</option>
          </select>
        </label>
        {filtered && <button className="subtle" onClick={clear}>Clear filters</button>}
      </div>
      {languages.error && <Notice {...languages} />}
      <div id="mood-results">
        {state.error ? <>
          <Notice {...state} />
          <button className="secondary" onClick={() => setParams({})}>Reset choices</button>
        </> : !picks ? <>
          <p className="muted mb-5" role="status">Finding films for your mood…</p>
          <div className="pick-grid">{[1, 2].map(id =>
            <div key={id} className="h-60 rounded-xl bg-white/5 motion-safe:animate-pulse" />)}</div>
        </> : <>
          <h2 className="mb-5" aria-live="polite">
            {picks.mode === 'match' ? 'Films to match your ' : 'From ' + picks.mood + ' to '}
            <span className="text-accent">{picks.target}</span>{picks.mode === 'match' && ' mood'}
          </h2>
          {picks.partial && <div role="status" className="muted mb-5 flex flex-wrap items-center gap-3 text-sm">
            Some films couldn’t load. Showing the available matches.
            <button className="subtle" onClick={state.retry}>Retry missing films</button>
          </div>}
          {!picks.results.length && <div className="empty-picks">
            <h3 className="text-xl font-semibold">No films match these choices</h3>
            <p className="muted mt-2">Try another mood or change your filters.</p>
            {filtered && <button className="secondary mt-5" onClick={clear}>Show all runtimes, languages and eras</button>}
          </div>}
          <div className="pick-grid">{picks.results.map(film => <FilmPick key={film.id} film={film} />)}</div>
          {(picks.page > 1 || picks.has_next) && <nav className="mt-7 flex items-center justify-center gap-4" aria-label="Mood results">
            <button className="secondary" disabled={picks.page === 1} onClick={() => page(picks.page - 1)}>Prev</button>
            {picks.page}
            <button className="secondary" disabled={!picks.has_next} onClick={() => page(picks.page + 1)}>Next</button>
          </nav>}
        </>}
      </div>
    </section>
  )
}
