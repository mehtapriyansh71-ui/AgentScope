import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Activity, Bot, Play, Plus, RefreshCw } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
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

export function OverviewPage() {
  const navigate = useNavigate()
  const [days, setDays] = useState('')
  const [agentId, setAgentId] = useState('')

  const [analytics, setAnalytics] = useState(null)
  const [recentRuns, setRecentRuns] = useState([])
  const [allAgents, setAllAgents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetchData = useCallback(async () => {
    const [anData, runData, agentData] = await Promise.all([
      api.getAnalytics({
        days: days || undefined,
        agent_id: agentId || undefined,
      }),
      api.listRuns({
        days: days || undefined,
        agent_id: agentId || undefined,
        limit: 8,
      }),
      api.listAgents(),
    ])
    return {
      anData,
      recentRuns: runData?.items || [],
      allAgents: agentData || [],
    }
  }, [days, agentId])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchData()
      setAnalytics(res.anData)
      setRecentRuns(res.recentRuns)
      setAllAgents(res.allAgents)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fetchData])

  useEffect(() => {
    let active = true
    fetchData()
      .then((res) => {
        if (active) {
          setAnalytics(res.anData)
          setRecentRuns(res.recentRuns)
          setAllAgents(res.allAgents)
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
  }, [fetchData])

  const summary = analytics?.summary
  const agentPerf = analytics?.agent_performance || []
  const series = analytics?.series || []

  const distData = summary
    ? [
        { name: 'Success', value: summary.successful_runs, color: '#75B798' },
        { name: 'Failed', value: summary.failed_runs, color: '#D98080' },
        { name: 'Cancelled', value: summary.cancelled_runs, color: '#8EABC7' },
      ].filter((d) => d.value > 0)
    : []

  const latencyChartData = agentPerf
    .filter((a) => a.avg_latency_ms !== null && a.avg_latency_ms !== undefined)
    .map((a) => ({
      name: a.name,
      latency: a.avg_latency_ms,
    }))

  const evalChartData = agentPerf
    .filter((a) => a.avg_eval_score !== null && a.avg_eval_score !== undefined)
    .map((a) => ({
      name: a.name,
      evalScore: a.avg_eval_score,
    }))

  return (
    <AppShell
      title="Overview"
      subtitle="Cross-agent operational telemetry, trace coverage, and evaluation metrics"
      actions={
        <>
          <select
            className="form-select"
            style={{ width: 'auto' }}
            aria-label="Filter by time range"
            value={days}
            onChange={(e) => setDays(e.target.value)}
          >
            <option value="">All Time</option>
            <option value="1">Last 24 hours</option>
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="365">Last 365 days</option>
          </select>

          <select
            className="form-select"
            style={{ width: 'auto' }}
            aria-label="Filter by agent"
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
          >
            <option value="">All Agents</option>
            {allAgents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>

          <button type="button" className="btn btn-ghost" onClick={loadData}>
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
      {loading ? (
        <LoadingState message="Calculating dashboard metrics from stored runs..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : summary ? (
        <>
          <div className="grid grid-4">
            <div className="stat-card">
              <div className="stat-label">Total Runs</div>
              <div className="stat-value">{summary.total_runs}</div>
              <div className="stat-hint">
                {summary.demo_run_count} DEMO • {summary.live_run_count} LIVE
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Success Rate</div>
              <div className="stat-value" style={{ color: 'var(--color-success)' }}>
                {formatPercent(summary.success_rate)}
              </div>
              <div className="stat-hint">
                {summary.successful_runs} passed / {summary.failed_runs} failed ({summary.terminal_runs} terminal)
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Average Latency</div>
              <div className="stat-value">{formatDuration(summary.avg_latency_ms)}</div>
              <div className="stat-hint">Mean terminal run duration</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Average Eval Score</div>
              <div className="stat-value accent-gold">{formatScore(summary.avg_eval_score)}</div>
              <div className="stat-hint">
                {summary.evaluated_runs_count} evaluated runs (Standard v1)
              </div>
            </div>
          </div>

          <div className="grid grid-2">
            <div className="stat-card">
              <div className="stat-label">Active Agents</div>
              <div className="stat-value">{summary.active_agents_count}</div>
              <div className="stat-hint">Built-in &amp; custom agents ready to execute</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Provider-Reported Token Usage</div>
              <div className="stat-value" style={{ fontSize: 20 }}>
                {summary.reported_total_tokens !== null
                  ? `${summary.reported_total_tokens.toLocaleString()} tokens`
                  : 'Not reported'}
              </div>
              <div className="stat-hint">
                {summary.reported_total_tokens !== null
                  ? `${summary.reported_input_tokens ?? 0} input / ${summary.reported_output_tokens ?? 0} output`
                  : 'Demo runs do not fabricate token counts'}
              </div>
            </div>
          </div>

          {summary.total_runs === 0 ? (
            <EmptyState
              icon={Activity}
              title="No runs recorded yet"
              description="Your built-in GPT Agent, Claude Agent, and Gemini Agent profiles are ready. Execute a task or run an evaluation suite to populate real metrics and charts."
              action={
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                  <Link to="/execute" className="btn btn-primary btn-sm">
                    <Play size={14} aria-hidden="true" />
                    Run an Agent
                  </Link>
                  <Link to="/agents/new" className="btn btn-secondary btn-sm">
                    <Plus size={14} aria-hidden="true" />
                    Add Custom Agent
                  </Link>
                </div>
              }
            />
          ) : (
            <div className="grid grid-2">
              <div className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">Runs Over Time</h2>
                    <p className="card-desc">Daily successful vs failed executions</p>
                  </div>
                </div>
                <div style={{ width: '100%', height: 220 }}>
                  <ResponsiveContainer>
                    <BarChart data={series}>
                      <CartesianGrid stroke="#514956" strokeDasharray="3 3" />
                      <XAxis dataKey="bucket" stroke="#B9B1BE" fontSize={12} />
                      <YAxis allowDecimals={false} stroke="#B9B1BE" fontSize={12} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#35313A',
                          border: '1px solid #514956',
                          color: '#F4F0F5',
                        }}
                      />
                      <Bar dataKey="successful_runs" name="Success" stackId="a" fill="#6B587B" />
                      <Bar dataKey="failed_runs" name="Failed" stackId="a" fill="#D98080" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">Outcome Distribution</h2>
                    <p className="card-desc">Terminal run status breakdown</p>
                  </div>
                </div>
                <div style={{ width: '100%', height: 220 }}>
                  {distData.length === 0 ? (
                    <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>No terminal runs yet.</div>
                  ) : (
                    <ResponsiveContainer>
                      <PieChart>
                        <Pie
                          data={distData}
                          dataKey="value"
                          nameKey="name"
                          cx="50%"
                          cy="50%"
                          innerRadius={52}
                          outerRadius={82}
                          paddingAngle={3}
                        >
                          {distData.map((entry) => (
                            <Cell key={entry.name} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#35313A',
                            border: '1px solid #514956',
                            color: '#F4F0F5',
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">Average Latency by Agent (ms)</h2>
                    <p className="card-desc">
                      End-to-end measured duration ({latencyChartData.length}/{agentPerf.length} agents with runs)
                    </p>
                  </div>
                </div>
                {latencyChartData.length === 0 ? (
                  <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                    No measured latencies in this filter window.
                  </div>
                ) : (
                  <div style={{ width: '100%', height: 220 }}>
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
                        <Bar dataKey="latency" name="Avg Latency (ms)" fill="#6B587B" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">Average Evaluation Score by Agent</h2>
                    <p className="card-desc">
                      Evaluated runs only ({evalChartData.length}/{agentPerf.length} agents scored)
                    </p>
                  </div>
                </div>
                {evalChartData.length === 0 ? (
                  <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
                    No evaluated scores yet in this filter window.
                  </div>
                ) : (
                  <div style={{ width: '100%', height: 220 }}>
                    <ResponsiveContainer>
                      <BarChart data={evalChartData}>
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
                        <Bar dataKey="evalScore" name="Avg Eval Score" fill="#F2C14E" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Agent Performance Overview</h2>
                <p className="card-desc">Live aggregation per configured agent</p>
              </div>
              <Link to="/agents" className="btn btn-ghost btn-sm">
                <Bot size={14} aria-hidden="true" />
                Manage Agents
              </Link>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Agent</th>
                    <th>Mode / Provider</th>
                    <th>Status</th>
                    <th>Total Runs</th>
                    <th>Success Rate</th>
                    <th>Avg Latency</th>
                    <th>Avg Eval Score</th>
                  </tr>
                </thead>
                <tbody>
                  {agentPerf.map((a) => (
                    <tr
                      key={a.agent_id}
                      className="clickable-row"
                      onClick={() => navigate(`/agents/${a.agent_id}`)}
                    >
                      <td style={{ fontWeight: 600 }}>{a.name}</td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <Badge status={a.mode} />
                          <span className="mono" style={{ fontSize: 12, color: 'var(--color-muted)' }}>
                            {a.mode === 'DEMO' ? 'demo' : `${a.provider}/${a.model_id}`}
                          </span>
                        </div>
                      </td>
                      <td>
                        <Badge status={a.is_active ? 'ACTIVE' : 'DISABLED'} />
                      </td>
                      <td>{a.total_runs}</td>
                      <td>{formatPercent(a.success_rate)}</td>
                      <td>{formatDuration(a.avg_latency_ms)}</td>
                      <td style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                        {formatScore(a.avg_eval_score)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {recentRuns.length > 0 ? (
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Recent Runs</h2>
                  <p className="card-desc">Latest executions across agents</p>
                </div>
                <Link to="/runs" className="btn btn-ghost btn-sm">
                  View All Runs
                </Link>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Run ID</th>
                      <th>Agent</th>
                      <th>Task Summary</th>
                      <th>Mode</th>
                      <th>Status</th>
                      <th>Duration</th>
                      <th>Tokens</th>
                      <th>Eval Score</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentRuns.map((r) => (
                      <tr
                        key={r.run_id}
                        className="clickable-row"
                        onClick={() => navigate(`/runs/${r.run_id}`)}
                      >
                        <td className="mono">{r.run_id}</td>
                        <td style={{ fontWeight: 600 }}>{r.agent_name}</td>
                        <td>{truncateText(r.task_input, 46)}</td>
                        <td>
                          <Badge status={r.mode_snapshot} />
                        </td>
                        <td>
                          <Badge status={r.status} />
                        </td>
                        <td>{formatDuration(r.duration_ms)}</td>
                        <td>{formatTokens(r.input_tokens, r.output_tokens)}</td>
                        <td>
                          {r.latest_evaluation?.overall_score != null ? (
                            <span style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                              {r.latest_evaluation.overall_score}
                            </span>
                          ) : (
                            <Badge status={r.latest_evaluation?.status || 'NEEDS_REVIEW'} />
                          )}
                        </td>
                        <td>{formatDateTime(r.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </>
      ) : null}
    </AppShell>
  )
}
