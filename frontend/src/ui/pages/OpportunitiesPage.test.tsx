import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../lib/api-client'
import type { Opportunity } from '../../types'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { OpportunityDetailPage } from './OpportunitiesPage'

vi.mock('../../lib/api-client', () => ({
  api: vi.fn(),
  getApiBaseUrl: () => 'http://127.0.0.1:8000',
  setSessionToken: vi.fn(),
}))

afterEach(() => {
  vi.resetAllMocks()
})

describe('opportunity detail page', () => {
  it('shows field evidence, independent corroboration, risk cues, and original source links', async () => {
    const item: Opportunity = {
      opportunity_id: 'opportunity-42',
      verification_status: 'independently_corroborated',
      extraction: {
        opportunity_title: 'Research Intern',
        organization: 'Example Institute',
        evidence: [{ field_name: 'stipend', source_location: 'Compensation', quote: 'INR 10,000 per month' }],
      },
      source: { adapter: 'indeed', url: 'https://jobs.example/posting' },
      source_records: [{ url: 'https://board.example/posting', adapter: 'foundit' }],
      verification: {
        verification_reason: 'A separate host reports a matching title and employer.',
        independent_sources: [{ url: 'https://careers.example/intern' }],
        fraud_risk: { level: 'elevated_review', signals: [{ quote: 'Pay a registration fee before selection.' }] },
      },
    }
    vi.mocked(api).mockResolvedValue(item)
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(<QueryClientProvider client={queryClient}><MemoryRouter initialEntries={['/opportunities/opportunity-42']}><Routes>
      <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
    </Routes></MemoryRouter></QueryClientProvider>)

    expect(await screen.findByRole('heading', { level: 2, name: 'Research Intern' })).toBeInTheDocument()
    expect(screen.getByText((_, element) => element?.tagName === 'BLOCKQUOTE' && element.textContent?.includes('INR 10,000 per month') === true)).toBeInTheDocument()
    expect(screen.getByText(/separate host reports a matching title/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Independent corroboration/ })).toHaveAttribute('href', 'https://careers.example/intern')
    expect(screen.getByRole('link', { name: /Original posting/ })).toHaveAttribute('href', 'https://jobs.example/posting')
    expect(screen.getByRole('link', { name: /foundit/ })).toHaveAttribute('href', 'https://board.example/posting')
    expect(screen.getByText(/Pay a registration fee/)).toBeInTheDocument()
    expect(screen.getByText(/Risk review: Elevated Review/)).toBeInTheDocument()
  })
})
