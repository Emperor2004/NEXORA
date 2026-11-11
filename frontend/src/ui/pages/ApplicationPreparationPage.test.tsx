import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ApplicationPreparationPage } from './ApplicationPreparationPage'

afterEach(() => vi.unstubAllGlobals())

function setup() {
  const preparation = {
    id: 'prep-1', application_id: 'app-1', revision: 1, payload_digest: 'a'.repeat(64), created_at: '2026-11-03T00:00:00Z',
    documents: {
      resume: { format: 'text/markdown', content: '# Candidate resume' },
      cover_letter: { format: 'text/plain', content: 'Dear Example Lab' },
      answers: [{ question: 'Why this role?', answer: null, status: 'needs_user_input' }],
      opportunity: { title: 'Research intern', organization: 'Example Lab', source_url: 'https://example.test/job' },
    },
    form_mapping: { fields: [], mappings: [] },
  }
  let status = 'prepared'
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url.endsWith('/api/applications/app-1/preparation')) {
      return new Response(JSON.stringify({
        application: { id: 'app-1', opportunity_id: 'opp-1', opportunity_title: 'Research intern', opportunity_organization: 'Example Lab', status, notes: '', created_at: '2026-11-03T00:00:00Z' },
        preparation, submission_attempts: [],
      }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    if (url.endsWith('/api/opportunities/opp-1')) {
      return new Response(JSON.stringify({ opportunity_id: 'opp-1', extraction: { application_url: 'https://example.test/apply' }, source: { url: 'https://example.test/job' } }), { status: 200 })
    }
    if (url.endsWith('/request-approval')) {
      status = 'awaiting_approval'
      return new Response(JSON.stringify({ status }), { status: 200 })
    }
    if (url.endsWith('/approve')) {
      status = 'approved'
      return new Response(JSON.stringify({ id: 'approval-1' }), { status: 200 })
    }
    if (url.endsWith('/submit')) {
      status = 'submitted'
      return new Response(JSON.stringify({ id: 'attempt-1', status: 'submitted' }), { status: 200 })
    }
    return new Response(JSON.stringify({ detail: 'Unexpected request' }), { status: 404 })
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/applications/app-1/prepare']}><Routes><Route path="/applications/:id/prepare" element={<ApplicationPreparationPage />} /></Routes></MemoryRouter></QueryClientProvider>)
  return { fetchMock }
}

describe('application preparation page', () => {
  it('previews documents and requires the per-application approval checkbox', async () => {
    const { fetchMock } = setup()
    expect(await screen.findByText('# Candidate resume')).toBeInTheDocument()
    const queueButton = screen.getByRole('button', { name: 'Request approval' })
    fireEvent.click(queueButton)
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/request-approval'))).toBe(false)
    fireEvent.click(screen.getByRole('checkbox', { name: /I reviewed this revision/ }))
    fireEvent.click(queueButton)
    await screen.findByRole('button', { name: 'Approve this application' })
    const approveButton = screen.getByRole('button', { name: 'Approve this application' })
    fireEvent.click(approveButton)
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/approve'))).toBe(false)
    fireEvent.click(screen.getByRole('checkbox', { name: /I approve this specific application/ }))
    fireEvent.click(approveButton)
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/approve'))).toBe(true))
  })

  it('requires final confirmation before submission and displays a confirmed state', async () => {
    const { fetchMock } = setup()
    const queueConfirmation = await screen.findByRole('checkbox', { name: /I reviewed this revision/ })
    fireEvent.click(queueConfirmation)
    fireEvent.click(screen.getByRole('button', { name: 'Request approval' }))
    fireEvent.click(await screen.findByRole('checkbox', { name: /I approve this specific application/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Approve this application' }))
    const submitButton = await screen.findByRole('button', { name: 'Confirm and submit' })
    fireEvent.click(submitButton)
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/submit'))).toBe(true))
    expect(await screen.findByText('Status: Submitted')).toBeInTheDocument()
  })
})
