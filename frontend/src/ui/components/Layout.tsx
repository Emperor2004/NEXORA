import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { getApiBaseUrl } from '../../lib/api-client'
import type { ApplicationNotification } from '../../types'
import { NexoraMascot, type MascotMood } from './NexoraMascot'
import { RoamingMascot } from './RoamingMascot'

const NAV_ITEMS = [
  { to: '/', label: 'Overview', end: true },
  { to: '/discover', label: 'Discover' },
  { to: '/opportunities', label: 'Opportunities' },
  { to: '/applications', label: 'Applications' },
  { to: '/settings', label: 'Settings' },
]

type LayoutProps = {
  apiConnected: boolean
  mascotMood?: MascotMood
  newestSubmission?: ApplicationNotification
  onDismissNotification: (id: string) => void
  children: ReactNode
}

export function Layout({
  apiConnected,
  mascotMood = 'idle',
  newestSubmission,
  onDismissNotification,
  children,
}: LayoutProps) {
  return (
    <div className="shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <aside className="sidebar">
        <Link className="brand" to="/">
          NEXORA
          <span>FIELD NOTES FOR YOUR NEXT STEP</span>
        </Link>

        <div className="sidebar-mascot">
          <NexoraMascot size="sm" mood={mascotMood} />
        </div>

        <nav aria-label="Primary">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}>
              <span className="nav-dot" aria-hidden="true" />
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="side-footer" aria-live="polite">
          <span className={`pulse ${apiConnected ? '' : 'off'}`} aria-hidden="true" />
          <span>API {apiConnected ? 'connected' : 'unavailable'}</span>
          <small>{getApiBaseUrl()}</small>
        </div>
      </aside>

      <main id="main-content" tabIndex={-1}>
        <header className="topbar">
          <div>
            <span className="eyebrow">INTERNSHIP INTELLIGENCE</span>
            <h1>Find work that moves you forward.</h1>
          </div>
          <Link className="button primary" to="/discover">
            Start a search <span aria-hidden="true">↗</span>
          </Link>
        </header>

        {newestSubmission && (
          <div className="notice notification-banner" role="status">
            <div>
              <strong>{newestSubmission.title}</strong>
              <p>{newestSubmission.message}</p>
            </div>
            <Link
              className="row-link"
              to={`/applications/${encodeURIComponent(newestSubmission.application_id)}/prepare`}
            >
              View application
            </Link>
            <button
              type="button"
              className="button"
              onClick={() => onDismissNotification(newestSubmission.id)}
            >
              Dismiss
            </button>
          </div>
        )}

        {children}
      </main>

      <RoamingMascot moodOverride={mascotMood} />
    </div>
  )
}

