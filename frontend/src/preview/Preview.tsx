import { useEffect, useState } from 'react'
import { ArrowUpRight, Check, ChevronDown, Eye, Layers, Palette, Search, Wallpaper as Frame } from 'lucide-react'
import { MemoryRouter } from 'react-router-dom'
import { App } from '../app/App'
import { Poster } from '../components/Films'
import { Mark } from '../components/CinemaClub'
import { papers, Wallpaper } from './Wallpaper'
import './preview.css'

const themes = ['Velvet gold', 'Neon orchid', 'Lagoon', 'Electric blue', 'Matinée', 'Wisteria']
const letters = 'ABCDEF'
const palette = (letter: string) => letter === 'E' ? 'matinee' : letter
const views = ['themes', 'wallpapers', 'mix', 'art'] as const
type View = typeof views[number]
type Choice = { theme: string; wall: number; view: View }

function fromUrl(): Choice {
  const params = new URLSearchParams(location.search)
  const theme = params.get('theme')?.toUpperCase()
  const wall = Number(params.get('wall'))
  return {
    theme: theme && /^[A-F]$/.test(theme) ? theme : 'A',
    wall: papers[wall - 1] ? wall : 1,
    view: views.find(v => v === params.get('view')) ?? 'themes',
  }
}

function Logo() {
  return <svg viewBox="0 0 32 32" aria-hidden><Mark /></svg>
}

// Keep the artwork identical across the six samples, even if the live catalogue changes.
function MiniHome() {
  return <div className="mini-home" aria-hidden>
    <div className="mini-nav">
      <Logo /><strong>Cinegrapher</strong><b>Discover</b> Browse　 Moods　 For you
      <span><Search /> Search films</span><i>Log in</i>
    </div>
    <div className="mini-hero">
      <small>━　IN THE SPOTLIGHT</small>
      <strong>A SIGNAL IN<br />THE RAIN</strong>
      <p>2026　•　1h 54m　•　Mystery, Drama</p>
      <div><i>View details ↗</i>　 + Watchlist</div>
    </div>
    <div className="mini-tabs"><i>Trending</i><span>Now released</span><span>Upcoming</span></div>
    <div className="mini-films">
      {[1, 2, 3, 4, 5, 6].map(n => <Poster key={n} movie={{ title: '', poster: 'demo:' + n }} />)}
    </div>
  </div>
}

function Picker({ theme, wall, pick, kind }: Choice & { pick: (c: Partial<Choice>) => void; kind: 'theme' | 'wall' }) {
  const isTheme = kind === 'theme'
  return <label className="studio-picker">
    {isTheme ? <Palette /> : <Frame />}
    <select aria-label={isTheme ? 'Colour theme' : 'Wallpaper'} value={isTheme ? theme : wall}
      onChange={e => pick(isTheme ? { theme: e.target.value } : { wall: Number(e.target.value) })}>
      {(isTheme ? themes : papers).map((name, i) => {
        const value = isTheme ? letters[i] : i + 1
        return <option key={value} value={value}>{value} · {name}</option>
      })}
    </select>
    <ChevronDown />
  </label>
}

export function Preview() {
  const [choice, setChoice] = useState(fromUrl)
  const { theme, wall, view } = choice
  const colours = view === 'themes'
  const gallery = colours || view === 'wallpapers'
  const bare = view === 'art'

  useEffect(() => {
    const back = () => setChoice(fromUrl())
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])
  useEffect(() => {
    if (gallery || bare) document.title = 'Design preview · Cinegrapher'
    window.scrollTo(0, 0)
  }, [view, gallery, bare])

  function pick(change: Partial<Choice>) {
    const next = { ...choice, ...change }
    const query = new URLSearchParams({ ...next, wall: String(next.wall) })
    if (next.view === view) history.replaceState(null, '', '?' + query)
    else history.pushState(null, '', '?' + query)
    setChoice(next)
  }

  return <div className="studio">
    <div className="studio-bar">
      <div className="studio-brand"><Logo /> <strong>Cinegrapher</strong> <span>Preview</span></div>
      <nav aria-label="Design preview">
        <button aria-pressed={colours} onClick={() => pick({ view: 'themes' })}>Themes</button>
        <button aria-pressed={view === 'wallpapers'} onClick={() => pick({ view: 'wallpapers' })}>Wallpapers</button>
        <button aria-pressed={!gallery} onClick={() => pick({ view: 'mix' })}><Layers /> Mix &amp; match</button>
      </nav>
      <a href="/">Exit preview <ArrowUpRight /></a>
    </div>
    {gallery ? <main className="lookbook">
      <div className="book-heading">
        <div>
          <h1>{colours ? 'Colour themes' : 'Cinema wallpapers'}</h1>
          <p>{colours ? 'Choose a palette to try it on the live homepage.' : 'Choose a wallpaper to see it behind the movies.'}</p>
        </div>
        <Picker {...choice} kind={colours ? 'wall' : 'theme'} pick={pick} />
      </div>
      <div className="sample-grid">
        {(colours ? themes : papers).map((name, i) => {
          const colour = colours ? letters[i] : theme
          const paper = colours ? wall : i + 1
          const active = colour === theme && paper === wall
          return <button className="sample" key={name} data-palette={palette(colour)}
            onClick={() => pick({ theme: colour, wall: paper, view: 'mix' })}>
            <div className="swatch-scene">
              <Wallpaper paper={paper} mini />
              {colours && <MiniHome />}
            </div>
            <div className="sample-info">
              <span>{colours ? colour : paper}</span>{name}
              {colours && <div className="paint"><i /><i /><i /></div>}
              {active ? <Check aria-label="Selected" /> : <ArrowUpRight />}
            </div>
          </button>
        })}
      </div>
    </main> : <>
      <div className="mix-bar">
        <Picker {...choice} kind="theme" pick={pick} />
        <Picker {...choice} kind="wall" pick={pick} />
        <button onClick={() => pick({ view: bare ? 'mix' : 'art' })} aria-pressed={bare} aria-label={bare ? 'Show homepage' : 'Wallpaper only'}>
          <Eye /> <span>{bare ? 'Show homepage' : 'Wallpaper only'}</span>
        </button>
      </div>
      <div className={'painted' + (bare ? ' art-only' : '')} data-palette={palette(theme)}>
        <Wallpaper paper={wall} />
        {!bare && <MemoryRouter><App /></MemoryRouter>}
      </div>
    </>}
  </div>
}
