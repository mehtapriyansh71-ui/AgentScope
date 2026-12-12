import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, CheckCircle2, ClipboardCheck, RefreshCw, XCircle } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { ErrorState, LoadingState } from '../components/common/StateBlocks'
import { TraceTimeline } from '../components/traces/TraceTimeline'
import { api } from '../services/api'
import { formatDateTime, formatDuration, formatTokens } from '../utils/formatters'

export function RunDetailsPage() {
  const { runId } = useParams()
  const [run, setRun] = useState(null)
  const [steps, setSteps] = useState([])
  const [evaluations, setEvaluations] = useState([])
  const [testCases, setTestCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [attachCaseId, setAttachCaseId] = useState('')
  const [evalBusy, setEvalBusy] = useState(false)
  const [evalError, setEvalError] = useState(null)

  // Manual review form
  const [manualScores, setManualScores] = useState({
    correctness_score: 80,
    relevance_score: 80,
    task_completion_score: 100,
    tool_usage_score: '',
    response_quality_score: 80,
    pass_threshold: 70,
    explanation: 'Reviewed manually against task expectations.',
  })

  const fetchAll = useCallback(async () => {
    const [r, s, evs, tcs] = await Promise.all([
      api.getRun(runId),
      api.getRunSteps(runId),
      api.getRunEvaluation(runId),
      api.listTestCases({ active_only: true }),
    ])
    return { r, s: s || [], evs: evs || [], tcs: tcs || [] }
  }, [runId])

  const loadAll = useCallback(async () => {
    setError(null)
    try {
      const res = await fetchAll()
      setRun(res.r)
      setSteps(res.s)
      setEvaluations(res.evs)
      setTestCases(res.tcs)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchAll])

  useEffect(() => {
    let active = true
    fetchAll()
      .then((res) => {
        if (active) {
          setRun(res.r)
          setSteps(res.s)
          setEvaluations(res.evs)
          setTestCases(res.tcs)
          setError(null)
        }
      })
      .catch((err) => {
        if (active) setError(err.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [fetchAll])

  // Poll if run is active
  useEffect(() => {
    if (!run || !['QUEUED', 'RUNNING'].includes(run.status)) return undefined
    const t = setInterval(loadAll, 1500)
    return () => clearInterval(t)
  }, [run, loadAll])

  const handleEvaluateWithCase = async () => {
    if (!attachCaseId) return
    setEvalBusy(true)
    setEvalError(null)
    try {
      await api.evaluateRun(runId, { test_case_id: Number(attachCaseId) })
      await loadAll()
    } catch (err) {
      setEvalError(err.message)
    } finally {
      setEvalBusy(false)
    }
  }

  const handleManualSubmit = async (e) => {
    e.preventDefault()
    setEvalBusy(true)
    setEvalError(null)
    try {
      await api.submitManualEvaluation(runId, {
        correctness_score: Number(manualScores.correctness_score),
        relevance_score: Number(manualScores.relevance_score),
        task_completion_score: Number(manualScores.task_completion_score),
        tool_usage_score:
          manualScores.tool_usage_score === '' ? null : Number(manualScores.tool_usage_score),
        response_quality_score: Number(manualScores.response_quality_score),
        pass_threshold: Number(manualScores.pass_threshold),
        explanation: manualScores.explanation,
      })
      await loadAll()
    } catch (err) {
      setEvalError(err.message)
    } finally {
      setEvalBusy(false)
    }
  }

  const latestEval = evaluations[0] || run?.latest_evaluation || null

  return (
    <AppShell
      title={run ? `Run ${run.run_id}` : 'Run Details'}
      subtitle={run ? `${run.agent_name} • ${run.mode_snapshot} mode` : 'Execution trace & evaluation'}
      actions={
        <>
          <Link to="/runs" className="btn btn-ghost">
            <ArrowLeft size={15} aria-hidden="true" />
            Run Monitor
          </Link>
          <button type="button" className="btn btn-ghost" onClick={loadAll}>
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        </>
      }
    >
      {loading ? (
        <LoadingState message="Loading run trace and evaluation..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadAll} />
      ) : run ? (
        <>
          <div className="grid grid-4">
            <div className="stat-card">
              <div className="stat-label">Status &amp; Mode</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Badge status={run.status} />
                <Badge status={run.mode_snapshot} />
              </div>
              <div className="stat-hint">
                {run.mode_snapshot === 'DEMO'
                  ? 'Local Demo Adapter'
                  : `${run.provider_snapshot} / ${run.model_snapshot || '—'}`}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Duration</div>
              <div className="stat-value">{formatDuration(run.duration_ms)}</div>
              <div className="stat-hint">Started: {formatDateTime(run.started_at)}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Reported Token Usage</div>
              <div className="stat-value" style={{ fontSize: 18 }}>
                {formatTokens(run.input_tokens, run.output_tokens)}
              </div>
              <div className="stat-hint">Provider-reported counts only</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Evaluation Score</div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                {latestEval?.overall_score !== null && latestEval?.overall_score !== undefined ? (
                  <>
                    <span className="stat-value accent-gold">{latestEval.overall_score}</span>
                    <Badge status={latestEval.passed ? 'PASS' : 'FAIL'} />
                  </>
                ) : (
                  <Badge status={latestEval?.status || 'NEEDS_REVIEW'} />
                )}
              </div>
              <div className="stat-hint">
                {latestEval?.profile_version_snapshot || 'Standard Agent Quality v1'}
              </div>
            </div>
          </div>

          {run.comparison_id ? (
            <div className="alert alert-info">
              <span>
                Part of comparison group <strong className="mono">{run.comparison_id}</strong> —{' '}
                <Link to={`/compare?id=${run.comparison_id}`} style={{ color: 'var(--color-gold)', textDecoration: 'underline' }}>
                  View side-by-side comparison
                </Link>
              </span>
            </div>
          ) : null}

          {run.error_message ? (
            <div className="alert alert-error" role="alert">
              <span>
                <strong>Execution Error ({run.error_code || 'FAILED'}):</strong> {run.error_message}
              </span>
            </div>
          ) : null}

          <div className="grid grid-2">
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Task Input</h2>
                  {run.evaluation_test_case_name ? (
                    <p className="card-desc">Test Case: {run.evaluation_test_case_name}</p>
                  ) : null}
                </div>
              </div>
              <div style={{ whiteSpace: 'pre-wrap', fontSize: 13.5 }}>{run.task_input}</div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Final Output</h2>
                  <p className="card-desc">Completed: {formatDateTime(run.completed_at)}</p>
                </div>
              </div>
              {run.final_output ? (
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 13.5 }}>{run.final_output}</div>
              ) : (
                <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                  No final output was produced.
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Evaluation Breakdown</h2>
                <p className="card-desc">
                  {latestEval?.profile_version_snapshot || 'Standard Agent Quality v1'} • Evaluator:{' '}
                  {latestEval?.evaluator_type || 'RULE_BASED'}
                </p>
              </div>
              {latestEval ? <Badge status={latestEval.status} /> : null}
            </div>

            {evalError ? (
              <div className="alert alert-error" style={{ marginBottom: 14 }}>
                <span>{evalError}</span>
              </div>
            ) : null}

            {latestEval ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <p style={{ margin: 0, fontSize: 13, color: 'var(--color-muted)' }}>{latestEval.explanation}</p>

                {latestEval.applicable_criteria_json?.length > 0 ? (
                  <div className="grid grid-3">
                    {latestEval.applicable_criteria_json.map((c) => (
                      <div
                        key={c.key}
                        style={{
                          padding: 12,
                          borderRadius: 'var(--radius-md)',
                          backgroundColor: 'var(--color-charcoal)',
                          border: '1px solid var(--color-border)',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontWeight: 600, fontSize: 13 }}>{c.name}</span>
                          <span style={{ fontWeight: 700, color: c.applicable ? 'var(--color-gold)' : 'var(--color-muted)' }}>
                            {c.applicable ? `${c.score}/100` : 'N/A'}
                          </span>
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--color-muted)', marginTop: 4 }}>
                          Base weight: {c.weight}%
                          {c.applicable ? ` • Effective: ${c.effective_weight_pct}%` : ' • Excluded from denominator'}
                          {c.heuristic ? ' • Heuristic' : ''}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : null}

                {(latestEval.matched_facts_json?.length > 0 ||
                  latestEval.missing_facts_json?.length > 0 ||
                  latestEval.contradicted_facts_json?.length > 0) ? (
                  <div className="grid grid-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
                    <div
                      style={{
                        padding: 12,
                        borderRadius: 'var(--radius-md)',
                        backgroundColor: 'var(--color-charcoal)',
                        border: '1px solid var(--color-border)',
                      }}
                    >
                      <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-success)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
                        <CheckCircle2 size={14} aria-hidden="true" />
                        Matched Expected Facts ({latestEval.matched_facts_json.length})
                      </div>
                      {latestEval.matched_facts_json.length === 0 ? (
                        <div style={{ fontSize: 12.5, color: 'var(--color-muted)' }}>None matched</div>
                      ) : (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                          {latestEval.matched_facts_json.map((f) => (
                            <span key={f} className="badge badge-success">
                              {f}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div
                      style={{
                        padding: 12,
                        borderRadius: 'var(--radius-md)',
                        backgroundColor: 'var(--color-charcoal)',
                        border: '1px solid var(--color-border)',
                      }}
                    >
                      <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-error)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
                        <XCircle size={14} aria-hidden="true" />
                        Missing Expected Facts ({latestEval.missing_facts_json.length})
                      </div>
                      {latestEval.missing_facts_json.length === 0 ? (
                        <div style={{ fontSize: 12.5, color: 'var(--color-muted)' }}>No missing facts</div>
                      ) : (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                          {latestEval.missing_facts_json.map((f) => (
                            <span key={f} className="badge badge-error">
                              {f}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    {latestEval.contradicted_facts_json?.length > 0 ? (
                      <div
                        style={{
                          padding: 12,
                          borderRadius: 'var(--radius-md)',
                          backgroundColor: 'rgba(217, 128, 128, 0.08)',
                          border: '1px solid rgba(217, 128, 128, 0.45)',
                        }}
                      >
                        <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-error)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
                          <XCircle size={14} aria-hidden="true" />
                          Contradicted Facts ({latestEval.contradicted_facts_json.length})
                        </div>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                          {latestEval.contradicted_facts_json.map((f) => (
                            <span key={f} className="badge badge-error">
                              {f}
                            </span>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {evaluations.length > 1 ? (
                  <div style={{ fontSize: 12, color: 'var(--color-muted)' }}>
                    Evaluation history: {evaluations.length} versions preserved (showing latest).
                  </div>
                ) : null}
              </div>
            ) : null}

            {run.status === 'SUCCESS' ? (
              <div
                style={{
                  marginTop: 18,
                  paddingTop: 16,
                  borderTop: '1px solid var(--color-border)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 14,
                }}
              >
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
                  <select
                    className="form-select"
                    style={{ maxWidth: 340 }}
                    aria-label="Evaluate against a test case"
                    value={attachCaseId}
                    onChange={(e) => setAttachCaseId(e.target.value)}
                  >
                    <option value="">Select a test case to evaluate this output...</option>
                    {testCases.map((tc) => (
                      <option key={tc.id} value={tc.id}>
                        {tc.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={!attachCaseId || evalBusy}
                    onClick={handleEvaluateWithCase}
                  >
                    <ClipboardCheck size={14} aria-hidden="true" />
                    Evaluate Against Test Case
                  </button>
                </div>

                {latestEval?.status === 'NEEDS_REVIEW' ? (
                  <form
                    onSubmit={handleManualSubmit}
                    style={{
                      padding: 14,
                      borderRadius: 'var(--radius-md)',
                      backgroundColor: 'var(--color-surface-subtle)',
                      border: '1px solid var(--color-border)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 12,
                    }}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13.5 }}>Submit Manual Rubric Review (Human Evaluator)</div>
                    <div className="grid grid-3">
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-corr">Correctness (40%)</label>
                        <input
                          id="m-corr"
                          type="number"
                          min={0}
                          max={100}
                          className="form-input"
                          value={manualScores.correctness_score}
                          onChange={(e) => setManualScores((p) => ({ ...p, correctness_score: e.target.value }))}
                        />
                      </div>
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-rel">Relevance (20%)</label>
                        <input
                          id="m-rel"
                          type="number"
                          min={0}
                          max={100}
                          className="form-input"
                          value={manualScores.relevance_score}
                          onChange={(e) => setManualScores((p) => ({ ...p, relevance_score: e.target.value }))}
                        />
                      </div>
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-comp">Task Completion (20%)</label>
                        <input
                          id="m-comp"
                          type="number"
                          min={0}
                          max={100}
                          className="form-input"
                          value={manualScores.task_completion_score}
                          onChange={(e) => setManualScores((p) => ({ ...p, task_completion_score: e.target.value }))}
                        />
                      </div>
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-tool">Tool Usage (10% — blank for N/A)</label>
                        <input
                          id="m-tool"
                          type="number"
                          min={0}
                          max={100}
                          placeholder="N/A"
                          className="form-input"
                          value={manualScores.tool_usage_score}
                          onChange={(e) => setManualScores((p) => ({ ...p, tool_usage_score: e.target.value }))}
                        />
                      </div>
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-qual">Response Quality (10%)</label>
                        <input
                          id="m-qual"
                          type="number"
                          min={0}
                          max={100}
                          className="form-input"
                          value={manualScores.response_quality_score}
                          onChange={(e) => setManualScores((p) => ({ ...p, response_quality_score: e.target.value }))}
                        />
                      </div>
                      <div className="form-group">
                        <label className="form-label" htmlFor="m-notes">Notes</label>
                        <input
                          id="m-notes"
                          className="form-input"
                          value={manualScores.explanation}
                          onChange={(e) => setManualScores((p) => ({ ...p, explanation: e.target.value }))}
                        />
                      </div>
                    </div>
                    <div>
                      <button type="submit" className="btn btn-primary btn-sm" disabled={evalBusy}>
                        Save Manual Review
                      </button>
                    </div>
                  </form>
                ) : null}
              </div>
            ) : null}
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Execution Events &amp; Spans</h2>
                <p className="card-desc">
                  Ordered events captured by the monitoring service, paired by span_id where applicable ({steps.length} events)
                </p>
              </div>
            </div>
            <TraceTimeline steps={steps} />
          </div>
        </>
      ) : null}
    </AppShell>
  )
}
