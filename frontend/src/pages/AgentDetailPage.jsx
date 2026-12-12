import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Edit3, Play, Wifi } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'
import {
  formatDateTime,
  formatDuration,
  formatPercent,
  formatScore,
  formatTokens,
  truncateText,
} from '../utils/formatters'

export function AgentDetailPage() {
  const { agentId } = useParams()
  const navigate = useNavigate()
  const [agent, setAgent] = useState(null)
  const [runs, setRuns] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [testNotice, setTestNotice] = useState(null)

  const fetchAgentDetail = useCallback(async () => {
    const [a, rData] = await Promise.all([
      api.getAgent(agentId),
      api.listRuns({ agent_id: agentId, limit: 50 }),
    ])
    return { a, runs: rData?.items || [] }
  }, [agentId])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchAgentDetail()
      setAgent(res.a)
      setRuns(res.runs)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchAgentDetail])

  useEffect(() => {
    let active = true
    fetchAgentDetail()
      .then((res) => {
        if (active) {
          setAgent(res.a)
          setRuns(res.runs)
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
  }, [fetchAgentDetail])

  const handleTest = async () => {
    try {
      const res = await api.testAgentConnection(agentId)
      setTestNotice(res)
    } catch (err) {
      setTestNotice({ ok: false, message: err.message })
    }
  }

  return (
    <AppShell
      title={agent ? agent.name : 'Agent Details'}
      subtitle={agent ? `${agent.category} • ${agent.evaluation_profile_name}` : 'Inspect configuration and historical runs'}
      actions={
        <>
          <Link to="/agents" className="btn btn-ghost">
            <ArrowLeft size={15} aria-hidden="true" />
            All Agents
          </Link>
          {agent ? (
            <>
              <button type="button" className="btn btn-secondary" onClick={handleTest}>
                <Wifi size={15} aria-hidden="true" />
                Test Connection
              </button>
              <Link to={`/agents/${agent.id}/edit`} className="btn btn-ghost">
                <Edit3 size={15} aria-hidden="true" />
                Edit
              </Link>
              {!agent.is_archived && agent.is_active ? (
                <Link to={`/execute?agentId=${agent.id}`} className="btn btn-primary">
                  <Play size={15} aria-hidden="true" />
                  Run Agent
                </Link>
              ) : null}
            </>
          ) : null}
        </>
      }
    >
      {loading ? (
        <LoadingState message="Loading agent profile..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : agent ? (
        <>
          {testNotice ? (
            <div className={`alert ${testNotice.ok ? 'alert-success' : 'alert-error'}`} role="status">
              <span>{testNotice.message}</span>
            </div>
          ) : null}

          <div className="grid grid-4">
            <div className="stat-card">
              <div className="stat-label">Execution Mode</div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <Badge status={agent.mode} />
                <Badge status={agent.is_archived ? 'ARCHIVED' : agent.is_active ? 'ACTIVE' : 'DISABLED'} />
              </div>
              <div className="stat-hint">
                {agent.mode === 'DEMO' ? 'Local deterministic handler' : `${agent.provider} / ${agent.model_id}`}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Total Runs</div>
              <div className="stat-value">{agent.run_count}</div>
              <div className="stat-hint">Success rate: {formatPercent(agent.success_rate)}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Average Latency</div>
              <div className="stat-value">{formatDuration(agent.avg_latency_ms)}</div>
              <div className="stat-hint">Terminal runs</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Average Eval Score</div>
              <div className="stat-value accent-gold">{formatScore(agent.avg_eval_score)}</div>
              <div className="stat-hint">{agent.evaluation_profile_name}</div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Safe Configuration Metadata</h2>
                <p className="card-desc">{agent.description}</p>
              </div>
            </div>
            <div className="grid grid-2" style={{ fontSize: 13 }}>
              <div>
                <div style={{ color: 'var(--color-muted)' }}>System Instructions</div>
                <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                  {agent.system_instructions || 'None configured'}
                </div>
              </div>
              <div>
                <div style={{ color: 'var(--color-muted)' }}>Credential Configuration</div>
                <div style={{ marginTop: 4 }}>
                  {agent.mode === 'DEMO'
                    ? 'Not required (DEMO mode)'
                    : agent.credential_ref
                      ? `Env Var: ${agent.credential_ref} (${agent.credential_configured ? 'Configured' : 'Missing'})`
                      : agent.has_stored_key
                        ? 'Encrypted key stored on backend (hidden)'
                        : 'Not configured'}
                </div>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Agent Run History</h2>
                <p className="card-desc">All recorded runs executed by {agent.name}</p>
              </div>
            </div>

            {runs.length === 0 ? (
              <EmptyState
                title="No runs yet for this agent"
                description="Submit a task to capture trace spans and evaluation scores."
                action={
                  agent.is_active && !agent.is_archived ? (
                    <Link to={`/execute?agentId=${agent.id}`} className="btn btn-primary btn-sm">
                      <Play size={14} aria-hidden="true" />
                      Run Task
                    </Link>
                  ) : null
                }
              />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Run ID</th>
                      <th>Task</th>
                      <th>Mode</th>
                      <th>Status</th>
                      <th>Duration</th>
                      <th>Tokens</th>
                      <th>Eval Score</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {runs.map((r) => (
                      <tr
                        key={r.run_id}
                        className="clickable-row"
                        onClick={() => navigate(`/runs/${r.run_id}`)}
                      >
                        <td className="mono">{r.run_id}</td>
                        <td>{truncateText(r.task_input, 56)}</td>
                        <td>
                          <Badge status={r.mode_snapshot} />
                        </td>
                        <td>
                          <Badge status={r.status} />
                        </td>
                        <td>{formatDuration(r.duration_ms)}</td>
                        <td>{formatTokens(r.input_tokens, r.output_tokens)}</td>
                        <td>
                          {r.latest_evaluation ? (
                            r.latest_evaluation.overall_score !== null ? (
                              <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                                {r.latest_evaluation.overall_score}
                              </span>
                            ) : (
                              <Badge status={r.latest_evaluation.status} />
                            )
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{formatDateTime(r.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      ) : null}
    </AppShell>
  )
}
