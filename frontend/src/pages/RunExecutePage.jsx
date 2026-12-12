import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, ExternalLink, GitCompare, Play } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { ErrorState, LoadingState } from '../components/common/StateBlocks'
import { TraceTimeline } from '../components/traces/TraceTimeline'
import { api } from '../services/api'
import { formatDuration, formatTokens } from '../utils/formatters'

const TERMINAL_STATUSES = new Set(['SUCCESS', 'FAILED', 'CANCELLED'])

export function RunExecutePage() {
  const [searchParams] = useSearchParams()
  const initialAgentId = searchParams.get('agentId') || ''

  const [agents, setAgents] = useState([])
  const [testCases, setTestCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)

  const [agentId, setAgentId] = useState(initialAgentId)
  const [testCaseId, setTestCaseId] = useState('')
  const [taskInput, setTaskInput] = useState('')
  const [showAdHoc, setShowAdHoc] = useState(false)
  const [adHocAnswer, setAdHocAnswer] = useState('')
  const [adHocFacts, setAdHocFacts] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState(null)
  const [activeRun, setActiveRun] = useState(null)
  const [steps, setSteps] = useState([])

  useEffect(() => {
    let mounted = true
    async function load() {
      setLoading(true)
      try {
        const [agentList, tcList] = await Promise.all([
          api.listAgents(),
          api.listTestCases({ active_only: true }),
        ])
        if (!mounted) return
        const enabled = (agentList || []).filter((a) => a.is_active && !a.is_archived)
        setAgents(enabled)
        setTestCases(tcList || [])
        if (!initialAgentId && enabled.length > 0) {
          setAgentId(String(enabled[0].id))
        }
      } catch (err) {
        if (mounted) setLoadError(err.message)
      } finally {
        if (mounted) setLoading(false)
      }
    }
    load()
    return () => {
      mounted = false
    }
  }, [initialAgentId])

  useEffect(() => {
    if (!activeRun || TERMINAL_STATUSES.has(activeRun.status)) return undefined
    const timer = setInterval(async () => {
      try {
        const [runData, stepData] = await Promise.all([
          api.getRun(activeRun.run_id),
          api.getRunSteps(activeRun.run_id),
        ])
        setActiveRun(runData)
        setSteps(stepData || [])
      } catch {
        // Ignore transient polling error; user can inspect Run Details
      }
    }, 1200)
    return () => clearInterval(timer)
  }, [activeRun])

  const handleTestCaseChange = (val) => {
    setTestCaseId(val)
    if (val) {
      const tc = testCases.find((c) => String(c.id) === val)
      if (tc) setTaskInput(tc.task_input)
      setShowAdHoc(false)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setFormError(null)
    if (!agentId) {
      setFormError('Select an active agent.')
      return
    }
    if (!taskInput.trim()) {
      setFormError('Enter a task prompt to execute.')
      return
    }

    setSubmitting(true)
    setSteps([])
    try {
      const payload = {
        agent_id: Number(agentId),
        task_input: taskInput.trim(),
        test_case_id: testCaseId ? Number(testCaseId) : null,
      }
      if (!testCaseId && showAdHoc && (adHocAnswer.trim() || adHocFacts.trim())) {
        payload.ad_hoc_reference = {
          reference_answer: adHocAnswer.trim() || null,
          expected_facts: adHocFacts
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          required_concepts: [],
          required_tools: [],
          pass_threshold: 70,
        }
      }
      const created = await api.createRun(payload)
      setActiveRun(created)
      const [latestRun, stepData] = await Promise.all([
        api.getRun(created.run_id),
        api.getRunSteps(created.run_id),
      ])
      setActiveRun(latestRun)
      setSteps(stepData || [])
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const selectedAgent = agents.find((a) => String(a.id) === String(agentId))

  return (
    <AppShell
      title="Run Agent"
      subtitle="Submit a task to any configured agent and monitor execution traces in real time"
      actions={
        <Link to="/compare" className="btn btn-secondary">
          <GitCompare size={15} aria-hidden="true" />
          Compare Multiple Agents
        </Link>
      }
    >
      {loading ? (
        <LoadingState message="Loading enabled agents and test cases..." />
      ) : loadError ? (
        <ErrorState message={loadError} />
      ) : (
        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <form className="card" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div>
                <h2 className="card-title">Task Submission</h2>
                <p className="card-desc">Every run gets a unique Run ID, ordered trace spans, and rubric evaluation.</p>
              </div>
            </div>

            {formError ? (
              <div className="alert alert-error" role="alert">
                <span>{formError}</span>
              </div>
            ) : null}

            <div className="form-group">
              <label className="form-label" htmlFor="exec-agent">
                Select Agent <span className="required-star">*</span>
              </label>
              <select
                id="exec-agent"
                className="form-select"
                value={agentId}
                onChange={(e) => setAgentId(e.target.value)}
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} [{a.mode}] — {a.category}
                  </option>
                ))}
              </select>
              {selectedAgent ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4 }}>
                  <Badge status={selectedAgent.mode} />
                  <span className="form-help">
                    {selectedAgent.mode === 'DEMO'
                      ? 'Local Demo Adapter (deterministic simulation, no proprietary LLM)'
                      : `${selectedAgent.provider} / ${selectedAgent.model_id}`}
                  </span>
                </div>
              ) : null}
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="exec-testcase">
                Evaluation Test Case (Optional)
              </label>
              <select
                id="exec-testcase"
                className="form-select"
                value={testCaseId}
                onChange={(e) => handleTestCaseChange(e.target.value)}
              >
                <option value="">Ad-hoc task (no test case — Needs Review unless reference supplied)</option>
                {testCases.map((tc) => (
                  <option key={tc.id} value={tc.id}>
                    {tc.name} ({tc.category})
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <label className="form-label" htmlFor="exec-task">
                  Task Input <span className="required-star">*</span>
                </label>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setTaskInput('[simulate-error] Check customer warranty record')}
                >
                  <AlertTriangle size={12} aria-hidden="true" />
                  Insert Error Test
                </button>
              </div>
              <textarea
                id="exec-task"
                className="form-textarea"
                rows={4}
                value={taskInput}
                onChange={(e) => setTaskInput(e.target.value)}
                placeholder="Enter a prompt or select an evaluation test case above..."
              />
            </div>

            {!testCaseId ? (
              <div>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={showAdHoc}
                    onChange={(e) => setShowAdHoc(e.target.checked)}
                  />
                  Supply ad-hoc reference facts (rule-based correctness &amp; heuristic quality checks)
                </label>

                {showAdHoc ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 12 }}>
                    <div className="form-group">
                      <label className="form-label" htmlFor="adhoc-facts">
                        Expected Facts (comma-separated)
                      </label>
                      <input
                        id="adhoc-facts"
                        className="form-input"
                        value={adHocFacts}
                        onChange={(e) => setAdHocFacts(e.target.value)}
                        placeholder="e.g. 30 days, full refund, original packaging"
                      />
                    </div>
                    <div className="form-group">
                      <label className="form-label" htmlFor="adhoc-answer">
                        Reference Answer (Optional)
                      </label>
                      <textarea
                        id="adhoc-answer"
                        className="form-textarea"
                        rows={2}
                        value={adHocAnswer}
                        onChange={(e) => setAdHocAnswer(e.target.value)}
                      />
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}

            <button type="submit" className="btn btn-primary" disabled={submitting || agents.length === 0}>
              <Play size={15} aria-hidden="true" />
              {submitting ? 'Submitting Run...' : 'Execute Task'}
            </button>
          </form>

          <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div>
                <h2 className="card-title">Live Execution &amp; Trace Output</h2>
                <p className="card-desc">
                  {activeRun ? `Tracking ${activeRun.run_id}` : 'Submit a task to watch trace events arrive.'}
                </p>
              </div>
              {activeRun ? (
                <Link to={`/runs/${activeRun.run_id}`} className="btn btn-ghost btn-sm">
                  Open Run Details
                  <ExternalLink size={13} aria-hidden="true" />
                </Link>
              ) : null}
            </div>

            {!activeRun ? (
              <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                No active run in this console yet. Select an agent and click <strong>Execute Task</strong>.
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                  <Badge status={activeRun.status} />
                  <Badge status={activeRun.mode_snapshot} />
                  <span style={{ fontSize: 12.5, color: 'var(--color-muted)' }}>
                    Duration: <strong>{formatDuration(activeRun.duration_ms)}</strong>
                  </span>
                  <span style={{ fontSize: 12.5, color: 'var(--color-muted)' }}>
                    Tokens: <strong>{formatTokens(activeRun.input_tokens, activeRun.output_tokens)}</strong>
                  </span>
                </div>

                {activeRun.error_message ? (
                  <div className="alert alert-error" role="alert">
                    <span>
                      <strong>{activeRun.error_code}:</strong> {activeRun.error_message}
                    </span>
                  </div>
                ) : null}

                {activeRun.final_output ? (
                  <div
                    style={{
                      backgroundColor: 'var(--color-charcoal)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--radius-md)',
                      padding: 14,
                    }}
                  >
                    <div style={{ fontSize: 11.5, color: 'var(--color-muted)', marginBottom: 6, fontWeight: 600 }}>
                      FINAL OUTPUT
                    </div>
                    <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{activeRun.final_output}</div>
                  </div>
                ) : null}

                {activeRun.latest_evaluation ? (
                  <div
                    style={{
                      backgroundColor: 'var(--color-surface-subtle)',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--radius-md)',
                      padding: 12,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 10,
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 12, color: 'var(--color-muted)' }}>Evaluation Result</div>
                      <div style={{ fontSize: 13, marginTop: 2 }}>{activeRun.latest_evaluation.explanation}</div>
                    </div>
                    <div style={{ textAlign: 'right', flexShrink: 0 }}>
                      {activeRun.latest_evaluation.overall_score !== null ? (
                        <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--color-gold)' }}>
                          {activeRun.latest_evaluation.overall_score}
                        </div>
                      ) : (
                        <Badge status={activeRun.latest_evaluation.status} />
                      )}
                    </div>
                  </div>
                ) : null}

                <div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-muted)', marginBottom: 8 }}>
                    TRACE TIMELINE ({steps.length} spans)
                  </div>
                  <TraceTimeline steps={steps} />
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </AppShell>
  )
}
