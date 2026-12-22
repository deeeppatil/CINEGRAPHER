import { Link, Navigate, useLocation } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { signIn, useAction, useUser } from '../api/session'
import type { Option } from '../api/catalogue'

export function SignIn({ signup, region, regions }: { signup: boolean; region: string; regions: Option[] }) {
  const { busy, error, run } = useAction()
  const location = useLocation()
  const user = useUser()
  const destination = location.state?.from || '/profile'
  const label = signup ? 'Create account' : 'Log in'
  if (user && signup) return <Navigate to="/favourites" state={{
    after: destination.startsWith('/movies/') ? destination : '/for-you',
  }} replace />
  if (user) return <Navigate to={destination} replace />
  return (
    <section className="auth-page wrap">
      <div className="auth-art" aria-hidden="true" />
      <form className="account-form" onSubmit={e => {
        e.preventDefault()
        const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
        run(async () => {
          await signIn(signup ? 'signup' : 'login', data)
        })
      }}>
        <p className="eyebrow">Cinegrapher</p>
        <h1 className="heading">{signup ? 'Create an account' : 'Welcome back'}</h1>
        <label>Username<input name="username" autoComplete="username" required maxLength={150} /></label>
        {signup && <label>Email<input type="email" name="email" autoComplete="email" required maxLength={254} /></label>}
        <label>Password<input type="password" name="password" autoComplete={signup ? 'new-password' : 'current-password'}
          required minLength={signup ? 8 : 1} maxLength={128} /></label>
        {signup && <label>Release country
          <select name="region" key={regions.length} defaultValue={region}>
            {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </label>}
        {error && <p className="feedback" role="alert">{error}</p>}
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
