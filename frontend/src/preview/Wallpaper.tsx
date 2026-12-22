import { useId } from 'react'
import { CinemaClub, Mark } from '../components/CinemaClub'

export const papers = ['Signature', 'Film archive', 'Aurora', 'Cinema club', 'Art deco', 'Premiere']

function Wordmark() {
  return <>
    <Mark />
    <text x="39" y="25" fill="currentColor" fontSize="26" fontWeight="820" letterSpacing="-1.3">Cinegrapher</text>
    <path fill="currentColor" d="M234 5q0 11 11 11-11 0-11 11 0-11-11-11 11 0 11-11"/>
  </>
}

function Strips() {
  return <>
    <rect width="368" height="142" fill="currentColor" opacity=".15" />
    <path d="M0 10H368M0 132H368" stroke="currentColor" strokeWidth="8" strokeDasharray="13 10"/>
    {[0, 1, 2].map(i => <g key={i} transform={'translate(' + (i * 122 + 5) + ' 20)'}>
      <rect width="113" height="102" rx="7" fill="var(--base)" stroke="currentColor" strokeWidth="2" />
      <text x="7" y="15" fill="currentColor" fontFamily="monospace" fontSize="12">0{i + 1}</text>
      {i === 0 && <g transform="translate(33 27) scale(1.5)"><Mark /></g>}
      {i === 1 && <g stroke="currentColor" fill="none">
        <path d="M0 51H113M57 0V102"/><circle cx="57" cy="51" r="34"/><circle cx="57" cy="51" r="30"/>
        <text x="57" y="66" fontSize="39" textAnchor="middle" fill="currentColor" fontFamily="Anton">3</text>
      </g>}
      {i === 2 && <path d="M57 19 65 42 89 43 70 58 77 82 57 68 36 82 44 58 24 43 49 42Z" fill="currentColor"/>}
    </g>)}
  </>
}

function Fans() {
  return <>
    {[-1, 0, 1].map(row => [-1, 0, 1].map(col =>
      <g key={row + '-' + col} transform={'translate(' + (col * 152 + (row ? 76 : 0)) + ' ' + (row * 70 + 106) + ')'}>
        <path d="M0 0-76-70Q0-157 76-70Z" fill="var(--base)" stroke="currentColor" strokeWidth="2.4"/>
        <path d="M-69-64Q0-144 69-64M-31-28Q0-61 31-28" fill="none" stroke="currentColor" strokeWidth="2"/>
        {Array.from({length: 11}, (_, i) => <path key={i} transform={'rotate(' + ((i - 5) * 8) + ')'}
          d="M0-43V-103" stroke="currentColor" strokeWidth="1.3" />)}
        <path d="M0-37 9-24 0-11-9-24Z" fill="currentColor"/>
      </g>
    ))}
  </>
}

function Pattern({ paper, id }: { paper: number; id: string }) {
  const [w, h, tilt] = [[270, 154, -22], [368, 174, -26], [], [], [152, 140, 0]][paper - 1]
  return <>
    <defs>
      <pattern id={id} width={w} height={h} patternUnits="userSpaceOnUse" patternTransform={'rotate(' + tilt + ')'}>
        {paper === 1 && <>
          <g transform="translate(6 10)"><Wordmark /></g>
          <g opacity=".66" transform="translate(-129 87)"><Wordmark /></g>
          <g opacity=".66" transform="translate(141 87)"><Wordmark /></g>
        </>}
        {paper === 2 && <Strips />}
          {paper === 5 && <Fans />}
      </pattern>
    </defs>
    <rect width="100%" height="100%" fill={'url(#' + id + ')'} opacity={paper === 5 ? .4 : .32} />
  </>
}

function Aurora({ id }: { id: string }) {
  return <>
    <defs>
      <linearGradient id={id} x2="15%" y2="100%">
        <stop stopColor="var(--shine)" />
        <stop offset=".26" stopColor="var(--glow)" stopOpacity=".45" />
        <stop offset="1" stopColor="var(--base)" stopOpacity="0" />
      </linearGradient>
    </defs>
    {['M-100 75C420 840 620 -100 1540 425', 'M-100 520C340 920 850 90 1540 290',
      'M-100 645C560 140 720 1280 1540 405', 'M-100 850C460 1030 1110 135 1540 745'].map((curve, index) =>
      <g key={index}>
        <path d={curve + 'V1050H-100Z'} fill={'url(#' + id + ')'} opacity=".64"/>
        {Array.from({ length: 15 }, (_, n) => <path key={n} d={curve} fill="none" stroke="currentColor"
          opacity={.52 - n * .035} transform={'translate(0 ' + n * (2.5 + n * .3) + ')'} />)}
      </g>)}
  </>
}

function Skyline({ id }: { id: string }) {
  return <>
    <defs>
      <linearGradient id={id} x2="0" y2="100%">
        <stop stopColor="var(--shine)" stopOpacity="0" />
        <stop offset="1" stopColor="var(--shine)" stopOpacity=".7" />
      </linearGradient>
      <pattern id={id + 'lit'} width="40" height="56" patternUnits="userSpaceOnUse">
        <path fill="currentColor" opacity=".5" d="M4 4h5v9H4zM16 4h5v9h-5zM28 21h5v9h-5zM4 38h5v9H4z"/>
      </pattern>
    </defs>
    {Array.from({length: 125}, (_, i) =>
      <circle key={i} cx={i * 419 % 1440} cy={i * i * 23 % 637} r={1 + i % 3 * .6} opacity={.2 + i % 5 * .14} fill="currentColor"/>)}
    <path d="M112 735 464 -120H838ZM1330 680 713 -100H356ZM163 720-280 0H-20ZM1270 700 1440-50H1800Z" fill={'url(#' + id + ')'}/>
    {[0, 1].map(layer => <g key={layer} opacity={layer ? 1 : .45}>
      {Array.from({ length: 21 }, (_, i) => {
        const top = 385 + (i * 127 % 229) + layer * 167
        return <g key={i} transform={'translate(' + (i * 72 - layer * 43) + ' ' + top + ')'}>
          <path d="M0 530V0H11V-25H32V-80H35V-25H65V0H76V530Z" fill="var(--base)" />
          <rect width="70" height="550" fill={'url(#' + id + 'lit)'} />
        </g>
      })}
    </g>)}
    <g transform="translate(402 516)">
      <rect width="636" height="124" rx="14" fill="var(--base)" stroke="currentColor" strokeWidth="5" strokeDasharray="5 8"/>
      <text fill="currentColor" fontFamily="Anton" fontSize="88" x="318" y="97" textAnchor="middle" letterSpacing="10">CINEGRAPHER</text>
    </g>
  </>
}

export function Wallpaper({ paper, mini = false }: { paper: number; mini?: boolean }) {
  const id = 'print-' + useId().replace(/:/g, '')
  if (paper === 4) return <CinemaClub mini={mini} />
  const panorama = paper === 3 || paper === 6
  return <div className={'paper paper-' + paper} aria-hidden>
    <svg width="100%" height="100%" viewBox={mini || panorama ? '0 0 1440 900' : undefined}
      preserveAspectRatio={panorama ? 'none' : 'xMidYMid slice'}>
      {paper === 3 ? <Aurora id={id} /> : paper === 6 ? <Skyline id={id} /> : <Pattern id={id} paper={paper} />}
    </svg>
  </div>
}
