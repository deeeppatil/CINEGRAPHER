import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { CinemaClub } from './components/CinemaClub'
import { App } from './app/App'
import './styles.css'
import './app/accounts.css'
import './app/recommendations.css'
import './app/moods.css'
import './app/cinema.css'
import './app/movie.css'
import './app/theme.css'

const root = createRoot(document.getElementById('root')!)
if (import.meta.env.DEV && window.location.pathname === '/preview') {
  import('./preview/Preview').then(({ Preview }) => root.render(<StrictMode><Preview /></StrictMode>))
} else {
  root.render(
    <StrictMode>
      <BrowserRouter>
        <div className="painted" data-palette="matinee">
          <CinemaClub />
          <App />
        </div>
      </BrowserRouter>
    </StrictMode>,
  )
}
