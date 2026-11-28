import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../lib/api-client'
import type { Application, Opportunity } from '../../types'
import { emitMascotReaction } from '../components/mascotEvents'
import {
  humanize,
  OpportunityList,
  organizationOf,
  sourceUrl,
  State,
  titleOf,
  useOpportunities,
  verificationLabel,
} from '../components/opportunities'

export function OpportunitiesPage() {
  const queryClient = useQueryClient()
  const query = useOpportunities()
  const items = query.data?.opportunities || []
  const [searchTerm, setSearchTerm] = useState('')
  const [filterStatus, setFilterStatus] = useState<'all' | 'corroborated' | 'review'>('all')
  const [liveStatus, setLiveStatus] = useState<string | null>(null)

  const liveSearch = useMutation({
    mutationFn: (brief: string) =>
      api<{ opportunities?: Opportunity[]; search_mode?: string }>('/api/workflow/run', {
        method: 'POST',
        body: JSON.stringify({
          user_request: brief,
          max_results: 5,
          allow_cloud_processing: false,
          candidate_profile: null,
        }),
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['opportunities'] })
      if (res.search_mode === 'offline_cached') {
        setLiveStatus('Live search unreachable — showing saved opportunities.')
        emitMascotReaction({ mood: 'thinking', quip: 'Offline — loaded saved leads!', durationMs: 2600 })
      } else {
        const count = res.opportunities?.length ?? 0
        setLiveStatus(`Live search completed (${count} found).`)
        emitMascotReaction({ mood: 'happy', quip: `Fresh search: ${count} found!`, jump: true, durationMs: 2600 })
      }
    },
    onError: () => {
      emitMascotReaction({ mood: 'thinking', quip: 'Live search failed!', durationMs: 2500 })
    },
  })

  const handleLiveSearch = () => {
    const trimmed = searchTerm.trim()
    const brief =
      trimmed.length >= 10
        ? trimmed
        : trimmed
          ? `Internships related to ${trimmed}`
          : 'Software engineering and research internships'
    setLiveStatus(null)
    liveSearch.mutate(brief)
  }

  const filtered = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    return items.filter((item) => {
      if (filterStatus === 'corroborated') {
        const status = (item.verification_status || item.verification?.verification_status || '').toLowerCase()
        if (!status.includes('corroborated')) return false
      } else if (filterStatus === 'review') {
        const risk = (item.verification?.fraud_risk?.level || item.fraud_risk?.level || '').toLowerCase()
        if (!risk.includes('elevated') && !risk.includes('high')) return false
      }
      if (!q) return true
      const haystack = `${titleOf(item)} ${organizationOf(item)} ${item.extraction?.location || ''}`.toLowerCase()
      return haystack.includes(q)
    })
  }, [items, searchTerm, filterStatus])

  return (
    <section>
      <div className="section-heading">
        <div>
          <span className="eyebrow">YOUR LIBRARY</span>
          <h2>Opportunities</h2>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <span className="muted">
            {filtered.length} of {items.length} records
          </span>
          <button
            type="button"
            className="button primary"
            disabled={liveSearch.isPending}
            onClick={handleLiveSearch}
          >
            {liveSearch.isPending ? 'Searching live…' : 'Refresh live ↗'}
          </button>
        </div>
      </div>

      {liveStatus && (
        <div className="notice" role="status">
          {liveStatus}
        </div>
      )}
      {liveSearch.error && (
        <div className="notice error">{liveSearch.error.message}</div>
      )}

      {items.length > 0 && (
        <div className="toolbar">
          <input
            type="search"
            className="search-input"
            aria-label="Filter opportunities"
            placeholder="Filter by title, organization, or location…"
            value={searchTerm}
            onChange={(event) => setSearchTerm(event.target.value)}
          />
          <div className="filter-pills" role="group" aria-label="Verification filter">
            <button
              type="button"
              className="pill-btn"
              aria-pressed={filterStatus === 'all'}
              onClick={() => setFilterStatus('all')}
            >
              All ({items.length})
            </button>
            <button
              type="button"
              className="pill-btn"
              aria-pressed={filterStatus === 'corroborated'}
              onClick={() => setFilterStatus('corroborated')}
            >
              Corroborated
            </button>
            <button
              type="button"
              className="pill-btn"
              aria-pressed={filterStatus === 'review'}
              onClick={() => setFilterStatus('review')}
            >
              Needs Review
            </button>
          </div>
        </div>
      )}

      <State
        loading={query.isLoading}
        error={query.error}
        empty={!query.isLoading && !query.error && items.length === 0}
      >
        {filtered.length === 0 ? (
          <div className="state">No opportunities match your current filter.</div>
        ) : (
          <OpportunityList items={filtered} />
        )}
      </State>
    </section>
  )
}

