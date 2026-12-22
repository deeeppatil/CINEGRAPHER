import { useEffect, useState, useSyncExternalStore } from 'react'

export type User = { id: number; username: string; email: string; region: string }
type Credentials = { user: User; access: string }
export type Paginated<T> = { results: T[]; count: number; next: string | null; previous: string | null }
export type Review = { id: number; text: string; spoiler: boolean; updated_at: string; status: 'visible' | 'hidden' }

let credentials: Credentials | null | undefined
const listeners = new Set<() => void>()
const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('cinegrapher') : null
channel?.addEventListener('message', () => { setSession(null) })

function setSession(value: Credentials | null) {
  credentials = value
  listeners.forEach(fn => fn())
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

export function useUser() {
  return useSyncExternalStore(subscribe, () => credentials === undefined ? undefined : credentials?.user ?? null)
}

async function read<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (response.status === 429) throw new Error('Too many requests. Try again in a minute.')
  if (!response.ok) {
    const field = data && Object.keys(data)[0]
    const message = field && data[field]
    throw new Error(Array.isArray(message) ? message.join(' ') :
      typeof message === 'string' ? message : 'Request failed. Please try again.')
  }
  return data as T
}

async function send(path: string, init: RequestInit = {}) {
  return fetch('/api/v1/' + path, {
    ...init, credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(35000),
  })
}

async function sessionPost<T>(action: string, values?: Record<string, string>) {
  const { csrf, has_session } = await read<{ csrf: string; has_session: boolean }>(
    await send('auth/csrf/'),
  )
  if (action === 'refresh' && !has_session) return null
  const result = await send('auth/' + action + '/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
    body: JSON.stringify(values ?? {}),
  })
  if (action === 'refresh' && result.status === 401) return null
  return read<T>(result)
}

// Serialize rotations in this browser so concurrent tabs use the latest cookie.
async function locked(action: () => Promise<void>) {
  if (navigator.locks) await navigator.locks.request('cinegrapher-session', action)
  else await action()
}

let renewing: Promise<void> | null = null
export function restore() {
  if (!renewing) {
    renewing = locked(async () => {
      const previous = credentials
      const next = await sessionPost<Credentials>('refresh')
      if (previous === credentials) setSession(next)
    }).finally(() => { renewing = null })
  }
  return renewing
}

export async function signIn(action: 'signup' | 'login', values: Record<string, string>) {
  await locked(async () => {
    setSession(await sessionPost<Credentials>(action, values))
    channel?.postMessage('session changed')
  })
}

export async function logout() {
  await locked(async () => {
    await sessionPost('logout')
    setSession(null)
    channel?.postMessage('session changed')
  })
}

export async function api<T>(path: string, method = 'GET', body?: object) {
  const original = credentials
  const request = () => send(path, {
    method, body: body ? JSON.stringify(body) : undefined,
    headers: {
      ...(body ? { 'Content-Type': 'application/json' } : {}),
      ...(credentials ? { Authorization: 'Bearer ' + credentials.access } : {}),
    },
  })
  let result = await request()
  if (result.status === 401 && original) {
    if (credentials === original) await restore()
    if (credentials?.user.id !== original.user.id) throw new Error('Session changed. Please log in again.')
    result = await request()
  }
  return read<T>(result)
}

export async function updateProfile(changes: Partial<Pick<User, 'username' | 'region'>>) {
  const user = await api<User>('me/', 'PATCH', changes)
  if (credentials?.user.id === user.id) setSession({ ...credentials, user })
}

export function useResource<T>(path: string, delay = 0) {
  const user = useUser()
  const [sequence, setSequence] = useState(0)
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>()
  const key = String(user?.id) + ':' + path
  useEffect(() => {
    if (user === undefined) return
    let active = true
    const timer = setTimeout(() => {
      api<T>(path).then(data => { if (active) setResult({ key, data }) })
        .catch(err => { if (active) setResult({ key, error: err.message }) })
    }, delay)
    return () => { active = false; clearTimeout(timer) }
  }, [key, path, user, sequence, delay])
  return {
    ...(result?.key === key ? result : {}),
    retry: () => setSequence(n => n + 1),
    replace: (data: T) => setResult({ key, data }),
  }
}

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError('')
    try { await action() }
    catch (err) { setError(err instanceof Error ? err.message : 'Please try again.') }
    finally { setBusy(false) }
  }
  return { run, busy, error }
}
