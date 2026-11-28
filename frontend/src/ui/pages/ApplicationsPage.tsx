import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../../lib/api-client'
import type { Application, CandidateFact } from '../../types'
import { humanize, State } from '../components/opportunities'

export function ApplicationsPage() {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['applications'],
    queryFn: () => api<{ applications: Application[] }>('/api/applications'),
  })
  const facts = useQuery({
    queryKey: ['candidate-facts'],
    queryFn: () => api<{ facts: CandidateFact[] }>('/api/candidate-facts'),
  })
  const [newFact, setNewFact] = useState({ fact_key: '', value: '', verified: false })
  const [statusFilter, setStatusFilter] = useState<string>('all')

  const saveFact = useMutation({
    mutationFn: (fact: typeof newFact) =>
      api<{ facts: CandidateFact[] }>('/api/candidate-facts', {
        method: 'PUT',
        body: JSON.stringify({
          facts: [{ ...fact, source_label: 'Candidate supplied', evidence_quote: '' }],
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['candidate-facts'] })
      setNewFact({ fact_key: '', value: '', verified: false })
    },
  })

  const items = query.data?.applications || []
  const approvalCount = items.filter(
    (application) => application.status === 'awaiting_approval',
  ).length

  const filteredItems = useMemo(() => {
    if (statusFilter === 'all') return items
    return items.filter((item) => item.status === statusFilter)
  }, [items, statusFilter])

  const uniqueStatuses = useMemo(
    () => Array.from(new Set(items.map((item) => item.status))),
    [items],
  )

  return (
    <section>
      <div className="section-heading">
        <div>
          <span className="eyebrow">APPLICATION TRACKER</span>
          <h2>Your next steps</h2>
        </div>
        <span className="muted">
          {items.length} tracked · {approvalCount} awaiting approval
        </span>
      </div>

      <section className="panel">
        <span className="eyebrow">CANDIDATE FACTS</span>
        <h3>Information for application materials</h3>
        <p>
          Only facts you mark confirmed are used in generated materials. NEXORA stores
          these locally and does not send them to Gemini.
        </p>
        <div className="app-list">
          {(facts.data?.facts || []).map((fact) => (
            <div className="app-row" key={fact.fact_key}>
              <strong>{fact.fact_key}</strong>
              <span style={{ flex: 1 }}>
                {Array.isArray(fact.value) ? fact.value.join(', ') : String(fact.value)}
              </span>
              <span
                className={`tag ${fact.verification_status === 'user_confirmed' ? '' : 'warning'}`}
              >
                {fact.verification_status === 'user_confirmed'
                  ? 'Confirmed by you'
                  : 'Needs confirmation'}
              </span>
            </div>
          ))}
        </div>

        <form
          className="profile-fields"
          onSubmit={(event) => {
            event.preventDefault()
            if (newFact.fact_key.trim()) saveFact.mutate(newFact)
          }}
        >
          <label>
            Fact key
            <input
              value={newFact.fact_key}
              onChange={(event) =>
                setNewFact({
                  ...newFact,
                  fact_key: event.target.value.toLowerCase().replaceAll(' ', '_'),
                })
              }
              placeholder="skills, education, projects"
              pattern="[a-z][a-z0-9_.-]*"
              required
            />
          </label>
          <label className="full">
            Fact value
            <textarea
              value={newFact.value}
              onChange={(event) => setNewFact({ ...newFact, value: event.target.value })}
              required
            />
          </label>
          <label className="checkline full">
            <input
              type="checkbox"
              checked={newFact.verified}
              onChange={(event) =>
                setNewFact({ ...newFact, verified: event.target.checked })
              }
            />
            I confirm this fact is accurate
          </label>
          <div className="full">
            <button type="submit" className="button" disabled={saveFact.isPending}>
              {saveFact.isPending ? 'Saving…' : 'Save candidate fact'}
            </button>
          </div>
        </form>
        {saveFact.error && <p className="field-error">{saveFact.error.message}</p>}
      </section>

      {uniqueStatuses.length > 1 && (
        <div className="toolbar" style={{ marginTop: '1.25rem' }}>
          <div className="filter-pills" role="group" aria-label="Filter by status">
            <button
              type="button"
              className="pill-btn"
              aria-pressed={statusFilter === 'all'}
              onClick={() => setStatusFilter('all')}
            >
              All ({items.length})
            </button>
            {uniqueStatuses.map((status) => (
              <button
                key={status}
                type="button"
                className="pill-btn"
                aria-pressed={statusFilter === status}
                onClick={() => setStatusFilter(status)}
              >
                {humanize(status)}
              </button>
            ))}
          </div>
        </div>
      )}

      <div style={{ marginTop: '1rem' }}>
        <State
          loading={query.isLoading}
          error={query.error}
          empty={!query.isLoading && !query.error && items.length === 0}
        >
          <div className="app-list">
            {filteredItems.map((application) => (
              <article className="app-row" key={application.id}>
                <div className="app-icon" aria-hidden="true">
                  ↗
                </div>
                <div className="app-info">
                  <h3>{application.opportunity_title || 'Opportunity'}</h3>
                  <p>{application.opportunity_organization || 'Organization not stated'}</p>
                  <small>
                    Started {new Date(application.created_at).toLocaleDateString()}
                  </small>
                </div>
                <span className="tag">{humanize(application.status)}</span>
                <Link
                  to={`/applications/${application.id}/prepare`}
                  className="row-link"
                >
                  Prepare →
                </Link>
                <Link
                  to={`/opportunities/${application.opportunity_id}`}
                  className="row-link"
                >
                  View →
                </Link>
              </article>
            ))}
          </div>
        </State>
      </div>
    </section>
  )
}
