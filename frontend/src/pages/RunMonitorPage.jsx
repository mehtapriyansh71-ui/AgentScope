import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Activity, ChevronLeft, ChevronRight, Play, RefreshCw, Search } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'
import {
  formatDateTime,
  formatDuration,
  formatTokens,
  truncateText,
} from '../utils/formatters'

const PAGE_SIZE = 20

export function RunMonitorPage() {
  const navigate = useNavigate()
  const [runs, setRuns] = useState([])
  const [total, setTotal] = useState(0)
  const [agents, setAgents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [search, setSearch] = useState('')
  const [agentId, setAgentId] = useState('')
  const [status, setStatus] = useState('')
  const [mode, setMode] = useState('')
  const [days, setDays] = useState('')
  const [sort, setSort] = useState('newest')
  const [offset, setOffset] = useState(0)

  const fetchRuns = useCallback(async () => {
    const [runResp, agentList] = await Promise.all([
      api.listRuns({
        search: search || undefined,
        agent_id: agentId || undefined,
        status: status || undefined,
        mode: mode || undefined,
        days: days || undefined,
        sort,
        limit: PAGE_SIZE,
        offset,
      }),
      api.listAgents({ include_archived: 'true' }),
    ])
    return {
      items: runResp?.items || [],
      total: runResp?.total || 0,
      agents: agentList || [],
    }
  }, [search, agentId, status, mode, days, sort, offset])

  const loadRuns = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchRuns()
      setRuns(res.items)
      setTotal(res.total)
      setAgents(res.agents)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchRuns])

  useEffect(() => {
    let active = true
    fetchRuns()
      .then((res) => {
        if (active) {
          setRuns(res.items)
          setTotal(res.total)
          setAgents(res.agents)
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
  }, [fetchRuns])

  const resetAndSet = (setter) => (e) => {
    setOffset(0)
    setter(e.target.value)
  }

  return (
    <AppShell
      title="Run Monitor"
      subtitle="Search, filter, and inspect every agent execution stored in AgentScope"
      actions={
        <>
          <button type="button" className="btn btn-ghost" onClick={loadRuns}>
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
          <Link to="/execute" className="btn btn-primary">
            <Play size={15} aria-hidden="true" />
            Run Agent
          </Link>
        </>
      }
    >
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
              placeholder="Search by run ID, task text, or agent..."
              aria-label="Search runs"
              value={search}
              onChange={resetAndSet(setSearch)}
            />
          </div>

          <select
            className="form-select"
            style={{ width: 'auto', minWidth: 150 }}
            aria-label="Filter by agent"
            value={agentId}
            onChange={resetAndSet(setAgentId)}
          >
            <option value="">All Agents</option>
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>

          <select
            className="form-select"
            style={{ width: 'auto', minWidth: 130 }}
            aria-label="Filter by status"
            value={status}
            onChange={resetAndSet(setStatus)}
          >
            <option value="">All Statuses</option>
            <option value="QUEUED">Queued</option>
            <option value="RUNNING">Running</option>
            <option value="SUCCESS">Success</option>
            <option value="FAILED">Failed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>

          <select
            className="form-select"
            style={{ width: 'auto', minWidth: 115 }}
            aria-label="Filter by mode"
            value={mode}
            onChange={resetAndSet(setMode)}
          >
            <option value="">All Modes</option>
            <option value="DEMO">DEMO</option>
            <option value="LIVE">LIVE</option>
          </select>

          <select
            className="form-select"
            style={{ width: 'auto', minWidth: 120 }}
            aria-label="Filter by date range"
            value={days}
            onChange={resetAndSet(setDays)}
          >
            <option value="">All Time</option>
            <option value="1">Last 24h</option>
            <option value="7">Last 7d</option>
            <option value="30">Last 30d</option>
          </select>

          <select
            className="form-select"
            style={{ width: 'auto', minWidth: 155 }}
            aria-label="Sort runs"
            value={sort}
            onChange={resetAndSet(setSort)}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="duration_desc">Slowest first</option>
            <option value="duration_asc">Fastest first</option>
          </select>
        </div>
      </div>

      {loading ? (
        <LoadingState message="Loading run history..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadRuns} />
      ) : runs.length === 0 ? (
        <EmptyState
          icon={Activity}
          title="No runs found"
          description="Execute a task on any agent or adjust your active filters."
          action={
            <Link to="/execute" className="btn btn-primary btn-sm">
              <Play size={14} aria-hidden="true" />
              Run Agent
            </Link>
          }
        />
      ) : (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div className="table-wrap" style={{ border: 'none', borderRadius: 0 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Agent</th>
                  <th>Provider / Model</th>
                  <th>Task Summary</th>
                  <th>Mode</th>
                  <th>Status</th>
                  <th>Duration</th>
                  <th>Token Usage</th>
                  <th>Evaluation</th>
                  <th>Timestamp</th>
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
                    <td style={{ fontWeight: 600 }}>{r.agent_name}</td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {r.mode_snapshot === 'DEMO'
                        ? 'Demo handler'
                        : `${r.provider_snapshot} / ${r.model_snapshot || '—'}`}
                    </td>
                    <td>{truncateText(r.task_input, 48)}</td>
                    <td>
                      <Badge status={r.mode_snapshot} />
                    </td>
                    <td>
                      <Badge status={r.status} />
                    </td>
                    <td>{formatDuration(r.duration_ms)}</td>
                    <td style={{ color: r.input_tokens == null ? 'var(--color-muted)' : 'var(--color-text)' }}>
                      {formatTokens(r.input_tokens, r.output_tokens)}
                    </td>
                    <td>
                      {r.latest_evaluation ? (
                        r.latest_evaluation.overall_score !== null ? (
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                              {r.latest_evaluation.overall_score}
                            </span>
                            <Badge status={r.latest_evaluation.passed ? 'PASS' : 'FAIL'} />
                          </div>
                        ) : (
                          <Badge status={r.latest_evaluation.status} />
                        )
                      ) : (
                        '—'
                      )}
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '12px 16px',
              borderTop: '1px solid var(--color-border)',
              fontSize: 12.5,
              color: 'var(--color-muted)',
            }}
          >
            <span>
              Showing {offset + 1}–{Math.min(offset + runs.length, total)} of {total} runs
            </span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                <ChevronLeft size={14} aria-hidden="true" />
                Previous
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={offset + runs.length >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
                <ChevronRight size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  )
}
