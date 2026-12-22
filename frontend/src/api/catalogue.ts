import { useEffect, useState } from 'react'

export type Option = { id: string; name: string }
export type Page<T> = { results: T[]; page: number; has_next: boolean }
export type Movie = {
  id: number
  title: string
  language: string
  genres: string[]
  runtime_minutes: number | null
  release_date: string | null
  synopsis: string
  poster: string
  backdrop: string
}
export type Details = Movie & {
  directors: string[]
  cast: (Option & { character: string; photo: string })[]
  trailer: string | null
}
export type State<T> = { data?: T; error?: string; retry: () => void }

export function useApi<T>(path: string | null, delay = 0, retryUnavailable = false): State<T> {
  const [attempt, setAttempt] = useState(0)
  const key = path + '#' + attempt
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>()
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 35000)
    let active = true
    const timer = window.setTimeout(async () => {
      try {
        const load = () => fetch('/api/v1/' + path, { signal: controller.signal })
        let response = await load()
        if (retryUnavailable && response.status === 503 && !response.headers.has('Retry-After')) {
          await new Promise(resolve => window.setTimeout(resolve, 800))
          if (!active) return
          response = await load()
        }
        if (!response.ok) {
          const message = response.status === 404 ? 'Film not found.'
            : response.status === 400 ? 'Please check your filters.'
            : response.status === 429 ? 'Too many requests. Try again in a minute.'
            : 'Couldn’t load the catalogue.'
          if (active) setResult({ key, error: message })
          return
        }
        const data = await response.json() as T
        if (active) setResult({ key, data })
      } catch {
        if (active) setResult({ key, error: 'Connection failed. Check your network and retry.' })
      } finally {
        window.clearTimeout(timeout)
      }
    }, delay)
    return () => {
      active = false
      window.clearTimeout(timer)
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [key, path, delay, retryUnavailable])
  return {
    ...(result?.key === key ? result : {}),
    retry: () => setAttempt(value => value + 1),
  }
}

export const localeName = (code: string) => {
  try {
    return new Intl.DisplayNames(['en'], { type: 'language' }).of(code) || code
  } catch {
    return code
  }
}

export function dateLabel(date: string) {
  return new Date(date + 'T00:00:00').toLocaleDateString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric',
  })
}
