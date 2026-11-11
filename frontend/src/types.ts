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
