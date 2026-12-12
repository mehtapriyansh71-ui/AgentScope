import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Archive,
  Bot,
  Edit3,
  Eye,
  Play,
  Plus,
  Power,
  RefreshCw,
  Search,
  Wifi,
} from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { Modal } from '../components/common/Modal'
import { api } from '../services/api'
import { formatDuration, formatPercent, formatScore } from '../utils/formatters'

export function AgentsPage() {
  const navigate = useNavigate()
  const [agents, setAgents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [search, setSearch] = useState('')
  const [modeFilter, setModeFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [includeArchived, setIncludeArchived] = useState(false)

  const [notice, setNotice] = useState(null)
  const [testingId, setTestingId] = useState(null)
  const [archiveTarget, setArchiveTarget] = useState(null)

  const fetchAgents = useCallback(async () => {
    const data = await api.listAgents({
      search: search || undefined,
      mode: modeFilter || undefined,
      category: categoryFilter || undefined,
      include_archived: includeArchived ? 'true' : undefined,
    })
    return data || []
  }, [search, modeFilter, categoryFilter, includeArchived])

  const loadAgents = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchAgents()
      setAgents(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchAgents])

  useEffect(() => {
    let active = true
    fetchAgents()
      .then((data) => {
        if (active) {
          setAgents(data)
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
  }, [fetchAgents])

  const handleToggleActive = async (agent) => {
    try {
      const updated = await api.updateAgentStatus(agent.id, { is_active: !agent.is_active })
      setAgents((prev) => prev.map((a) => (a.id === agent.id ? updated : a)))
      setNotice({
        type: 'success',
        text: `${agent.name} has been ${updated.is_active ? 'enabled' : 'disabled'}.`,
      })
    } catch (err) {
      setNotice({ type: 'error', text: err.message })
    }
  }

  const handleTestConnection = async (agent) => {
    setTestingId(agent.id)
    setNotice(null)
    try {
      const res = await api.testAgentConnection(agent.id)
      setNotice({
        type: res.ok ? 'success' : 'error',
        text: `${agent.name}: ${res.message}`,
      })
    } catch (err) {
      setNotice({ type: 'error', text: err.message })
    } finally {
      setTestingId(null)
    }
  }

  const handleConfirmArchive = async () => {
    if (!archiveTarget) return
    try {
      await api.updateAgentStatus(archiveTarget.id, { is_archived: true })
      setArchiveTarget(null)
      setNotice({
        type: 'info',
        text: `${archiveTarget.name} was archived. Historical runs and traces remain preserved.`,
      })
      loadAgents()
    } catch (err) {
      setNotice({ type: 'error', text: err.message })
    }
  }

  return (
    <AppShell
      title="Agents"
      subtitle="Built-in agent profiles and user-configured Demo or Live agents"
      actions={
        <>
          <button type="button" className="btn btn-ghost" onClick={loadAgents}>
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
          <Link to="/agents/new" className="btn btn-primary">
            <Plus size={15} aria-hidden="true" />
            Add Agent
          </Link>
        </>
      }
    >
      {notice ? (
        <div
          className={`alert ${
            notice.type === 'error'
              ? 'alert-error'
              : notice.type === 'success'
                ? 'alert-success'
                : 'alert-info'
          }`}
          role="status"
        >
          <span>{notice.text}</span>
        </div>
      ) : null}

      <div className="card">
        <div className="toolbar">
          <div className="toolbar-grow" style={{ position: 'relative' }}>
            <Search
              size={15}
              style={{
                position: 'absolute',
                left: 11,
                top: '50%',
                transform: 'translateY(-50%)',
                color: 'var(--color-muted)',
              }}
              aria-hidden="true"
            />
            <input
              type="text"
              className="form-input"
              style={{ paddingLeft: 34 }}
              placeholder="Search agents by name, key, or description..."
              aria-label="Search agents"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <div style={{ minWidth: 140 }}>
            <select
              className="form-select"
              aria-label="Filter by mode"
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
            >
              <option value="">All Modes</option>
              <option value="DEMO">DEMO</option>
              <option value="LIVE">LIVE</option>
            </select>
          </div>

          <div style={{ minWidth: 165 }}>
            <select
              className="form-select"
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="">All Categories</option>
              <option value="General">General</option>
              <option value="Customer Support">Customer Support</option>
              <option value="Research">Research</option>
              <option value="Data Analysis">Data Analysis</option>
              <option value="Coding">Coding</option>
              <option value="Custom">Custom</option>
            </select>
          </div>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
            />
            Show archived
          </label>
        </div>
      </div>

      {loading ? (
        <LoadingState message="Loading configured agents..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadAgents} />
      ) : agents.length === 0 ? (
        <EmptyState
          icon={Bot}
          title="No agents match your filters"
          description="Try clearing the search filters or add a new custom agent."
          action={
            <Link to="/agents/new" className="btn btn-primary btn-sm">
              <Plus size={14} aria-hidden="true" />
              Add Agent
            </Link>
          }
        />
      ) : (
        <div className="grid grid-3">
          {agents.map((agent) => (
            <article key={agent.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>{agent.name}</h2>
                    {agent.is_builtin ? <span className="badge badge-neutral">Built-in</span> : null}
                  </div>
                  <div className="mono" style={{ fontSize: 11.5, color: 'var(--color-muted)', marginTop: 3 }}>
                    {agent.agent_key}
                  </div>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
                  <Badge status={agent.mode} />
                  {agent.is_archived ? (
                    <Badge status="ARCHIVED" />
                  ) : (
                    <Badge status={agent.is_active ? 'ACTIVE' : 'DISABLED'} />
                  )}
                </div>
              </div>

              <p style={{ margin: 0, fontSize: 13, color: 'var(--color-muted)', flex: 1 }}>
                {agent.description}
              </p>

              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: '1fr 1fr',
                  gap: 8,
                  padding: '10px 12px',
                  backgroundColor: 'var(--color-charcoal)',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--color-border)',
                  fontSize: 12,
                }}
              >
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Provider / Model</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>
                    {agent.mode === 'DEMO'
                      ? 'Local Demo Adapter'
                      : `${agent.provider} / ${agent.model_id || '—'}`}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Category</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{agent.category}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Eval Profile</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{agent.evaluation_profile_name}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Runs / Avg Score</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>
                    {agent.run_count} / {formatScore(agent.avg_eval_score)}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Success Rate</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{formatPercent(agent.success_rate)}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--color-muted)' }}>Avg Latency</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{formatDuration(agent.avg_latency_ms)}</div>
                </div>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {!agent.is_archived && agent.is_active ? (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => navigate(`/execute?agentId=${agent.id}`)}
                  >
                    <Play size={13} aria-hidden="true" />
                    Run
                  </button>
                ) : null}
                <Link to={`/agents/${agent.id}`} className="btn btn-ghost btn-sm">
                  <Eye size={13} aria-hidden="true" />
                  Details
                </Link>
                <Link to={`/agents/${agent.id}/edit`} className="btn btn-ghost btn-sm">
                  <Edit3 size={13} aria-hidden="true" />
                  Edit
                </Link>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  disabled={testingId === agent.id}
                  onClick={() => handleTestConnection(agent)}
                >
                  <Wifi size={13} aria-hidden="true" />
                  {testingId === agent.id ? 'Testing...' : 'Test'}
                </button>
                {!agent.is_archived ? (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleToggleActive(agent)}
                  >
                    <Power size={13} aria-hidden="true" />
                    {agent.is_active ? 'Disable' : 'Enable'}
                  </button>
                ) : null}
                {!agent.is_archived && !agent.is_builtin ? (
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => setArchiveTarget(agent)}
                  >
                    <Archive size={13} aria-hidden="true" />
                    Archive
                  </button>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(archiveTarget)}
        title="Archive Agent"
        onClose={() => setArchiveTarget(null)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setArchiveTarget(null)}>
              Cancel
            </button>
            <button type="button" className="btn btn-danger" onClick={handleConfirmArchive}>
              Confirm Archive
            </button>
          </>
        }
      >
        <p style={{ margin: 0, color: 'var(--color-muted)' }}>
          Archiving <strong style={{ color: 'var(--color-text)' }}>{archiveTarget?.name}</strong> disables new runs
          while preserving all historical runs, trace steps, and evaluation scores.
        </p>
      </Modal>
    </AppShell>
  )
}
