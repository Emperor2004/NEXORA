import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../lib/api-client'
import type { Application, Opportunity } from '../../types'
import { emitMascotReaction } from '../components/mascotEvents'
import { OpportunityList, State, type OpportunityQuery } from '../components/opportunities'
import { StatCard } from '../components/StatCard'

export function DashboardPage({ opportunities }: { opportunities: OpportunityQuery }) {
  const queryClient = useQueryClient()
  const [liveStatus, setLiveStatus] = useState<string | null>(null)
  const applications = useQuery({
    queryKey: ['applications'],
    queryFn: () => api<{ applications: Application[] }>('/api/applications'),
  })
  const liveRefresh = useMutation({
    mutationFn: () =>
      api<{ opportunities?: Opportunity[]; search_mode?: string }>('/api/workflow/run', {
        method: 'POST',
        body: JSON.stringify({
          user_request: 'Software engineering and research internships',
          max_results: 5,
          allow_cloud_processing: false,
          candidate_profile: null,
        }),
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['opportunities'] })
      const count = res.opportunities?.length ?? 0
      setLiveStatus(
        res.search_mode === 'offline_cached'
          ? 'Live search unreachable — showing saved opportunities.'
          : `Live search updated (${count} found).`,
      )
      emitMascotReaction(
        res.search_mode === 'offline_cached'
          ? { mood: 'thinking', quip: 'Offline — showing saved leads!', durationMs: 2600 }
          : { mood: 'happy', quip: `Updated! ${count} leads found.`, jump: true, durationMs: 2600 },
      )
    },
    onError: () => {
      emitMascotReaction({ mood: 'thinking', quip: 'Refresh failed!', durationMs: 2500 })
    },
  })
  const items = opportunities.data?.opportunities || []
  const apps = applications.data?.applications || []

  return (
    <>
      <section className="hero">
        <div>
          <span className="eyebrow">YOUR SEARCH DESK</span>
          <h2>
            Good opportunities leave
            <br />a trail of evidence.
          </h2>
          <p>
            Search across public sources, review what’s verified, then track the
            applications you choose to make.
          </p>
          <Link className="button light" to="/discover">
            Describe what you’re looking for <span aria-hidden="true">→</span>
          </Link>
        </div>
        <div className="hero-mark" aria-hidden="true">
          N<span>↗</span>
        </div>
      </section>

      <div className="stats">
        <StatCard
          label="OPPORTUNITIES LOADED"
          value={opportunities.isLoading ? '—' : items.length}
          caption="Latest records from the local API"
        />
        <StatCard
          label="APPLICATIONS LOADED"
          value={applications.isLoading ? '—' : apps.length}
          caption="User managed, status by status"
        />
        <StatCard
          label="API WORKFLOW"
          value={
            opportunities.isError
              ? 'Offline'
              : opportunities.isLoading
                ? 'Checking'
                : 'Ready'
          }
          caption="Results are grounded in source evidence"
        />
      </div>

      <div className="section-heading">
        <div>
          <span className="eyebrow">RECENT FINDS</span>
          <h2>Opportunities</h2>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.875rem', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="button"
            disabled={liveRefresh.isPending}
            onClick={() => {
              setLiveStatus(null)
              liveRefresh.mutate()
            }}
          >
            {liveRefresh.isPending ? 'Searching live…' : 'Refresh live ↗'}
          </button>
          <Link to="/opportunities">View all →</Link>
        </div>
      </div>

      {liveStatus && (
        <div className="notice" role="status">
          {liveStatus}
        </div>
      )}
      {liveRefresh.error && (
        <div className="notice error">{liveRefresh.error.message}</div>
      )}

      <State
        loading={opportunities.isLoading}
        error={opportunities.error}
        empty={!opportunities.isLoading && !opportunities.error && items.length === 0}
      >
        <OpportunityList items={items.slice(0, 4)} />
      </State>
    </>
  )
}
