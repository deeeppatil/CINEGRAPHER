import { Link } from 'react-router-dom'

// Placeholder company and legal copy for the footer links. Not legal advice.
const PAGES = {
  about: {
    title: 'About Cinegrapher',
    sections: [
      ['Who we are', 'Cinegrapher is a small team of film lovers building a calmer way to discover movies, keep a watchlist and hear what other viewers really think.'],
      ['What we do', 'We bring together release dates for your country, community ratings and reviews, the Watch-Worthy Meter and personal suggestions based on your mood and viewing history.'],
      ['Contact', 'Write to hello@cinegrapher.example for questions, feedback or partnership ideas.'],
    ],
  },
  terms: {
    title: 'Terms of Service',
    sections: [
      ['Using Cinegrapher', 'By creating an account you agree to use the service for personal, non-commercial purposes and to keep your login details private.'],
      ['Your content', 'You keep ownership of the reviews and ratings you post. You give us permission to display them on Cinegrapher. Reviews that break community rules may be hidden by moderators.'],
      ['Availability', 'Movie information comes from third-party catalogues and may be incomplete or change without notice. The service is provided as is.'],
      ['Changes', 'We may update these terms. Continued use after an update means you accept the new terms.'],
    ],
  },
  privacy: {
    title: 'Privacy Policy',
    sections: [
      ['What we collect', 'Your username, email address, country, and the lists, ratings, reviews and votes you add. We do not sell your personal information.'],
      ['How we use it', 'To run your account, show release dates for your country and personalise recommendations. Sign-in sessions use a secure, HttpOnly cookie.'],
      ['Your choices', 'You can change your country or remove your ratings, reviews and votes at any time from your profile and movie pages.'],
      ['Contact', 'Questions about privacy? Email privacy@cinegrapher.example.'],
    ],
  },
  contact: {
    title: 'Contact us',
    sections: [
      ['General', 'hello@cinegrapher.example'],
      ['Support', 'support@cinegrapher.example. We usually reply within two working days.'],
      ['Press', 'press@cinegrapher.example'],
      ['Office', 'Cinegrapher Studios, 42 Reel Street, Mumbai 400001, India'],
    ],
  },
} as const

export type InfoPage = keyof typeof PAGES

export function Info({ page }: { page: InfoPage }) {
  const { title, sections } = PAGES[page]
  return (
    <article className="wrap info-page">
      <h1>{title}</h1>
      <p className="info-updated">Last updated 1 December 2026</p>
      {sections.map(([heading, body]) => (
        <section key={heading}>
          <h2>{heading}</h2>
          <p>{body}</p>
        </section>
      ))}
      <Link to="/" className="underline">Back to Discover</Link>
    </article>
  )
}
