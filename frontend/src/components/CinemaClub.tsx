import { useId } from 'react'
import { Clapperboard, Glasses, Popcorn, Star, Ticket, Video } from 'lucide-react'

export function Mark() {
  return <path fill="currentColor" d="M29 8 22 12a8 8 0 1 0 0 8l7 4A15 15 0 1 1 29 8ZM14 11v10l9-5z" />
}

function Doodles() {
  return <>
    {[Popcorn, Ticket, Clapperboard, Star, Glasses, Video].map((Icon, i) =>
      <g key={i} transform={'translate(' + (i % 3 * 104 + (i < 3 ? 4 : 52)) + ' ' + (i < 3 ? 4 : 98) + ')'}>
        <Icon size="47" strokeWidth="1.55" transform={'rotate(' + (i % 2 ? 19 : -18) + ' 24 24)'}/>
        <path fill="currentColor" d="M70 39q0 12 12 12-12 0-12 12 0-12-12-12 12 0 12-12" />
        <circle cx="22" cy="70" r="3" fill="currentColor" />
      </g>)}
    <g transform="translate(7 113) scale(.86)"><Mark /></g>
    <g transform="translate(175 20) scale(.8)"><Mark /></g>
  </>
}

export function CinemaClub({ mini = false }: { mini?: boolean }) {
  const id = 'club-' + useId().replace(/:/g, '')
  return <div className="paper cinema-club" aria-hidden>
    <svg width="100%" height="100%" viewBox={mini ? '0 0 1440 900' : undefined} preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id={id} width="312" height="188" patternUnits="userSpaceOnUse" patternTransform="rotate(-9)">
          <Doodles />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={'url(#' + id + ')'} opacity=".32" />
    </svg>
  </div>
}
