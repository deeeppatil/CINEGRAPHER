import { useState } from 'react'
import { Search, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useApi, localeName, type Movie, type Option, type Page } from '../api/catalogue'
import { Grid, Notice } from '../components/Films'

function Filters({ initial, apply }: { initial: URLSearchParams; apply: (params: URLSearchParams) => void }) {
  const genres = useApi<Option[]>('genres/')
  const languages = useApi<Option[]>('languages/')
  const [name, setName] = useState(initial.get('name') || '')
  const [actor, setActor] = useState(initial.get('actor') || '')
  const [actorPage, setActorPage] = useState(1)
  const show = name.trim() && !actor
  const people = useApi<Page<Option>>(show ? 'people/?' + new URLSearchParams({ q: name.trim(), page: String(actorPage) }) : null, 300)
  return (
    <form className="filters" onSubmit={event => {
      event.preventDefault()
      const params = new URLSearchParams()
      new FormData(event.currentTarget).forEach((value, key) => {
        if (typeof value === 'string' && value.trim()) params.set(key, value.trim())
      })
      if (actor) {
        params.set('actor', actor)
        params.set('name', name)
      }
      apply(params)
    }}>
      <label>Title
        <input type="search" name="q" placeholder="Any title" defaultValue={initial.get('q') || ''} maxLength={120} />
      </label>
      <label>Genre
        <select key={genres.data?.length} name="genre" defaultValue={initial.get('genre') || ''}>
          <option value="">All genres</option>
          {genres.data?.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      <label>Language
        <select key={languages.data?.length} name="language" defaultValue={initial.get('language') || ''}>
          <option value="">Any language</option>
          {languages.data?.map(l => <option key={l.id} value={l.id}>{l.id === l.name ? localeName(l.id) : l.name}</option>)}
        </select>
      </label>
      <label>Release year
        <input name="year" type="number" min="1870" max="2200" placeholder="Any year" defaultValue={initial.get('year') || ''} />
      </label>
      <div className="relative">
        <label>Actor
          <input value={name} placeholder="Find an actor" maxLength={120} autoComplete="off"
            onChange={e => { setActor(''); setName(e.target.value); setActorPage(1) }} />
        </label>
        {name && <button type="button" className="absolute right-2 bottom-3" aria-label="Clear actor"
          onClick={() => { setActor(''); setName(''); setActorPage(1) }}><X size={18} /></button>}
        {show &&
          <div className="people">
            {people.error ? <Notice {...people} /> : !people.data ? 'Searching…' :
              <>
                {!people.data.results.length && <p>No actors found</p>}
                {people.data.results.map(p =>
                  <button type="button" key={p.id} onClick={() => { setActor(p.id); setName(p.name) }}>{p.name}</button>)}
                {people.data.has_next && <button type="button" onClick={() => setActorPage(actorPage + 1)}>More actors →</button>}
              </>}
          </div>}
      </div>
      <button className="primary" disabled={Boolean(show)}><Search size={17} /> Search</button>
      {[genres, languages].map((state, i) => state.error && <Notice key={i} {...state} />)}
    </form>
  )
}

export function Browse({ region }: { region: string }) {
  const [params, setParams] = useSearchParams()
  const query = new URLSearchParams(params)
  query.delete('name')
  query.set('region', region)
  const state = useApi<Page<Movie>>('movies/?' + query)
  return (
    <section className="wrap catalogue pt-10">
      <div className="flex items-center justify-between gap-2">
        <h1 className="heading">Browse movies</h1>
        <Link className="text-sm text-accent" to="/browse">Clear filters</Link>
      </div>
      <Filters key={params.toString()} initial={params} apply={setParams} />
      <Grid state={state} paginate={next => {
        const updated = new URLSearchParams(params)
        updated.set('page', String(next))
        setParams(updated)
        window.scrollTo(0, 0)
      }} />
    </section>
  )
}
