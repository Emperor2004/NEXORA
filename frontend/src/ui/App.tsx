import { Route, Routes } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api-client'
import { Layout } from './components/Layout'
import { emitMascotReaction } from './components/mascotEvents'
import { useOpportunities } from './components/opportunities'
import { ApplicationsPage } from './pages/ApplicationsPage'
import { ApplicationPreparationPage } from './pages/ApplicationPreparationPage'
import { DashboardPage } from './pages/DashboardPage'
import { DiscoverPage, type WorkflowForm, type WorkflowResult } from './pages/DiscoverPage'
import { OpportunityDetailPage, OpportunitiesPage } from './pages/OpportunitiesPage'
import { SettingsPage } from './pages/SettingsPage'
import type { ApplicationNotification } from '../types'

export default function App() {
  const queryClient = useQueryClient()
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api<{ status: string }>('/health'),
    refetchInterval: 30_000,
  })
  const opportunities = useOpportunities()
  const notifications = useQuery({
    queryKey: ['notifications'],
    queryFn: () =>
      api<{ notifications: ApplicationNotification[]; unread_count: number }>(
        '/api/notifications?limit=20&unread_only=true',
      ),
    refetchInterval: 15_000,
  })
  const markNotificationRead = useMutation({
    mutationFn: (id: string) =>
      api<ApplicationNotification>(`/api/notifications/${encodeURIComponent(id)}/read`, {
        method: 'PATCH',
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  })
  const discovery = useMutation({
    mutationFn: (body: WorkflowForm) => {
      emitMascotReaction({
        mood: 'thinking',
        quip: 'Searching public sources…',
        jump: true,
        durationMs: 3000,
      })
      return api<WorkflowResult>('/api/workflow/run', {
        method: 'POST',
        body: JSON.stringify(body),
      })
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries()
      const count = res.opportunities?.length ?? 0
      emitMascotReaction(
        res.search_mode === 'offline_cached'
          ? { mood: 'thinking', quip: 'Offline — showing saved leads!', durationMs: 2800 }
          : { mood: 'happy', quip: `Found ${count} opportunity lead${count === 1 ? '' : 's'}!`, jump: true, durationMs: 2800 },
      )
    },
    onError: () => {
      emitMascotReaction({
        mood: 'thinking',
        quip: 'Search hit a snag — check details.',
        durationMs: 2800,
      })
    },
  })
  const newestSubmission = notifications.data?.notifications.find(
    (item) => item.kind === 'application_submitted',
  )

  const mascotMood = discovery.isPending
    ? 'thinking'
    : discovery.isSuccess
      ? 'happy'
      : 'idle'

  return (
    <Layout
      apiConnected={health.isSuccess}
      mascotMood={mascotMood}
      newestSubmission={newestSubmission}
      onDismissNotification={(id) => markNotificationRead.mutate(id)}
    >
      <Routes>
        <Route path="/" element={<DashboardPage opportunities={opportunities} />} />
        <Route path="/discover" element={<DiscoverPage mutation={discovery} />} />
        <Route path="/opportunities" element={<OpportunitiesPage />} />
        <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
        <Route path="/applications" element={<ApplicationsPage />} />
        <Route path="/applications/:id/prepare" element={<ApplicationPreparationPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<div className="state">Page not found.</div>} />
      </Routes>
    </Layout>
  )
}
