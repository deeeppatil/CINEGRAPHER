import { Link, Navigate, useLocation } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { signIn, useAction, useUser } from '../api/session'
import type { Option } from '../api/catalogue'
import { Mark } from '../components/CinemaClub'

function GoogleIcon() {
  return (
    <svg viewBox="0 0 48 48" width="18" height="18" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  )
}

export function SignIn({ signup, region, regions }: { signup: boolean; region: string; regions: Option[] }) {
  const { busy, error, run } = useAction()
  const location = useLocation()
  const user = useUser()
  const destination = location.state?.from || '/profile'
  const label = signup ? 'Create account' : 'Log in'
  const googleError = new URLSearchParams(location.search).get('google_error')
  if (user && signup) return <Navigate to="/favourites" state={{
    after: destination.startsWith('/movies/') ? destination : '/for-you',
  }} replace />
  if (user) return <Navigate to={destination} replace />
  return (
    <section className="auth-page wrap">
      <div className="auth-art" aria-hidden="true">
        <svg viewBox="0 0 32 32" className="auth-logo"><Mark /></svg>
        <span className="auth-name">Cinegrapher</span>
        <span className="auth-tagline">Find your next favourite film</span>
      </div>
      <form className="account-form" onSubmit={e => {
        e.preventDefault()
        const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
        run(async () => {
          await signIn(signup ? 'signup' : 'login', data)
        })
      }}>
        <p className="eyebrow">Cinegrapher</p>
        <h1 className="heading">{signup ? 'Create an account' : 'Welcome back'}</h1>
        <a className="google-button" href={'/api/v1/auth/google/?' + new URLSearchParams({ region, next: destination })}>
          <GoogleIcon /> Continue with Google
        </a>
        <div className="auth-divider"><span>or</span></div>
        <label>Username<input name="username" autoComplete="username" required maxLength={150} /></label>
        {signup && <label>Email<input type="email" name="email" autoComplete="email" required maxLength={254} /></label>}
        <label>Password<input type="password" name="password" autoComplete={signup ? 'new-password' : 'current-password'}
          required minLength={signup ? 8 : 1} maxLength={128} /></label>
        {signup && <label>Release country
          <select name="region" key={regions.length} defaultValue={region}>
            {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </label>}
        {(error || googleError) && <p className="feedback" role="alert">{error || googleError}</p>}
        <button className="primary" disabled={busy || user === undefined}>{busy ? 'Please wait…' : label} <ArrowRight size={17} /></button>
        <p className="text-sm text-neutral-400">{signup ? 'Already a member? ' : 'New to Cinegrapher? '}
          <Link className="text-accent" to={signup ? '/login' : '/signup'} state={location.state}>
            {signup ? 'Log in' : 'Create an account'}
          </Link>
        </p>
      </form>
    </section>
  )
}
