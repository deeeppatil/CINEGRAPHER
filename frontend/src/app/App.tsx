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
import { Info } from '../pages/Info'

const pageNames: Record<string, string> = {
  '/': 'Discover', '/browse': 'Browse movies', '/for-you': 'For you', '/moods': 'Mood picks',
  '/favourites': 'Favourites', '/login': 'Log in', '/signup': 'Create an account', '/profile': 'My profile',
  '/about': 'About us', '/terms': 'Terms of service', '/privacy': 'Privacy policy', '/contact': 'Contact',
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
  const query = new URLSearchParams(location.search)
  const listing = query.get('listing')
  const profileTab = query.get('tab')
  const active = (on: boolean) => (on ? 'active' : '')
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
            <NavLink to="/" className={() => active(location.pathname === '/' && listing !== 'released')}>Discover</NavLink>
            <NavLink to="/?listing=released" onClick={() => window.scrollTo(0, 0)}
              className={() => active(location.pathname === '/' && listing === 'released')}>New releases</NavLink>
            <NavLink to="/browse">Browse</NavLink>
            <NavLink to="/moods">Moods</NavLink>
            <NavLink to="/for-you">For you</NavLink>
            <NavLink to="/profile?tab=watchlist"
              className={() => active(location.pathname === '/profile' && (profileTab ?? 'watchlist') === 'watchlist')}>My watchlist</NavLink>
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
          {(['about', 'terms', 'privacy', 'contact'] as const).map(page =>
            <Route key={page} path={'/' + page} element={<Info page={page} />} />)}
          <Route path="*" element={<section className="wrap py-20">
            <h1 className="mb-4 text-4xl">Page unavailable</h1>
            <Link className="underline" to="/">Return home</Link>
          </section>} />
        </Routes>
      </main>
      <footer className="site-footer">
        <div className="wrap">
          <div className="footer-grid">
            <div className="footer-about">
              <Brand />
              <p>Discover films, check release dates for your country and decide what’s worth watching with the community.</p>
              <button className="footer-top" onClick={() => {
                window.scrollTo(0, 0)
                document.querySelector<HTMLElement>('.topbar .brand')?.focus({ preventScroll: true })
              }}>Back to top <ArrowUp size={16} /></button>
            </div>
            <nav aria-label="Explore" className="footer-col">
              <h2>Explore</h2>
              <Link to="/?listing=released" onClick={() => window.scrollTo(0, 0)}>New releases</Link>
              <Link to="/?listing=upcoming" onClick={() => window.scrollTo(0, 0)}>Coming soon</Link>
              <Link to="/browse">Browse movies</Link>
              <Link to="/moods">Mood picks</Link>
            </nav>
            <nav aria-label="Your library" className="footer-col">
              <h2>Your library</h2>
              <Link to="/profile?tab=watchlist">My watchlist</Link>
              <Link to="/favourites">Favourites</Link>
              <Link to="/for-you">For you</Link>
              <Link to="/profile">My profile</Link>
            </nav>
            <nav aria-label="Documentation" className="footer-col">
              <h2>Documentation</h2>
              <a href="/api/v1/docs/">API reference ↗</a>
              <a href="/api/v1/schema/">OpenAPI schema ↗</a>
              <a href="/api/v1/health/">Service status ↗</a>
            </nav>
            <nav aria-label="Company" className="footer-col">
              <h2>Company</h2>
              <Link to="/about">About us</Link>
              <Link to="/contact">Contact</Link>
              <Link to="/terms">Terms of service</Link>
              <Link to="/privacy">Privacy policy</Link>
            </nav>
          </div>
          <div className="footer-bottom">
            <p>© {new Date().getFullYear()} Cinegrapher Studios Pvt. Ltd. All rights reserved.</p>
            {market.data?.demo && <p>Demo catalogue · Fictional films with release dates for India and the US.</p>}
            <p className="footer-version">Version 1.0.0 · Made with ♥ for film lovers</p>
          </div>
        </div>
      </footer>
    </>
  )
}
