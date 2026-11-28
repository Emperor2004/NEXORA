import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api-client'
import type { Application } from '../../types'
import { OpportunityList, State, type OpportunityQuery } from '../components/opportunities'
import { StatCard } from '../components/StatCard'
import { NexoraMascot } from '../components/NexoraMascot'

export function DashboardPage({ opportunities }: { opportunities: OpportunityQuery }) {
  const applications = useQuery({
    queryKey: ['applications'],
    queryFn: () => api<{ applications: Application[] }>('/api/applications'),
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
        <div className="hero-mascot" aria-hidden="true">
          <NexoraMascot size="lg" mood="waving" />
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
        <Link to="/opportunities">View all →</Link>
      </div>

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
