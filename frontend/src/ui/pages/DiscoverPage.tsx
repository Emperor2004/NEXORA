import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import type { UseMutationResult } from '@tanstack/react-query'
import type { Opportunity } from '../../types'
import { humanize, OpportunityList } from '../components/opportunities'

const workflowSchema = z.object({
  user_request: z
    .string()
    .min(10, 'Describe the internship you want in at least 10 characters.')
    .max(3000),
  max_results: z.number().min(1).max(10),
  allow_cloud_processing: z.boolean(),
  candidate_profile: z
    .object({
      degrees: z.array(z.string()),
      branches: z.array(z.string()),
      academic_years: z.array(z.string()),
      cgpa: z.number().nullable(),
      nationality: z.string().nullable(),
      current_location: z.string().nullable(),
      open_to_relocate: z.boolean().nullable(),
      skills: z.array(z.string()),
      target_domains: z.array(z.string()),
      preferred_locations: z.array(z.string()),
    })
    .nullable(),
})

export type WorkflowForm = z.infer<typeof workflowSchema>

export type WorkflowResult = {
  workflow_status?: string
  search_mode?: 'live' | 'offline_cached'
  opportunities?: Opportunity[]
  summary?: {
    sources_discovered?: number
    vacancy_pages_attempted?: number
    individual_opportunities_extracted?: number
    records_needing_review?: number
    failures?: number
  }
  search?: {
    queries_executed?: number
    successful_queries?: number
    empty_queries?: number
    failed_queries?: number
    total_unique_results?: number
    search_types_used?: string[]
    query_categories_used?: string[]
    source_adapters_found?: Record<string, number>
  }
  errors?: Array<{ stage?: string; error?: string }>
}

export type DiscoveryMutation = UseMutationResult<WorkflowResult, Error, WorkflowForm>

const emptyProfile = {
  degrees: [],
  branches: [],
  academic_years: [],
  cgpa: null,
  nationality: null,
  current_location: null,
  open_to_relocate: null,
  skills: [],
  target_domains: [],
  preferred_locations: [],
}

const split = (value: string) =>
  value
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)

