import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, getApiBaseUrl, setSessionToken } from '../../lib/api-client'
import type { QuotaStatus, RunReport } from '../../types'

export function SettingsPage() {
  const [token, setToken] = useState('')
  const [runIdInput, setRunIdInput] = useState('')
  const [activeRunId, setActiveRunId] = useState('')

  const quotaQuery = useQuery({
    queryKey: ['quota-status'],
    queryFn: () => api<QuotaStatus>('/api/system/quota-status').catch(() => null),
  })

  const runQuery = useQuery({
    queryKey: ['run-report', activeRunId],
    enabled: Boolean(activeRunId),
    queryFn: () => api<RunReport>(`/api/runs/${encodeURIComponent(activeRunId)}`),
    retry: false,
  })

  const quota = quotaQuery.data

  return (
    <div className="panel narrow">
      <section>
        <span className="eyebrow">CONNECTION</span>
        <h2>Local API access</h2>
        <p>
          The token stays in this browser tab’s memory and is cleared on refresh. It is
          never written to storage or sent anywhere except your configured API.
        </p>
        <label>
          API bearer token
          <input
            type="password"
            value={token}
            onChange={(event) => {
              setToken(event.target.value)
              setSessionToken(event.target.value)
            }}
            placeholder="Optional for loopback development"
            autoComplete="off"
          />
        </label>
        <p className="muted">
          API base URL: <code>{getApiBaseUrl()}</code>. Set it with{' '}
          <code>VITE_API_BASE_URL</code> before starting Vite.
        </p>
        <button
          type="button"
          className="button"
          onClick={() => {
            setToken('')
            setSessionToken('')
          }}
        >
          Clear token
        </button>
      </section>

      <section className="divider-section">
        <span className="eyebrow">QUOTA &amp; GOVERNOR</span>
        <h3>Cloud &amp; Local LLM Status</h3>
        {quotaQuery.isLoading ? (
          <p className="muted">Checking governor status…</p>
        ) : quota ? (
          <div>
            <p>
              <strong>System Status:</strong>{' '}
              <span className="tag">{quota.status}</span>
            </p>
            <p>
              <strong>Cloud LLM Enabled:</strong>{' '}
              {quota.cloud_enabled
                ? 'Yes (GEMINI_API_KEY & quota limits active)'
                : quota.gemini_key_configured && !quota.limits_configured
                  ? 'Disabled (gemini_limits.yaml has unverified null caps)'
                  : 'No (Offline / Local-only)'}
            </p>
            {quota.limits?.gemini && (
              <div className="quota-grid">
                <div className="quota-cell">
                  <span>RPM Cap</span>
                  <strong>
                    {quota.limits.gemini.rpm > 0
                      ? `${quota.limits.gemini.rpm} req/min`
                      : 'Unconfigured'}
                  </strong>
                </div>
                <div className="quota-cell">
                  <span>TPM Cap</span>
                  <strong>
                    {quota.limits.gemini.tpm > 0
                      ? `${quota.limits.gemini.tpm.toLocaleString()} tok/min`
                      : 'Unconfigured'}
                  </strong>
                </div>
                <div className="quota-cell">
                  <span>RPD Cap</span>
                  <strong>
                    {quota.limits.gemini.rpd > 0
                      ? `${quota.limits.gemini.rpd} req/day`
                      : 'Unconfigured'}
                  </strong>
                </div>
              </div>
            )}
          </div>
        ) : (
          <p className="muted">
            Could not query governor status. Ensure the backend is running in loopback
            mode or enter your bearer token above.
          </p>
        )}
      </section>

      <section className="divider-section">
        <span className="eyebrow">OBSERVABILITY</span>
        <h3>Run Report Lookup</h3>
        <form
          onSubmit={(event) => {
            event.preventDefault()
            setActiveRunId(runIdInput.trim())
          }}
        >
          <label>
            Evaluation / Workflow Run ID
            <input
              value={runIdInput}
              onChange={(event) => setRunIdInput(event.target.value)}
              placeholder="Enter run ID to inspect ledger & source stats"
            />
          </label>
          <button
            type="submit"
            className="button"
            disabled={!runIdInput.trim() || runQuery.isFetching}
          >
            {runQuery.isFetching ? 'Loading…' : 'Inspect run'}
          </button>
        </form>
        {runQuery.error && (
          <div className="notice error">{runQuery.error.message}</div>
        )}
        {runQuery.data && (
          <div className="run-metrics" style={{ marginTop: '1rem' }}>
            <div>
              <strong>{runQuery.data.status}</strong>
              <span>status</span>
            </div>
            <div>
              <strong>{runQuery.data.total_calls}</strong>
              <span>total LLM calls</span>
            </div>
            <div>
              <strong>{runQuery.data.deferred_tasks}</strong>
              <span>deferred tasks</span>
            </div>
            <div>
              <strong>{runQuery.data.source_outcomes.length}</strong>
              <span>sources tracked</span>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
