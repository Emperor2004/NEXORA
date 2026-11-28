import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../lib/api-client'
import type { Application, ApplicationPreparation, Opportunity } from '../../types'
import { humanize } from '../components/opportunities'

type TrackedApplication = {
  application: Application
  preparation: ApplicationPreparation | null
  submission_attempts: Array<Record<string, any>>
}

export function ApplicationPreparationPage() {
  const { id = '' } = useParams()
  const queryClient = useQueryClient()
  const [applicationUrl, setApplicationUrl] = useState('')
  const [adapterName, setAdapterName] = useState('playwright_page')
  const [formPreview, setFormPreview] = useState<{
    fields: Array<Record<string, any>>
    mappings: Array<Record<string, any>>
  } | null>(null)

  const tracked = useQuery({
    queryKey: ['application-preparation', id],
    queryFn: () =>
      api<TrackedApplication>(`/api/applications/${encodeURIComponent(id)}/preparation`),
  })
  const application = tracked.data?.application
  const opportunity = useQuery({
    queryKey: ['opportunity', application?.opportunity_id],
    enabled: Boolean(application?.opportunity_id),
    queryFn: () =>
      api<Opportunity>(
        `/api/opportunities/${encodeURIComponent(application!.opportunity_id)}`,
      ),
  })

  const selectedUrl = useMemo(
    () =>
      applicationUrl ||
      opportunity.data?.extraction?.application_url ||
      opportunity.data?.source?.url ||
      '',
    [applicationUrl, opportunity.data],
  )

  const prepare = useMutation({
    mutationFn: () =>
      api<ApplicationPreparation>('/api/applications/prepare', {
        method: 'POST',
        body: JSON.stringify({
          application_id: id,
          application_questions: formPreview?.fields || [],
        }),
      }),
    onSuccess: (record) =>
      queryClient.setQueryData(
        ['application-preparation', id],
        (current: TrackedApplication | undefined) => ({
          application: { ...(current?.application || application!), status: 'prepared' },
          preparation: record,
          submission_attempts: current?.submission_attempts || [],
        }),
      ),
  })

  const inspect = useMutation({
    mutationFn: () =>
      api<{
        fields: Array<Record<string, any>>
        mappings: Array<Record<string, any>>
      }>(`/api/applications/${encodeURIComponent(id)}/form-preview`, {
        method: 'POST',
        body: JSON.stringify({ adapter_name: adapterName, application_url: selectedUrl }),
      }),
    onSuccess: setFormPreview,
  })

  const approve = useMutation({
    mutationFn: (preparation: ApplicationPreparation) =>
      api(`/api/applications/${encodeURIComponent(id)}/approve`, {
        method: 'POST',
        body: JSON.stringify({
          preparation_id: preparation.id,
          payload_digest: preparation.payload_digest,
          explicit_confirmation: true,
        }),
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ['application-preparation', id] }),
  })

  const requestApproval = useMutation({
    mutationFn: (preparation: ApplicationPreparation) =>
      api(`/api/applications/${encodeURIComponent(id)}/request-approval`, {
        method: 'POST',
        body: JSON.stringify({
          preparation_id: preparation.id,
          payload_digest: preparation.payload_digest,
          explicit_confirmation: true,
        }),
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ['application-preparation', id] }),
  })

  const submit = useMutation({
    mutationFn: (preparation: ApplicationPreparation) =>
      api(`/api/applications/${encodeURIComponent(id)}/submit`, {
        method: 'POST',
        body: JSON.stringify({
          preparation_id: preparation.id,
          adapter_name: adapterName,
          application_url: selectedUrl,
          final_confirmation: true,
        }),
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ['application-preparation', id] }),
  })

  const prep = tracked.data?.preparation

  return (
    <section>
      <Link className="back" to="/applications">
        ← Applications
      </Link>
      <div className="section-heading" style={{ marginTop: '0.75rem' }}>
        <div>
          <span className="eyebrow">APPLICATION PREPARATION</span>
          <h2>{application?.opportunity_title || 'Review application'}</h2>
          <p className="muted">
            {application?.opportunity_organization || 'Opportunity details'}
          </p>
        </div>
        {application && <span className="tag">{humanize(application.status)}</span>}
      </div>

      {tracked.isLoading && <div className="state">Loading application…</div>}
      {tracked.isError && <div className="notice error">{tracked.error.message}</div>}

      {application && (
        <>
          <section className="panel">
            <span className="eyebrow">PORTAL PREVIEW</span>
            <h3>Inspect an application form</h3>
            <p>
              This uses only an explicitly configured adapter and allowed portal. Login,
              CAPTCHA, or access restrictions stop automation. NEXORA does not store
              portal passwords.
            </p>
            <label>
              Application URL
              <input
                value={applicationUrl || selectedUrl}
                onChange={(event) => setApplicationUrl(event.target.value)}
                type="url"
                placeholder="https://…"
              />
            </label>
            <label>
              Configured adapter name
              <input
                value={adapterName}
                onChange={(event) => setAdapterName(event.target.value)}
              />
            </label>
            <button
              type="button"
              className="button"
              onClick={() => inspect.mutate()}
              disabled={!selectedUrl || inspect.isPending}
            >
              Inspect permitted form
            </button>
            {inspect.error && <p className="field-error">{inspect.error.message}</p>}
            {formPreview && (
              <div className="detail-grid">
                <div>
                  <h4>Form fields</h4>
                  {formPreview.fields.map((field) => (
                    <p key={field.field_id}>
                      {field.label}
                      {field.required ? ' · required' : ''}
                      {field.legal_declaration ? ' · requires your decision' : ''}
                    </p>
                  ))}
                </div>
                <div>
                  <h4>Proposed mappings</h4>
                  {formPreview.mappings.map((mapping) => (
                    <p key={mapping.field_id}>
                      {mapping.field_id}:{' '}
                      {mapping.candidate_fact_key || 'No automatic match'}
                      {mapping.legal_declaration ? ' · never auto-agreed' : ''}
                    </p>
                  ))}
                </div>
              </div>
            )}
          </section>

          {!prep && (
            <section className="panel">
              <span className="eyebrow">PREPARE</span>
              <h3>Generate reviewable materials</h3>
              <p>
                Materials are composed only from candidate facts explicitly confirmed in
                Applications and details already recorded from the opportunity source.
              </p>
              <button
                type="button"
                className="button primary"
                onClick={() => prepare.mutate()}
                disabled={prepare.isPending}
              >
                Prepare resume, letter, and answers
              </button>
              {prepare.error && <p className="field-error">{prepare.error.message}</p>}
            </section>
          )}

          {prep && (
            <>
              <section className="panel">
                <span className="eyebrow">
                  DOCUMENT PREVIEW · REVISION {prep.revision}
                </span>
                <h3>Tailored resume</h3>
                <pre className="document-preview">{prep.documents.resume.content}</pre>
                <h3>Cover letter</h3>
                <pre className="document-preview">
                  {prep.documents.cover_letter.content}
                </pre>
                <h3>Application answers</h3>
                {prep.documents.answers.map((answer, index) => (
                  <blockquote key={`${answer.question}-${index}`}>
                    <strong>{answer.question || 'Question'}</strong>
                    <p>{answer.answer || 'Needs your input; no confirmed fact matched.'}</p>
                    <small>{humanize(answer.status)}</small>
                  </blockquote>
                ))}
              </section>

              <section className="panel">
                <span className="eyebrow">FORM PREVIEW</span>
                <h3>Field mapping review</h3>
                {(prep.form_mapping.mappings || []).map((mapping: any) => (
                  <div className="app-row" key={mapping.field_id}>
                    <strong>{mapping.field_id}</strong>
                    <span>{mapping.candidate_fact_key || 'Unmapped — enter yourself'}</span>
                    <span>
                      {mapping.legal_declaration
                        ? 'Your decision required'
                        : mapping.value == null
                          ? 'No value'
                          : String(mapping.value)}
                    </span>
                  </div>
                ))}
                <p className="muted">
                  Approval is bound to this exact revision. Any changed material requires
                  a new approval.
                </p>

                {(application.status === 'prepared' ||
                  application.status === 'submission_failed') && (
                  <>
                    <label className="checkline">
                      <input type="checkbox" id="queue-confirmation" />
                      I reviewed this revision and want it placed in my approval queue.
                    </label>
                    <button
                      type="button"
                      className="button"
                      onClick={() => {
                        const check =
                          document.querySelector<HTMLInputElement>('#queue-confirmation')
                        if (check?.checked) requestApproval.mutate(prep)
                      }}
                      disabled={requestApproval.isPending}
                    >
                      Request approval
                    </button>
                  </>
                )}

                {application.status === 'awaiting_approval' && (
                  <>
                    <label className="checkline">
                      <input type="checkbox" id="approval-confirmation" />
                      I approve this specific application and revision for submission.
                    </label>
                    <button
                      type="button"
                      className="button primary"
                      onClick={() => {
                        const check = document.querySelector<HTMLInputElement>(
                          '#approval-confirmation',
                        )
                        if (check?.checked) approve.mutate(prep)
                      }}
                      disabled={approve.isPending}
                    >
                      Approve this application
                    </button>
                  </>
                )}

                {requestApproval.error && (
                  <p className="field-error">{requestApproval.error.message}</p>
                )}
                {approve.error && <p className="field-error">{approve.error.message}</p>}

                {application.status === 'approved' && (
                  <button
                    type="button"
                    className="button primary"
                    onClick={() => {
                      if (window.confirm(`Submit this application to ${selectedUrl}?`)) {
                        submit.mutate(prep)
                      }
                    }}
                    disabled={submit.isPending}
                  >
                    Confirm and submit
                  </button>
                )}
                {submit.error && <p className="field-error">{submit.error.message}</p>}
              </section>

              <section className="panel">
                <span className="eyebrow">SUBMISSION HISTORY</span>
                <h3>Status: {humanize(application.status)}</h3>
                {(tracked.data?.submission_attempts || []).map((attempt) => (
                  <div className="app-row" key={attempt.id}>
                    <span>{humanize(attempt.status)}</span>
                    <span>{attempt.application_url}</span>
                    <span>{attempt.completed_at || attempt.started_at}</span>
                    {attempt.failure_reason && (
                      <span>{humanize(attempt.failure_reason)}</span>
                    )}
                    {attempt.evidence?.confirmation_reference && (
                      <span>Reference: {attempt.evidence.confirmation_reference}</span>
                    )}
                    {attempt.evidence?.confirmation_text && (
                      <blockquote>{attempt.evidence.confirmation_text}</blockquote>
                    )}
                  </div>
                ))}
                {application.status === 'confirmation_unavailable' && (
                  <p className="notice">
                    The portal did not provide reliable confirmation. Check the portal
                    before retrying to avoid duplicate applications.
                  </p>
                )}
              </section>
            </>
          )}
        </>
      )}
    </section>
  )
}
