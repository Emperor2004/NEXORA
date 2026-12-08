import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api-client'
import App from './App'

vi.mock('../lib/api-client', () => ({
  api: vi.fn(),
  getApiBaseUrl: () => 'http://127.0.0.1:8000',
  setSessionToken: vi.fn(),
}))

afterEach(() => {
  vi.resetAllMocks()
})

function mockApiByRoute() {
  vi.mocked(api).mockImplementation(async (path: string) => {
    if (path === '/health') return { status: 'ok' }
    if (path.startsWith('/api/opportunities')) return { opportunities: [], total: 0 }
    if (path.startsWith('/api/applications')) return { applications: [] }
    if (path.startsWith('/api/candidate-facts')) return { facts: [] }
    if (path.startsWith('/api/notifications')) {
      return {
        notifications: [
          {
            id: 'notif-1',
            application_id: 'app-1',
            kind: 'application_submitted',
            title: 'Application submitted',
            message: 'Submitted to Acme Corp',
            read_at: null,
            created_at: '2026-12-05T10:00:00Z',
          },
        ],
        unread_count: 1,
      }
    }
    if (path === '/api/system/quota-status') {
      return {
        cloud_enabled: false,
        providers: { gemini: { available: false, reason: 'unconfigured' } },
      }
    }
    return {}
  })
}

function renderApp(initialPath = '/') {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('App UI rendering, navigation, and user events', () => {
  it('renders Overview and navigates cleanly across all main routes on click', async () => {
    mockApiByRoute()
    renderApp('/')

    // Overview / Dashboard
    expect(await screen.findByRole('heading', { level: 1 })).toBeVisible()

    // Navigate to Discover
    fireEvent.click(screen.getByRole('link', { name: /discover/i }))
    expect(await screen.findByRole('button', { name: /run discovery/i })).toBeVisible()

    // Navigate to Opportunities
    fireEvent.click(screen.getByRole('link', { name: /opportunities/i }))
    expect(await screen.findByRole('heading', { name: /opportunities/i })).toBeVisible()
    expect(screen.getByRole('button', { name: /refresh live/i })).toBeVisible()

    // Navigate to Applications
    fireEvent.click(screen.getByRole('link', { name: /applications/i }))
    expect(await screen.findByRole('heading', { name: /your next steps/i })).toBeVisible()

    // Navigate to Settings
    fireEvent.click(screen.getByRole('link', { name: /settings/i }))
    expect(await screen.findByRole('heading', { name: /local api access/i })).toBeVisible()
  })

  it('dismisses submission notification banner on user click', async () => {
    mockApiByRoute()
    renderApp('/')

    expect(await screen.findByText(/Submitted to Acme Corp/i)).toBeVisible()
    const dismissButton = screen.getByRole('button', { name: /dismiss/i })
    fireEvent.click(dismissButton)

    await waitFor(() => {
      expect(vi.mocked(api)).toHaveBeenCalledWith(
        '/api/notifications/notif-1/read',
        expect.objectContaining({ method: 'PATCH' }),
      )
    })
  })

  it('renders fallback message visibly for unknown routes', async () => {
    mockApiByRoute()
    renderApp('/nonexistent-route')
    expect(await screen.findByText(/page not found/i)).toBeVisible()
  })
})
