import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { GitCompare, Play } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'
import { formatDateTime, formatDuration, formatTokens, truncateText } from '../utils/formatters'

const TERMINAL_STATUSES = new Set(['SUCCESS', 'FAILED', 'CANCELLED'])

export function CompareAgentsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const initialCompId = searchParams.get('id') || ''

  const [agents, setAgents] = useState([])
  const [testCases, setTestCases] = useState([])
  const [recentComparisons, setRecentComparisons] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [selectedIds, setSelectedIds] = useState([])
  const [testCaseId, setTestCaseId] = useState('')
  const [taskInput, setTaskInput] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState(null)

  const [comparison, setComparison] = useState(null)

  const fetchBase = useCallback(async () => {
    const [aList, tcList, compList, fetchedComp] = await Promise.all([
      api.listAgents(),
      api.listTestCases({ active_only: true }),
      api.listComparisons(),
      initialCompId ? api.getComparison(initialCompId) : Promise.resolve(null),
    ])
    return {
      active: (aList || []).filter((a) => a.is_active && !a.is_archived),
      tcList: tcList || [],
      compList: compList || [],
      fetchedComp,
    }
  }, [initialCompId])

  const applyBase = useCallback((res) => {
    setAgents(res.active)
    setTestCases(res.tcList)
    setRecentComparisons(res.compList)
    setSelectedIds((prev) => (prev.length > 0 || res.active.length < 2 ? prev : res.active.slice(0, 3).map((a) => a.id)))
    if (res.tcList[0]) {
      setTestCaseId((prev) => {
        if (prev) return prev
        setTaskInput((t) => t || res.tcList[0].task_input)
        return String(res.tcList[0].id)
      })
    }
    if (res.fetchedComp) {
      setComparison(res.fetchedComp)
    }
  }, [])

  const loadBase = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchBase()
      applyBase(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchBase, applyBase])

  useEffect(() => {
    let active = true
    fetchBase()
      .then((res) => {
        if (active) {
          applyBase(res)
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
  }, [fetchBase, applyBase])

  useEffect(() => {
    if (!comparison) return undefined
    const pending = (comparison.runs || []).some((r) => !TERMINAL_STATUSES.has(r.status))
    if (!pending) return undefined
    const timer = setInterval(async () => {
      try {
        const updated = await api.getComparison(comparison.comparison_id)
        setComparison(updated)
      } catch {
        // Ignore transient poll error
      }
    }, 1200)
    return () => clearInterval(timer)
  }, [comparison])

  const toggleAgent = (id) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 5) {
        setFormError('Maximum 5 agents can be compared in a single comparison.')
        return prev
      }
      setFormError(null)
      return [...prev, id]
    })
  }

  const handleCaseSelect = (val) => {
    setTestCaseId(val)
    if (val) {
      const tc = testCases.find((c) => String(c.id) === val)
      if (tc) setTaskInput(tc.task_input)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setFormError(null)
    if (selectedIds.length < 2) {
      setFormError('Select at least 2 active agents to compare.')
      return
    }
    if (!taskInput.trim()) {
      setFormError('Provide a shared task prompt.')
      return
    }
    setSubmitting(true)
    try {
      const created = await api.createComparison({
        agent_ids: selectedIds,
        task_input: taskInput.trim(),
        test_case_id: testCaseId ? Number(testCaseId) : null,
      })
      const refreshed = await api.getComparison(created.comparison_id)
      setComparison(refreshed)
      setSearchParams({ id: created.comparison_id })
      const comps = await api.listComparisons()
      setRecentComparisons(comps || [])
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const runs = comparison?.runs || []
  const hasMixedModes =
    runs.some((r) => r.mode_snapshot === 'DEMO') && runs.some((r) => r.mode_snapshot === 'LIVE')

  const scoreChartData = runs
    .filter((r) => r.latest_evaluation?.overall_score !== null && r.latest_evaluation?.overall_score !== undefined)
    .map((r) => ({
      name: r.agent_name,
      score: r.latest_evaluation.overall_score,
    }))

  const latencyChartData = runs
    .filter((r) => r.duration_ms !== null && r.duration_ms !== undefined)
    .map((r) => ({
      name: r.agent_name,
      latency: r.duration_ms,
    }))

  return (
    <AppShell
      title="Compare Agents"
      subtitle="Run two or more independent agents on the same task/test case under one comparison ID"
    >
      {loading ? (
        <LoadingState message="Loading comparison workspace..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadBase} />
      ) : (
        <>
          <form className="card" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div>
                <h2 className="card-title">New Multi-Agent Comparison</h2>
                <p className="card-desc">
                  Each agent runs independently; one agent failing will not cancel the others.
                </p>
              </div>
            </div>

            {formError ? (
              <div className="alert alert-error">
                <span>{formError}</span>
              </div>
            ) : null}

            <div className="form-group">
              <span className="form-label">Select Agents (minimum 2)</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {agents.map((a) => {
                  const checked = selectedIds.includes(a.id)
                  return (
                    <label
                      key={a.id}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '7px 12px',
                        borderRadius: 'var(--radius-md)',
                        border: `1px solid ${checked ? 'var(--color-gold)' : 'var(--color-border)'}`,
                        backgroundColor: checked ? 'var(--color-purple-bg)' : 'var(--color-charcoal)',
                        cursor: 'pointer',
                        fontSize: 13,
                      }}
                    >
                      <input type="checkbox" checked={checked} onChange={() => toggleAgent(a.id)} />
                      <span style={{ fontWeight: 600 }}>{a.name}</span>
                      <Badge status={a.mode} />
                    </label>
                  )
                })}
              </div>
            </div>

            <div className="grid grid-2">
              <div className="form-group">
                <label className="form-label" htmlFor="cmp-tc">Test Case (Recommended for comparable scoring)</label>
                <select
                  id="cmp-tc"
                  className="form-select"
                  value={testCaseId}
                  onChange={(e) => handleCaseSelect(e.target.value)}
                >
                  <option value="">No test case (runs marked Needs Review)</option>
                  {testCases.map((tc) => (
                    <option key={tc.id} value={tc.id}>
                      {tc.name} ({tc.category})
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="cmp-task">Shared Task Prompt *</label>
                <textarea
                  id="cmp-task"
                  className="form-textarea"
                  rows={2}
                  value={taskInput}
                  onChange={(e) => setTaskInput(e.target.value)}
                />
              </div>
            </div>

            <div>
              <button type="submit" className="btn btn-primary" disabled={submitting || agents.length < 2}>
                <Play size={15} aria-hidden="true" />
                {submitting ? 'Launching Comparison...' : 'Compare Agents'}
              </button>
            </div>
          </form>

          {comparison ? (
            <>
              {hasMixedModes ? (
                <div className="alert alert-info">
                  <span>
                    Notice: This comparison includes both <strong>DEMO</strong> (local simulation) and{' '}
                    <strong>LIVE</strong> (external model) runs. Interpret latency and scores with mode differences in mind.
                  </span>
                </div>
              ) : null}

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">
                      Comparison <span className="mono">{comparison.comparison_id}</span>
                    </h2>
                    <p className="card-desc">
                      {comparison.test_case_name ? `Test Case: ${comparison.test_case_name} • ` : ''}
                      {comparison.evaluation_profile_name ? `Rubric: ${comparison.evaluation_profile_name} • ` : ''}
                      Created {formatDateTime(comparison.created_at)}
                    </p>
                  </div>
                </div>

                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Agent</th>
                        <th>Mode / Provider / Model</th>
                        <th>Status</th>
                        <th>Duration</th>
                        <th>Tokens</th>
                        <th>Eval Score</th>
                        <th>Output Preview</th>
                        <th>Trace</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runs.map((r) => {
                        const ev = r.latest_evaluation
                        return (
                          <tr key={r.run_id}>
                            <td style={{ fontWeight: 600 }}>{r.agent_name}</td>
                            <td>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                <Badge status={r.mode_snapshot} />
                                <span className="mono" style={{ fontSize: 11.5, color: 'var(--color-muted)' }}>
                                  {r.mode_snapshot === 'DEMO'
                                    ? 'local demo'
                                    : `${r.provider_snapshot}/${r.model_snapshot}`}
                                </span>
                              </div>
                            </td>
                            <td>
                              <Badge status={r.status} />
                            </td>
                            <td>{formatDuration(r.duration_ms)}</td>
                            <td style={{ color: r.input_tokens == null ? 'var(--color-muted)' : 'var(--color-text)' }}>
                              {formatTokens(r.input_tokens, r.output_tokens)}
                            </td>
                            <td>
                              {ev?.overall_score !== null && ev?.overall_score !== undefined ? (
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                  <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                                    {ev.overall_score}
                                  </span>
                                  <Badge status={ev.passed ? 'PASS' : 'FAIL'} />
                                </div>
                              ) : (
                                <Badge status={ev?.status || 'QUEUED'} />
                              )}
                            </td>
                            <td style={{ maxWidth: 320 }}>{truncateText(r.final_output || r.error_message, 90)}</td>
                            <td>
                              <Link to={`/runs/${r.run_id}`} className="btn btn-ghost btn-sm">
                                Details
                              </Link>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="grid grid-2">
                <div className="card">
                  <div className="card-header">
                    <div>
                      <h2 className="card-title">Evaluation Score Comparison</h2>
                      <p className="card-desc">
                        Sample size: {scoreChartData.length}/{runs.length} evaluated runs (pending/N/A excluded)
                      </p>
                    </div>
                  </div>
                  {scoreChartData.length === 0 ? (
                    <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                      No numeric evaluation scores available for this comparison.
                    </div>
                  ) : (
                    <div style={{ width: '100%', height: 240 }}>
                      <ResponsiveContainer>
                        <BarChart data={scoreChartData}>
                          <CartesianGrid stroke="#514956" strokeDasharray="3 3" />
                          <XAxis dataKey="name" stroke="#B9B1BE" fontSize={12} />
                          <YAxis domain={[0, 100]} stroke="#B9B1BE" fontSize={12} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: '#35313A',
                              border: '1px solid #514956',
                              color: '#F4F0F5',
                            }}
                          />
                          <Bar dataKey="score" name="Eval Score" fill="#F2C14E" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>

                <div className="card">
                  <div className="card-header">
                    <div>
                      <h2 className="card-title">Latency Comparison (ms)</h2>
                      <p className="card-desc">
                        Sample size: {latencyChartData.length}/{runs.length} measured runs (pending excluded)
                      </p>
                    </div>
                  </div>
                  {latencyChartData.length === 0 ? (
                    <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                      No measured durations available yet.
                    </div>
                  ) : (
                    <div style={{ width: '100%', height: 240 }}>
                      <ResponsiveContainer>
                        <BarChart data={latencyChartData}>
                          <CartesianGrid stroke="#514956" strokeDasharray="3 3" />
                          <XAxis dataKey="name" stroke="#B9B1BE" fontSize={12} />
                          <YAxis stroke="#B9B1BE" fontSize={12} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: '#35313A',
                              border: '1px solid #514956',
                              color: '#F4F0F5',
                            }}
                          />
                          <Bar dataKey="latency" name="Duration (ms)" fill="#6B587B" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : (
            <EmptyState
              icon={GitCompare}
              title="No comparison active"
              description="Select at least two agents above and click Compare Agents."
            />
          )}

          {recentComparisons.length > 0 ? (
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Recent Comparisons</h2>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Comparison ID</th>
                      <th>Task / Test Case</th>
                      <th>Agents Compared</th>
                      <th>Created</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentComparisons.map((c) => (
                      <tr key={c.comparison_id}>
                        <td className="mono">{c.comparison_id}</td>
                        <td>{c.test_case_name || truncateText(c.task_input, 60)}</td>
                        <td>{c.runs?.map((r) => r.agent_name).join(', ')}</td>
                        <td>{formatDateTime(c.created_at)}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => {
                              setComparison(c)
                              setSearchParams({ id: c.comparison_id })
                            }}
                          >
                            Load
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </>
      )}
    </AppShell>
  )
}
