import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DiscoverPage, type DiscoveryMutation } from './DiscoverPage'

function mutationStub(mutate: ReturnType<typeof vi.fn>) {
  return { mutate, data: undefined, error: null, isPending: false } as unknown as DiscoveryMutation
}

describe('discovery page', () => {
  it('validates the search brief and submits the backend request schema', async () => {
    const user = userEvent.setup()
    const mutate = vi.fn()
    render(<DiscoverPage mutation={mutationStub(mutate)} />)

    await user.click(screen.getByRole('button', { name: /Run discovery/ }))
    expect(await screen.findByText(/at least 10 characters/)).toBeInTheDocument()
    expect(mutate).not.toHaveBeenCalled()

    await user.type(screen.getByRole('textbox', { name: 'Your search brief' }), 'Summer research internships in biology')
    await user.click(screen.getByRole('button', { name: /Run discovery/ }))

    expect(mutate).toHaveBeenCalledWith({
      user_request: 'Summer research internships in biology',
      max_results: 5,
      candidate_profile: null,
      allow_cloud_processing: false,
    })
  })

  it('includes only explicitly entered candidate fields when the profile option is enabled', async () => {
    const user = userEvent.setup()
    const mutate = vi.fn()
    render(<DiscoverPage mutation={mutationStub(mutate)} />)

    await user.type(screen.getByRole('textbox', { name: 'Your search brief' }), 'Summer research internships in biology')
    await user.click(screen.getByRole('checkbox', { name: /Allow Gemini to process my search brief/ }))
    await user.click(screen.getByRole('checkbox', { name: /Include candidate details/ }))
    await user.type(screen.getByLabelText('Degrees, comma separated'), 'BSc, MSc')
    await user.type(screen.getByLabelText('Fields of study'), 'Biology')
    await user.click(screen.getByRole('button', { name: /Run discovery/ }))

    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({
      allow_cloud_processing: true,
      candidate_profile: expect.objectContaining({
        degrees: ['BSc', 'MSc'],
        branches: ['Biology'],
        preferred_locations: [],
        cgpa: null,
      }),
    }))
  })
})
