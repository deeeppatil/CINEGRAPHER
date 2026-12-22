import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ChevronDown, Globe2, Search, UserRound } from 'lucide-react'
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { useApi, type Option } from '../api/catalogue'
import { Home } from '../pages/Home'
import { Browse } from '../pages/Browse'
import { MoviePage } from '../pages/MoviePage'
import { SignIn } from '../pages/SignIn'
import { Profile } from '../pages/Profile'
import { FavouritesPage } from '../pages/Favourites'
import { ForYou } from '../pages/ForYou'
import { Moods } from '../pages/Moods'
import { restore, updateProfile, useAction, useUser } from '../api/session'
import { Mark } from '../components/CinemaClub'
import { Notice } from '../components/Films'
import tmdb from '../assets/tmdb.svg'

const pageNames: Record<string, string> = {
  '/': 'Discover', '/browse': 'Browse movies', '/for-you': 'For you', '/moods': 'Mood picks',
  '/favourites': 'Favourites', '/login': 'Log in', '/signup': 'Create an account', '/profile': 'My profile',
}

function Brand() {
  return (
    <Link to="/" className="brand" onClick={() => window.scrollTo(0, 0)}>
      <svg aria-hidden="true" viewBox="0 0 32 32" className="size-8 fill-current text-accent">
        <Mark />
      </svg>
      Cinegrapher
    </Link>
  )
}

function SearchBar() {
  const navigate = useNavigate()
  const input = useRef<HTMLInputElement>(null)
  const location = useLocation()
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !(event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]'))) {
        event.preventDefault()
        input.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <form role="search" className="quick-search" onSubmit={event => {
      event.preventDefault()
      const q = input.current?.value.trim()
      input.current?.blur()
      navigate(q ? '/browse?' + new URLSearchParams({ q }) : '/browse')
    }}>
      <button aria-label="Search movies"><Search size={18} /></button>
      <input type="search" aria-label="Movie title" placeholder="Search films" ref={input}
        key={location.key} maxLength={120} defaultValue={new URLSearchParams(location.search).get('q') || ''} />
      <kbd>/</kbd>
    </form>
  )
}

export function App() {
  const [guestRegion, setRegion] = useState(() => localStorage.getItem('region') || 'IN')
  const user = useUser()
  const region = user?.region ?? guestRegion
  const [sessionError, setSessionError] = useState(false)
  const changeCountry = useAction()
  function bootstrap() {
    setSessionError(false)
    restore().catch(() => setSessionError(true))
  }
  useEffect(bootstrap, [])
  const market = useApi<{ demo: boolean; regions: Option[] }>('regions/')
  const location = useLocation()
  const regions = market.data?.regions ?? [{ id: region, name: region }]
  useEffect(() => {
    window.scrollTo(0, 0)
    const title = pageNames[location.pathname]
    document.title = title ? title + ' · Cinegrapher' : 'Cinegrapher'
  }, [location.pathname])

  return (
    <>
      <a href="#main" className="skip-navigation">Skip to content</a>
      <header className="topbar">
        <div className="wrap flex flex-wrap items-center">
          <Brand />
          <nav className="main-nav flex gap-6" aria-label="Main navigation">
            <NavLink to="/">Discover</NavLink>
            <NavLink to="/browse">Browse</NavLink>
            <NavLink to="/moods">Moods</NavLink>
            <NavLink to="/for-you">For you</NavLink>
          </nav>
          <SearchBar />
          <label className="region" title="Release region">
            <Globe2 size={18} /> {region} <ChevronDown size={14} />
            <select aria-label="Release region" value={region} disabled={changeCountry.busy} onChange={e => {
              const value = e.target.value
              if (user) changeCountry.run(() => updateProfile({ region: value }))
              else {
                setRegion(value)
                localStorage.setItem('region', value)
              }
            }}>
              {regions.map(r =>
                <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </label>
          {user ? <Link to="/profile" className="user-chip" aria-label="My profile" title={user.username}>
            <UserRound size={18} /><span>{user.username}</span>
          </Link> : <Link to="/login" className="login-link"
            state={{ from: location.pathname.startsWith('/movies/') ? location.pathname : '/profile' }}>Log in</Link>}
        </div>
      </header>
      <main className="min-h-[72vh]" id="main" tabIndex={-1}>
        {sessionError && <div className="wrap"><Notice error="Couldn’t restore your session." retry={bootstrap} /></div>}
        {changeCountry.error && <p role="alert" className="wrap feedback">{changeCountry.error}</p>}
        <Routes>
          <Route path="/login" element={<SignIn key="login" signup={false} region={region} regions={regions} />} />
          <Route path="/signup" element={<SignIn key="signup" signup region={region} regions={regions} />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/favourites" element={<FavouritesPage />} />
          <Route path="/for-you" element={<ForYou />} />
          <Route path="/moods" element={<Moods region={region} />} />
          <Route path="/" element={<Home region={region} demo={market.data?.demo} />} />
          <Route path="/browse" element={<Browse region={region} />} />
          <Route path="/movies/:id" element={<MoviePage region={region} />} />
          <Route path="*" element={<section className="wrap py-20">
            <h1 className="mb-4 text-4xl">Page unavailable</h1>
            <Link className="underline" to="/">Return home</Link>
          </section>} />
        </Routes>
      </main>
      <footer className="site-footer">
        <div className="wrap">
          <div className="footer-line">
            <Brand />
            <nav aria-label="Explore">
              <Link to="/?listing=released" onClick={() => window.scrollTo(0, 0)}>New releases</Link>
              <Link to="/?listing=upcoming" onClick={() => window.scrollTo(0, 0)}>Coming soon</Link>
              <Link to="/profile">My watchlist</Link>
            </nav>
            <button onClick={() => {
              window.scrollTo(0, 0)
              document.querySelector<HTMLElement>('.topbar .brand')?.focus({ preventScroll: true })
            }}>Back to top <ArrowUp size={16} /></button>
          </div>
          <div className="footer-line footer-credits">
            <a href="https://www.themoviedb.org" aria-label="TMDB"><img src={tmdb} width="88" alt="TMDB" /></a>
            <section aria-label="Credits">
              <p>This product uses the TMDB API but is not endorsed or certified by TMDB.</p>
              {market.data?.demo && <p>Demo catalogue · Fictional films with release dates for India and the US.</p>}
            </section>
            <a href="/api/v1/docs/">API docs ↗</a>
          </div>
        </div>
      </footer>
    </>
  )
}
