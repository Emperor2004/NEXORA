import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import type { Opportunity } from '../../types'
import { OpportunityList, State } from './opportunities'

const sample: Opportunity = {
  opportunity_id: 'opportunity-42',
  verification_status: 'official_source_unverified_employer',
  extraction: { opportunity_title: 'Research Intern', organization: 'Example Institute', location: 'Remote' },
  source: { adapter: 'government_portal', url: 'https://example.gov.in/internship' },
  ranking: { score: 86.4 },
}

describe('shared opportunity components', () => {
  it('renders the opportunity identity, source, ranking, verification, and detail link', () => {
    render(<MemoryRouter><OpportunityList items={[sample]} /></MemoryRouter>)

    expect(screen.getByText('Research Intern')).toBeInTheDocument()
    expect(screen.getByText('Example Institute · Remote')).toBeInTheDocument()
    expect(screen.getByText('government_portal')).toBeInTheDocument()
    expect(screen.getByText('86 fit')).toBeInTheDocument()
    expect(screen.getByText('Official Source Unverified Employer')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Research Intern/ })).toHaveAttribute('href', '/opportunities/opportunity-42')
  })

  it('shows loading, API error, and empty states without rendering page content', () => {
    const { rerender } = render(<State loading><span>page content</span></State>)
    expect(screen.getByText('Loading NEXORA data…')).toBeInTheDocument()
    expect(screen.queryByText('page content')).not.toBeInTheDocument()

    rerender(<State error={new Error('API denied')}><span>page content</span></State>)
    expect(screen.getByText(/API denied/)).toBeInTheDocument()
    expect(screen.queryByText('page content')).not.toBeInTheDocument()

    rerender(<State empty><span>page content</span></State>)
    expect(screen.getByText(/No records yet/)).toBeInTheDocument()
  })
})
