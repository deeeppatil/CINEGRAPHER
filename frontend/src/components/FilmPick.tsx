import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { dateLabel, localeName, type Movie } from '../api/catalogue'
import { Poster } from './Films'

export type Suggestion = Omit<Movie, 'synopsis' | 'backdrop'> & { reason: string }

export function FilmPick({ film }: { film: Suggestion }) {
  const upcoming = film.release_date && film.release_date > new Date().toISOString().slice(0, 10)
  return (
    <Link to={'/movies/' + film.id} className="film-pick">
      <Poster movie={film} />
      <div className="pick-copy">
        <div className="pick-meta">
          {[film.genres[0], localeName(film.language), film.runtime_minutes && film.runtime_minutes + ' min']
            .filter(Boolean).join(' · ')}
        </div>
        <h2>{film.title}</h2>
        {upcoming && film.release_date && <span className="upcoming-label">Opens {dateLabel(film.release_date)}</span>}
        {!film.release_date && <span className="upcoming-label">Release date unconfirmed</span>}
        <p>{film.reason}</p>
        <span className="pick-more">View details <ArrowRight size={15} /></span>
      </div>
    </Link>
  )
}