export function OpportunityDetailPage() {
  const { id = '' } = useParams()
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['opportunity', id],
    queryFn: () => api<Opportunity>(`/api/opportunities/${encodeURIComponent(id)}`),
  })
  const create = useMutation({
    mutationFn: () =>
      api<Application>('/api/applications', {
        method: 'POST',
        body: JSON.stringify({ opportunity_id: id, notes: '' }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['applications'] }),
  })
  const item = query.data
  const risk = item?.verification?.fraud_risk || item?.fraud_risk || {}
  const riskSignals = risk.signals || risk.indicators || []
  const companyResearch = item?.verification?.company_research
  const researchSources = companyResearch?.sources || []

  return (
    <State loading={query.isLoading} error={query.error}>
      {item && (
        <>
          <Link className="back" to="/opportunities">
            ← All opportunities
          </Link>
          <section className="detail-head">
            <div className="card-badges">
              <span className="tag">{item.source?.adapter || 'SOURCE RECORD'}</span>
              {item.source_tier && (
                <span className="tier-badge">{item.source_tier.toUpperCase()}</span>
              )}
            </div>
            <h2>{titleOf(item)}</h2>
            <p>
              {organizationOf(item)} · {item.extraction?.location || 'Location not stated'}
            </p>
            <div className="detail-actions">
              {sourceUrl(item) && (
                <a className="button" href={sourceUrl(item)} target="_blank" rel="noreferrer">
                  Original posting ↗
                </a>
              )}
              <button
                type="button"
                className="button primary"
                onClick={() => create.mutate()}
                disabled={create.isPending}
              >
                {create.isPending ? 'Tracking…' : create.isSuccess ? 'Tracked ✓' : 'Track application'}
              </button>
            </div>
            {create.error && <p className="field-error">{create.error.message}</p>}
          </section>

          <div className="detail-grid">
            <section className="panel">
              <span className="eyebrow">SOURCE BACKED DETAILS</span>
              <h3>What the posting says</h3>
              <dl>
                {Object.entries(item.extraction || {})
                  .filter(
                    ([key, value]) =>
                      value != null && !['evidence', 'raw_text'].includes(key),
                  )
                  .map(([key, value]) => (
                    <div key={key}>
                      <dt>{humanize(key)}</dt>
                      <dd>{Array.isArray(value) ? value.join(', ') : String(value)}</dd>
                    </div>
                  ))}
              </dl>
              {Array.isArray(item.extraction?.evidence) && (
                <>
                  <h3>Evidence</h3>
                  {item.extraction.evidence.map((evidence: any, index: number) => (
                    <blockquote key={index}>
                      “{evidence.quote || evidence.text || JSON.stringify(evidence)}”
                      <small>
                        {evidence.field_name ||
                          evidence.field ||
                          evidence.source_location ||
                          evidence.source ||
                          'Source evidence'}
                      </small>
                    </blockquote>
                  ))}
                </>
              )}
            </section>

            <aside>
              <div className="panel">
                <span className="eyebrow">VERIFICATION</span>
                <h3>{verificationLabel(item)}</h3>
                <p>
                  {item.verification?.verification_reason ||
                    'Employer corroboration is assessed independently from the page’s official or platform domain.'}
                </p>
                {item.verification?.independent_sources?.map((source: any, index: number) =>
                  source.url ? (
                    <a
                      className="source-link"
                      key={source.url + index}
                      href={source.url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Independent corroboration ↗
                      <br />
                      {source.url}
                    </a>
                  ) : null,
                )}
                <div className="risk">
                  Risk review: {humanize(risk.level || risk.status || 'unknown')}
                </div>
                {Array.isArray(riskSignals) &&
                  riskSignals.map((signal: any, index: number) => (
                    <blockquote key={index}>
                      {signal.quote || signal.evidence || String(signal)}
                    </blockquote>
                  ))}
              </div>

              {companyResearch && (
                <div className="panel">
                  <span className="eyebrow">COMPANY &amp; ROLE CROSS-CHECK</span>
                  <h3>{humanize(companyResearch.status || 'not checked')}</h3>
                  <p>{companyResearch.summary}</p>
                  <p className="muted">
                    Search snippets are leads, not proof. Check linked source pages before
                    relying on a match.
                  </p>
                  {researchSources.map((source: any, index: number) => (
                    <div key={`${source.url}-${index}`}>
                      <a
                        className="source-link"
                        href={source.url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {source.title || source.host || source.url} ↗
                      </a>
                      <p className="muted">
                        Employer match: {source.employer_name_match ? 'yes' : 'no'} · Role
                        match: {source.role_title_match ? 'yes' : 'no'} · Employer domain
                        cue: {source.official_domain_match ? 'yes' : 'no'}
                      </p>
                      {source.snippet && (
                        <blockquote>
                          {source.snippet}
                          <small>{source.evidence_status || 'Search result snippet'}</small>
                        </blockquote>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="panel source-panel">
                <span className="eyebrow">ORIGINAL SOURCE</span>
                <p>{item.source?.platform || item.source?.adapter || 'Source recorded'}</p>
                {sourceUrl(item) && (
                  <a
                    href={sourceUrl(item)}
                    target="_blank"
                    rel="noreferrer"
                    className="source-link"
                  >
                    {sourceUrl(item)}
                  </a>
                )}
                {item.source_records?.length ? (
                  <>
                    <h3>Other discovered sources</h3>
                    {item.source_records.map((source, index) =>
                      source.url ? (
                        <a
                          className="source-link source-record"
                          key={`${source.url}-${index}`}
                          href={source.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {source.adapter || source.platform || 'Additional source'} ↗
                          <br />
                          {source.url}
                        </a>
                      ) : null,
                    )}
                  </>
                ) : null}
              </div>
            </aside>
          </div>
        </>
      )}
    </State>
  )
}
