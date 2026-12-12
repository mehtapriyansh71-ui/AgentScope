import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Edit3, FlaskConical, Play, Plus } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { Modal } from '../components/common/Modal'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'
import { formatDuration } from '../utils/formatters'

const TERMINAL_STATUSES = new Set(['SUCCESS', 'FAILED', 'CANCELLED'])

const BLANK_CASE = {
  name: '',
  description: '',
  category: 'General',
  task_input: '',
  reference_answer: '',
  expected_facts_str: '',
  required_concepts_str: '',
  required_tools_str: '',
  expected_outcome: 'Answer returned',
  pass_threshold: 70,
  is_active: true,
}

export function EvaluationLabPage() {
  const [profiles, setProfiles] = useState([])
  const [cases, setCases] = useState([])
  const [agents, setAgents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [selectedCaseId, setSelectedCaseId] = useState('')
  const [selectedAgentIds, setSelectedAgentIds] = useState([])
  const [suiteRuns, setSuiteRuns] = useState([])
  const [runningSuite, setRunningSuite] = useState(false)
  const [suiteError, setSuiteError] = useState(null)

  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState(null)
  const [caseForm, setCaseForm] = useState(BLANK_CASE)
  const [caseFormErr, setCaseFormErr] = useState(null)
  const [savingCase, setSavingCase] = useState(false)

  const fetchAll = useCallback(async () => {
    const [pList, tcList, aList] = await Promise.all([
      api.listEvaluationProfiles(),
      api.listTestCases(),
      api.listAgents(),
    ])
    return {
      pList: pList || [],
      tcList: tcList || [],
      activeAgents: (aList || []).filter((a) => a.is_active && !a.is_archived),
    }
  }, [])

  const applyFetched = useCallback(
    (res) => {
      setProfiles(res.pList)
      setCases(res.tcList)
      setAgents(res.activeAgents)
      setSelectedCaseId((prev) => prev || (res.tcList[0] ? String(res.tcList[0].id) : ''))
      setSelectedAgentIds((prev) => (prev.length > 0 ? prev : res.activeAgents.slice(0, 3).map((a) => a.id)))
    },
    [],
  )

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchAll()
      applyFetched(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchAll, applyFetched])

  useEffect(() => {
    let active = true
    fetchAll()
      .then((res) => {
        if (active) {
          applyFetched(res)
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
  }, [fetchAll, applyFetched])

  // Poll active suite runs
  useEffect(() => {
    const hasPending = suiteRuns.some((r) => !TERMINAL_STATUSES.has(r.status))
    if (!hasPending) return undefined
    const timer = setInterval(async () => {
      try {
        const refreshed = await Promise.all(suiteRuns.map((r) => api.getRun(r.run_id)))
        setSuiteRuns(refreshed)
      } catch {
        // Ignore transient polling hiccup
      }
    }, 1200)
    return () => clearInterval(timer)
  }, [suiteRuns])

  const toggleAgent = (id) => {
    setSelectedAgentIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 5) {
        setSuiteError('Maximum 5 agents can be executed in one suite run.')
        return prev
      }
      setSuiteError(null)
      return [...prev, id]
    })
  }

  const handleRunSuite = async () => {
    setSuiteError(null)
    if (!selectedCaseId) {
      setSuiteError('Select a test case first.')
      return
    }
    if (selectedAgentIds.length === 0) {
      setSuiteError('Select at least one enabled agent.')
      return
    }
    setRunningSuite(true)
    try {
      const resp = await api.runEvaluationSuite({
        test_case_id: Number(selectedCaseId),
        agent_ids: selectedAgentIds,
      })
      const created = resp?.runs || []
      const refreshed = await Promise.all(created.map((r) => api.getRun(r.run_id)))
      setSuiteRuns(refreshed)
    } catch (err) {
      setSuiteError(err.message)
    } finally {
      setRunningSuite(false)
    }
  }

  const openCreateModal = () => {
    setEditingId(null)
    setCaseForm(BLANK_CASE)
    setCaseFormErr(null)
    setModalOpen(true)
  }

  const openEditModal = (tc) => {
    setEditingId(tc.id)
    setCaseForm({
      name: tc.name,
      description: tc.description || '',
      category: tc.category || 'General',
      task_input: tc.task_input,
      reference_answer: tc.reference_answer || '',
      expected_facts_str: (tc.expected_facts_json || []).join(', '),
      required_concepts_str: (tc.required_concepts_json || []).join(', '),
      required_tools_str: (tc.required_tools_json || []).join(', '),
      expected_outcome: tc.expected_outcome || 'Answer returned',
      pass_threshold: tc.pass_threshold ?? 70,
      is_active: Boolean(tc.is_active),
    })
    setCaseFormErr(null)
    setModalOpen(true)
  }

  const handleSaveCase = async (e) => {
    e.preventDefault()
    if (!caseForm.name.trim() || !caseForm.task_input.trim()) {
      setCaseFormErr('Test case name and task input are required.')
      return
    }
    setSavingCase(true)
    setCaseFormErr(null)
    const splitCsv = (s) =>
      s
        .split(',')
        .map((x) => x.trim())
        .filter(Boolean)

    const payload = {
      name: caseForm.name.trim(),
      description: caseForm.description.trim(),
      category: caseForm.category.trim() || 'General',
      task_input: caseForm.task_input.trim(),
      reference_answer: caseForm.reference_answer.trim() || null,
      expected_facts: splitCsv(caseForm.expected_facts_str),
      required_concepts: splitCsv(caseForm.required_concepts_str),
      required_tools: splitCsv(caseForm.required_tools_str),
      expected_outcome: caseForm.expected_outcome.trim() || 'Answer returned',
      pass_threshold: Number(caseForm.pass_threshold) || 70,
      is_active: caseForm.is_active,
    }
    try {
      if (editingId) {
        await api.updateTestCase(editingId, payload)
      } else {
        const created = await api.createTestCase(payload)
        setSelectedCaseId(String(created.id))
      }
      setModalOpen(false)
      await loadAll()
    } catch (err) {
      setCaseFormErr(err.message)
    } finally {
      setSavingCase(false)
    }
  }

  const defaultProfile = profiles[0]

  return (
    <AppShell
      title="Evaluation Lab"
      subtitle="Run repeatable test cases across built-in and custom agents using Standard Agent Quality v1"
      actions={
        <button type="button" className="btn btn-primary" onClick={openCreateModal}>
          <Plus size={15} aria-hidden="true" />
          New Test Case
        </button>
      }
    >
      {loading ? (
        <LoadingState message="Loading evaluation profiles and test cases..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadAll} />
      ) : (
        <>
          {defaultProfile ? (
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">
                    Shared Rubric: {defaultProfile.name} {defaultProfile.version}
                  </h2>
                  <p className="card-desc">{defaultProfile.description}</p>
                </div>
                <span className="badge badge-gold">Default Profile</span>
              </div>
              <div className="grid grid-4" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
                {defaultProfile.criteria_json.map((c) => (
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
                      <span style={{ fontWeight: 600 }}>{c.name}</span>
                      <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>{c.weight}%</span>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--color-muted)', marginTop: 6 }}>{c.description}</div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Run Evaluation Suite</h2>
                <p className="card-desc">
                  Execute one test case across selected agents; tool usage is verified from trace events and excluded (N/A) when not required.
                </p>
              </div>
            </div>

            {suiteError ? (
              <div className="alert alert-error" style={{ marginBottom: 14 }}>
                <span>{suiteError}</span>
              </div>
            ) : null}

            <div className="grid grid-2" style={{ marginBottom: 16 }}>
              <div className="form-group">
                <label className="form-label" htmlFor="suite-case">
                  Select Test Case
                </label>
                <select
                  id="suite-case"
                  className="form-select"
                  value={selectedCaseId}
                  onChange={(e) => setSelectedCaseId(e.target.value)}
                >
                  {cases
                    .filter((tc) => tc.is_active)
                    .map((tc) => (
                      <option key={tc.id} value={tc.id}>
                        {tc.name} ({tc.category}) — Threshold {tc.pass_threshold}
                      </option>
                    ))}
                </select>
              </div>

              <div className="form-group">
                <span className="form-label">Select Agents ({selectedAgentIds.length} chosen)</span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {agents.map((a) => {
                    const checked = selectedAgentIds.includes(a.id)
                    return (
                      <label
                        key={a.id}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 6,
                          padding: '6px 10px',
                          borderRadius: 'var(--radius-md)',
                          border: `1px solid ${checked ? 'var(--color-gold)' : 'var(--color-border)'}`,
                          backgroundColor: checked ? 'var(--color-purple-bg)' : 'var(--color-charcoal)',
                          cursor: 'pointer',
                          fontSize: 12.5,
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleAgent(a.id)}
                        />
                        <span>{a.name}</span>
                        <Badge status={a.mode} />
                      </label>
                    )
                  })}
                </div>
              </div>
            </div>

            <button
              type="button"
              className="btn btn-primary"
              disabled={runningSuite || cases.length === 0 || agents.length === 0}
              onClick={handleRunSuite}
            >
              <Play size={15} aria-hidden="true" />
              {runningSuite ? 'Launching Evaluation Runs...' : 'Run Selected Test Case'}
            </button>

            {suiteRuns.length > 0 ? (
              <div className="table-wrap" style={{ marginTop: 18 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Run ID</th>
                      <th>Agent</th>
                      <th>Mode</th>
                      <th>Status</th>
                      <th>Duration</th>
                      <th>Overall Score</th>
                      <th>Matched / Missing Facts</th>
                      <th>Inspect</th>
                    </tr>
                  </thead>
                  <tbody>
                    {suiteRuns.map((r) => {
                      const ev = r.latest_evaluation
                      return (
                        <tr key={r.run_id}>
                          <td className="mono">{r.run_id}</td>
                          <td style={{ fontWeight: 600 }}>{r.agent_name}</td>
                          <td>
                            <Badge status={r.mode_snapshot} />
                          </td>
                          <td>
                            <Badge status={r.status} />
                          </td>
                          <td>{formatDuration(r.duration_ms)}</td>
                          <td>
                            {ev?.overall_score !== null && ev?.overall_score !== undefined ? (
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>{ev.overall_score}</span>
                                <Badge status={ev.passed ? 'PASS' : 'FAIL'} />
                              </div>
                            ) : (
                              <Badge status={ev?.status || 'QUEUED'} />
                            )}
                          </td>
                          <td style={{ fontSize: 12 }}>
                            {ev ? (
                              <>
                                <span style={{ color: 'var(--color-success)' }}>
                                  {ev.matched_facts_json?.length || 0} matched
                                </span>
                                {' / '}
                                <span style={{ color: 'var(--color-error)' }}>
                                  {ev.missing_facts_json?.length || 0} missing
                                </span>
                              </>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td>
                            <Link to={`/runs/${r.run_id}`} className="btn btn-ghost btn-sm">
                              Trace &amp; Rubric
                            </Link>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Evaluation Test Cases ({cases.length})</h2>
                <p className="card-desc">Structured expected facts, concepts, and required trace tools</p>
              </div>
            </div>

            {cases.length === 0 ? (
              <EmptyState
                icon={FlaskConical}
                title="No test cases configured"
                description="Create a test case to evaluate agents objectively."
              />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Status</th>
                      <th>Category</th>
                      <th>Expected Facts</th>
                      <th>Required Tools</th>
                      <th>Threshold</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cases.map((tc) => (
                      <tr key={tc.id}>
                        <td>
                          <div style={{ fontWeight: 600 }}>{tc.name}</div>
                          <div style={{ fontSize: 12, color: 'var(--color-muted)' }}>{tc.description}</div>
                        </td>
                        <td>
                          <Badge status={tc.is_active ? 'ACTIVE' : 'DISABLED'} />
                        </td>
                        <td>{tc.category}</td>
                        <td>
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                            {(tc.expected_facts_json || []).map((f) => (
                              <span key={f} className="badge badge-neutral">
                                {f}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          {(tc.required_tools_json || []).length === 0 ? (
                            <span style={{ color: 'var(--color-muted)', fontSize: 12 }}>None (Tool Usage N/A)</span>
                          ) : (
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                              {tc.required_tools_json.map((t) => (
                                <span key={t} className="badge badge-purple mono">
                                  {t}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td>{tc.pass_threshold}/100</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => openEditModal(tc)}
                          >
                            <Edit3 size={13} aria-hidden="true" />
                            Edit
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      <Modal
        open={modalOpen}
        title={editingId ? 'Edit Test Case' : 'Create Test Case'}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSaveCase} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {caseFormErr ? (
            <div className="alert alert-error">
              <span>{caseFormErr}</span>
            </div>
          ) : null}

          <div className="form-group">
            <label className="form-label" htmlFor="tc-name">Name *</label>
            <input
              id="tc-name"
              className="form-input"
              value={caseForm.name}
              onChange={(e) => setCaseForm((p) => ({ ...p, name: e.target.value }))}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-cat">Category</label>
            <input
              id="tc-cat"
              className="form-input"
              value={caseForm.category}
              onChange={(e) => setCaseForm((p) => ({ ...p, category: e.target.value }))}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-desc">Description</label>
            <input
              id="tc-desc"
              className="form-input"
              value={caseForm.description}
              onChange={(e) => setCaseForm((p) => ({ ...p, description: e.target.value }))}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-input">Task Input *</label>
            <textarea
              id="tc-input"
              className="form-textarea"
              rows={3}
              value={caseForm.task_input}
              onChange={(e) => setCaseForm((p) => ({ ...p, task_input: e.target.value }))}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-ref">Reference Answer</label>
            <textarea
              id="tc-ref"
              className="form-textarea"
              rows={2}
              value={caseForm.reference_answer}
              onChange={(e) => setCaseForm((p) => ({ ...p, reference_answer: e.target.value }))}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-facts">Expected Facts (comma-separated)</label>
            <input
              id="tc-facts"
              className="form-input"
              value={caseForm.expected_facts_str}
              onChange={(e) => setCaseForm((p) => ({ ...p, expected_facts_str: e.target.value }))}
              placeholder="30 days, full refund, original packaging"
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-concepts">Required Concepts (comma-separated)</label>
            <input
              id="tc-concepts"
              className="form-input"
              value={caseForm.required_concepts_str}
              onChange={(e) => setCaseForm((p) => ({ ...p, required_concepts_str: e.target.value }))}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-tools">Required Tools (comma-separated, leave blank for N/A)</label>
            <input
              id="tc-tools"
              className="form-input mono"
              value={caseForm.required_tools_str}
              onChange={(e) => setCaseForm((p) => ({ ...p, required_tools_str: e.target.value }))}
              placeholder="knowledge_lookup, calculator"
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="tc-thresh">Pass Threshold (0–100)</label>
            <input
              id="tc-thresh"
              type="number"
              min={0}
              max={100}
              className="form-input"
              value={caseForm.pass_threshold}
              onChange={(e) => setCaseForm((p) => ({ ...p, pass_threshold: e.target.value }))}
            />
          </div>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={caseForm.is_active}
              onChange={(e) => setCaseForm((p) => ({ ...p, is_active: e.target.checked }))}
            />
            Active (available in Run Agent, Suite Runner, and Comparisons)
          </label>

          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={savingCase}>
              {savingCase ? 'Saving...' : 'Save Test Case'}
            </button>
          </div>
        </form>
      </Modal>
    </AppShell>
  )
}
