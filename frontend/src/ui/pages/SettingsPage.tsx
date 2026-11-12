import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, getApiBaseUrl, setSessionToken } from '../../lib/api-client'
import type { QuotaStatus } from '../../types'

export function SettingsPage() {
  const [token, setToken] = useState('')
  const quotaQuery = useQuery({
    queryKey: ['quota-status'],
    queryFn: () => api<QuotaStatus>('/api/system/quota-status').catch(() => null),
  })

  const quota = quotaQuery.data

  return <section className="panel narrow">
    <span className="eyebrow">CONNECTION</span>
    <h2>Local API access</h2>
    <p>The token stays in this browser tab’s memory and is cleared on refresh. It is never written to storage or sent anywhere except your configured API.</p>
    <label>API bearer token
      <input type="password" value={token} onChange={(event) => { setToken(event.target.value); setSessionToken(event.target.value) }} placeholder="Optional for loopback development" autoComplete="off" />
    </label>
    <p className="muted">API base URL: {getApiBaseUrl()}. Set it with <code>VITE_API_BASE_URL</code> before starting Vite.</p>
    <button className="button" onClick={() => { setToken(''); setSessionToken('') }}>Clear token</button>

    <div style={{ marginTop: '2rem', borderTop: '1px solid var(--border, #eee)', paddingTop: '1.5rem' }}>
      <span className="eyebrow">QUOTA & GOVERNOR</span>
      <h3>Cloud & Local LLM Status</h3>
      {quotaQuery.isLoading ? <p className="muted">Checking governor status…</p> : quota ? (
        <div>
          <p><strong>System Status:</strong> <span style={{ color: 'green' }}>{quota.status}</span></p>
          <p><strong>Cloud LLM Enabled:</strong> {quota.cloud_enabled ? 'Yes (GEMINI_API_KEY detected)' : 'No (Offline / Local-only)'}</p>
          {quota.limits?.gemini && (
            <div style={{ fontSize: '0.9rem', color: '#555' }}>
              <p>Governor Caps (Gemini):</p>
              <ul>
                <li>RPM: {quota.limits.gemini.rpm} req/min</li>
                <li>TPM: {quota.limits.gemini.tpm.toLocaleString()} tokens/min</li>
                <li>RPD: {quota.limits.gemini.rpd} req/day</li>
              </ul>
            </div>
          )}
        </div>
      ) : (
        <p className="muted">Could not query governor status. Backend running in loopback mode.</p>
      )}
    </div>
  </section>
}

