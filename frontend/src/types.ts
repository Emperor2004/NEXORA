export type Opportunity = {
  opportunity_id: string
  verification_status?: string
  extraction?: Record<string, any>
  source?: Record<string, any>
  source_records?: Array<Record<string, any>>
  verification?: Record<string, any>
  fraud_risk?: Record<string, any>
  eligibility?: Record<string, any>
  ranking?: Record<string, any>
  source_tier?: string
}

export type RunReport = {
  run_id: string
  status: string
  calls_by_provider?: Record<string, number>
  tokens_by_provider?: Record<string, number>
  calls_by_tier?: Record<string, number>
  tokens_by_tier?: Record<string, number>
  cache_hits?: number
  deferred_tasks: number
  total_calls: number
  source_outcomes: Array<{
    source: string
    queries?: number
    valid_vacancies?: number
    failures?: number
    yield?: number
    rounds?: number
    last_error?: string
  }>
  details?: Record<string, unknown> | null
}

export type QuotaStatus = {
  status: string
  cloud_enabled: boolean
  gemini_key_configured?: boolean
  limits_configured?: boolean
  models?: Record<string, { rpm: number; tpm: number; rpd: number }>
  limits: {
    gemini: { rpm: number; tpm: number; rpd: number }
  }
}

export type Application = {
  id: string
  opportunity_id: string
  opportunity_title?: string
  opportunity_organization?: string
  status: string
  updated_at?: string
  notes: string
  created_at: string
  history?: Array<{ new_status: string; note: string; changed_at: string }>
}

export type CandidateFact = {
  fact_key: string
  value: unknown
  verification_status: 'user_confirmed' | 'unverified'
  source_label: string
  evidence_quote: string
  updated_at: string
}

export type ApplicationNotification = {
  id: string
  application_id: string
  kind: string
  title: string
  message: string
  created_at: string
  read_at: string | null
}

export type ApplicationPreparation = {
  id: string
  application_id: string
  revision: number
  payload_digest: string
  documents: {
    resume: { format: string; content: string }
    cover_letter: { format: string; content: string }
    answers: Array<{ question: string; answer: string | null; status: string }>
    opportunity: { title: string; organization: string; source_url: string }
  }
  form_mapping: { fields: Array<Record<string, unknown>>; mappings: Array<Record<string, unknown>> }
  created_at: string
}