export function DiscoverPage({ mutation }: { mutation: DiscoveryMutation }) {
  const {
    register,
    handleSubmit,
    formState: { errors },
    setValue,
  } = useForm<WorkflowForm>({
    resolver: zodResolver(workflowSchema),
    defaultValues: {
      user_request: '',
      max_results: 5,
      candidate_profile: null,
      allow_cloud_processing: false,
    },
  })
  const [withProfile, setWithProfile] = useState(false)
  const result = mutation.data

  return (
    <div className="discover-grid">
      <section className="panel">
        <span className="eyebrow">NEW SEARCH</span>
        <h2>What kind of internship are you looking for?</h2>
        <p>
          Be specific about the field, location, dates, or experience level. NEXORA
          searches public sources and keeps links to the original postings.
        </p>

        <form onSubmit={handleSubmit((data) => mutation.mutate(data))}>
          <label>
            Your search brief
            <textarea
              rows={5}
              {...register('user_request')}
              placeholder="e.g. Summer research internships in computational biology at universities or public research institutes in India"
            />
          </label>
          {errors.user_request && (
            <small className="field-error">{errors.user_request.message}</small>
          )}

          <label className="checkline">
            <input type="checkbox" {...register('allow_cloud_processing')} />
            Allow Gemini to process my search brief
          </label>
          <p className="muted">
            When enabled, the brief may be sent to Gemini for planning. Public vacancy
            page text may also be sent to Gemini for extraction. Candidate profile details
            below are used only for local eligibility and ranking; they are not included
            in LLM prompts.
          </p>

          <label>
            Maximum opportunities
            <select {...register('max_results', { valueAsNumber: true })}>
              {[3, 5, 8, 10].map((count) => (
                <option key={count} value={count}>
                  {count} results
                </option>
              ))}
            </select>
          </label>

          <label className="checkline">
            <input
              type="checkbox"
              checked={withProfile}
              onChange={(event) => {
                setWithProfile(event.target.checked)
                setValue('candidate_profile', event.target.checked ? emptyProfile : null)
              }}
            />
            Include candidate details for local eligibility assessment
          </label>

          {withProfile && (
            <div className="profile-fields">
              <label>
                Degrees, comma separated
                <input
                  onChange={(event) =>
                    setValue('candidate_profile.degrees', split(event.target.value))
                  }
                  placeholder="BSc, MSc"
                />
              </label>
              <label>
                Fields of study
                <input
                  onChange={(event) =>
                    setValue('candidate_profile.branches', split(event.target.value))
                  }
                  placeholder="Biology, Computer Science"
                />
              </label>
              <label>
                Academic year or semester
                <input
                  onChange={(event) =>
                    setValue('candidate_profile.academic_years', split(event.target.value))
                  }
                  placeholder="Final year, 7th semester, graduating 2027"
                />
              </label>
              <label>
                Skills
                <input
                  onChange={(event) =>
                    setValue('candidate_profile.skills', split(event.target.value))
                  }
                  placeholder="Python, data analysis, laboratory methods"
                />
              </label>
              <label>
                Target fields
                <input
                  onChange={(event) =>
                    setValue('candidate_profile.target_domains', split(event.target.value))
                  }
                  placeholder="Applied ML, data science"
                />
              </label>
              <label>
                Current location
                <input
                  onChange={(event) =>
                    setValue(
                      'candidate_profile.current_location',
                      event.target.value || null,
                    )
                  }
                  placeholder="Pune, India"
                />
              </label>
              <label>
                Preferred locations
                <input
                  onChange={(event) =>
                    setValue(
                      'candidate_profile.preferred_locations',
                      split(event.target.value),
                    )
                  }
                  placeholder="Bengaluru, remote"
                />
              </label>
              <label>
                CGPA (out of 10)
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="10"
                  onChange={(event) =>
                    setValue(
                      'candidate_profile.cgpa',
                      event.target.value ? Number(event.target.value) : null,
                    )
                  }
                />
              </label>
              <label className="checkline full">
                <input
                  type="checkbox"
                  onChange={(event) =>
                    setValue('candidate_profile.open_to_relocate', event.target.checked)
                  }
                />
                Open to relocation
              </label>
              <p className="muted full">
                These candidate details stay local and are not sent to Gemini or Ollama.
              </p>
            </div>
          )}

          {mutation.error && <div className="notice error">{mutation.error.message}</div>}

          <button type="submit" className="button primary" disabled={mutation.isPending}>
            {mutation.isPending ? 'Searching public sources…' : 'Run discovery →'}
          </button>
        </form>
      </section>

      <aside className="note-panel">
        <span className="eyebrow">HOW IT WORKS</span>
        <ol>
          <li>Search across source categories</li>
          <li>Retrieve public vacancy pages</li>
          <li>Extract details with source evidence</li>
          <li>Review employer signals and risk cues</li>
        </ol>
        <p>
          Discovery can take a few minutes. Search results are leads; review the original
          announcement before applying.
        </p>
      </aside>

      {result && (
        <section className="result-panel panel">
          <div className="section-heading">
            <div>
              <span className="eyebrow">
                RUN {humanize(result.workflow_status || 'completed')}
              </span>
              <h2>Discovery results</h2>
            </div>
          </div>

          {result.search && (
            <div className="run-metrics" aria-label="Discovery diagnostics">
              <div>
                <strong>{result.search.total_unique_results ?? 0}</strong>
                <span>source pages found</span>
              </div>
              <div>
                <strong>{result.summary?.vacancy_pages_attempted ?? 0}</strong>
                <span>pages checked</span>
              </div>
              <div>
                <strong>
                  {result.summary?.individual_opportunities_extracted ??
                    result.opportunities?.length ??
                    0}
                </strong>
                <span>vacancies extracted</span>
              </div>
              <div>
                <strong>{result.search.failed_queries ?? 0}</strong>
                <span>searches failed</span>
              </div>
            </div>
          )}

          {result.search_mode === 'offline_cached' && (
            <div className="notice" role="status">
              Live web search was unreachable (offline or provider limit). Showing
              matching saved opportunities from your local library instead.
            </div>
          )}

          {result.search && (
            <p className="muted search-coverage">
              Live search · types:{' '}
              {(result.search.search_types_used || []).join(', ') || 'text'} · query
              categories:{' '}
              {(result.search.query_categories_used || []).join(', ') || 'general web'} ·
              result sources:{' '}
              {Object.entries(result.search.source_adapters_found || {})
                .map(([source, count]) => `${source} (${count})`)
                .join(', ') || 'none'}
            </p>
          )}

          <p>
            {result.opportunities?.length || 0} opportunity records returned. Review
            evidence and verification details on each record.
          </p>

          {result.opportunities?.length ? (
            <OpportunityList items={result.opportunities} />
          ) : (
            <div className="state">
              <strong>
                {result.search?.total_unique_results
                  ? 'Listings were found, but none passed vacancy extraction.'
                  : 'No source pages were found.'}
              </strong>
              <p>
                {result.summary?.failures
                  ? `${result.summary.failures} retrieval or extraction issues need review. Try a broader search or retry later.`
                  : 'Try broader role or location terms, then run discovery again.'}
              </p>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
