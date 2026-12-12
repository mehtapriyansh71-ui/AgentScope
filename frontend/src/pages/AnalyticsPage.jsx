import { useCallback, useEffect, useState } from 'react'
import { BarChart3, RefreshCw } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AppShell } from '../components/layout/AppShell'
import { Badge } from '../components/common/Badge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'
import { formatDuration, formatPercent, formatScore } from '../utils/formatters'

export function AnalyticsPage() {
  const [days, setDays] = useState('30')
  const [agentId, setAgentId] = useState('')
  const [agents, setAgents] = useState([])
  const [analytics, setAnalytics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetchData = useCallback(async () => {
    const [aList, data] = await Promise.all([
      api.listAgents({ include_archived: 'true' }),
      api.getAnalytics({
        days: Number(days) || 30,
        agent_id: agentId || undefined,
      }),
    ])
    return { agents: aList || [], data }
  }, [days, agentId])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchData()
      setAgents(res.agents)
      setAnalytics(res.data)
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
          setAgents(res.agents)
          setAnalytics(res.data)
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
  const series = analytics?.series || []
  const agentPerf = analytics?.agent_performance || []
  const hasTokenData = agentPerf.some((a) => a.reported_total_tokens !== null)

  return (
    <AppShell
      title="Analytics"
      subtitle="Trends across run volume, success/failure rates, latency, and evaluation quality"
      actions={
        <>
          <select
            className="form-select"
            style={{ width: 'auto' }}
            aria-label="Select date window"
            value={days}
            onChange={(e) => setDays(e.target.value)}
          >
            <option value="1">Last 24 hours</option>
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
          </select>

          <select
            className="form-select"
            style={{ width: 'auto' }}
            aria-label="Filter by agent"
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
          >
            <option value="">All Agents</option>
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>

          <button type="button" className="btn btn-ghost" onClick={loadData}>
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        </>
      }
    >
      {loading ? (
        <LoadingState message="Computing analytics..." />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !summary || summary.total_runs === 0 ? (
        <EmptyState
          icon={BarChart3}
          title="No analytics data in this filter range"
          description="Execute tasks in Run Agent or Evaluation Lab to generate real trend metrics."
        />
      ) : (
        <>
          <div className="grid grid-4">
            <div className="stat-card">
              <div className="stat-label">Runs in Window</div>
              <div className="stat-value">{summary.total_runs}</div>
              <div className="stat-hint">{summary.terminal_runs} terminal</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Success / Failure Rate</div>
              <div className="stat-value" style={{ fontSize: 22 }}>
                {formatPercent(summary.success_rate)} / {formatPercent(summary.failure_rate)}
              </div>
              <div className="stat-hint">Denominator excludes queued/running</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Mean Latency</div>
              <div className="stat-value">{formatDuration(summary.avg_latency_ms)}</div>
              <div className="stat-hint">Across completed runs</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Mean Eval Score</div>
              <div className="stat-value accent-gold">{formatScore(summary.avg_eval_score)}</div>
              <div className="stat-hint">{summary.evaluated_runs_count} evaluated</div>
            </div>
          </div>

          <div className="grid grid-2">
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Run &amp; Failure Trend</h2>
              </div>
              <div style={{ width: '100%', height: 250 }}>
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
                    <Bar dataKey="successful_runs" name="Success" fill="#6B587B" />
                    <Bar dataKey="failed_runs" name="Failed" fill="#D98080" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Evaluation Score &amp; Latency Trend</h2>
              </div>
              <div style={{ width: '100%', height: 250 }}>
                <ResponsiveContainer>
                  <LineChart data={series}>
                    <CartesianGrid stroke="#514956" strokeDasharray="3 3" />
                    <XAxis dataKey="bucket" stroke="#B9B1BE" fontSize={12} />
                    <YAxis yAxisId="left" domain={[0, 100]} stroke="#F2C14E" fontSize={12} />
                    <YAxis yAxisId="right" orientation="right" stroke="#8EABC7" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#35313A',
                        border: '1px solid #514956',
                        color: '#F4F0F5',
                      }}
                    />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="avg_eval_score"
                      name="Avg Eval Score"
                      stroke="#F2C14E"
                      strokeWidth={2}
                      connectNulls={false}
                      dot={{ r: 4 }}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="avg_latency_ms"
                      name="Avg Latency (ms)"
                      stroke="#8EABC7"
                      strokeWidth={2}
                      connectNulls={false}
                      dot={{ r: 4 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Provider-Reported Token Usage by Agent</h2>
                <p className="card-desc">
                  Only actual provider-reported token counts are plotted; Demo runs do not fabricate token usage.
                </p>
              </div>
            </div>
            {!hasTokenData ? (
              <div className="alert alert-info">
                <span>
                  Token usage is <strong>Not reported</strong> for the runs in this filter window (all runs used Demo mode or providers that did not return usage metadata).
                </span>
              </div>
            ) : (
              <div style={{ width: '100%', height: 230 }}>
                <ResponsiveContainer>
                  <BarChart
                    data={agentPerf
                      .filter((a) => a.reported_total_tokens !== null)
                      .map((a) => ({ name: a.name, tokens: a.reported_total_tokens }))}
                  >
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
                    <Bar dataKey="tokens" name="Reported Tokens" fill="#F2C14E" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Per-Agent Breakdown</h2>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Agent</th>
                    <th>Mode</th>
                    <th>Runs</th>
                    <th>Success</th>
                    <th>Failed</th>
                    <th>Success Rate</th>
                    <th>Avg Latency</th>
                    <th>Avg Eval Score</th>
                    <th>Reported Tokens</th>
                  </tr>
                </thead>
                <tbody>
                  {agentPerf.map((a) => (
                    <tr key={a.agent_id}>
                      <td style={{ fontWeight: 600 }}>{a.name}</td>
                      <td>
                        <Badge status={a.mode} />
                      </td>
                      <td>{a.total_runs}</td>
                      <td>{a.successful_runs}</td>
                      <td>{a.failed_runs}</td>
                      <td>{formatPercent(a.success_rate)}</td>
                      <td>{formatDuration(a.avg_latency_ms)}</td>
                      <td style={{ fontWeight: 700, color: 'var(--color-gold)' }}>
                        {formatScore(a.avg_eval_score)}
                      </td>
                      <td>
                        {a.reported_total_tokens !== null
                          ? a.reported_total_tokens.toLocaleString()
                          : 'Not reported'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </AppShell>
  )
}
