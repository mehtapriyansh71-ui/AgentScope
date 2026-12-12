import { Badge } from '../common/Badge'
import { formatDateTime, formatDuration } from '../../utils/formatters'

function groupStepsBySpan(steps) {
  const groups = []
  const bySpan = new Map()

  for (const step of steps) {
    if (step.span_id) {
      if (!bySpan.has(step.span_id)) {
        const grp = { key: step.span_id, span_id: step.span_id, items: [step] }
        bySpan.set(step.span_id, grp)
        groups.push(grp)
      } else {
        bySpan.get(step.span_id).items.push(step)
      }
    } else {
      groups.push({ key: `step-${step.id || step.sequence_number}`, span_id: null, items: [step] })
    }
  }
  return groups
}

export function TraceTimeline({ steps }) {
  if (!steps || steps.length === 0) {
    return (
      <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
        No execution events recorded yet.
      </div>
    )
  }

  const groups = groupStepsBySpan(steps)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {groups.map((group) => {
        const isPaired = group.items.length > 1
        const latest = group.items[group.items.length - 1]
        const isError = group.items.some((s) => s.status === 'FAILED' || s.event_type === 'ERROR')

        return (
          <div
            key={group.key}
            style={{
              border: `1px solid ${isError ? 'rgba(217, 128, 128, 0.5)' : 'var(--color-border)'}`,
              backgroundColor: isError ? 'rgba(217, 128, 128, 0.06)' : 'var(--color-charcoal)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 14px',
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
            }}
          >
            {isPaired ? (
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 8,
                  paddingBottom: 8,
                  borderBottom: '1px solid var(--color-border)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span className="badge badge-neutral mono">span: {group.span_id}</span>
                  <span style={{ fontWeight: 700, fontSize: 13 }}>{latest.step_name}</span>
                  {latest.tool_name ? (
                    <span className="badge badge-purple mono">tool: {latest.tool_name}</span>
                  ) : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span style={{ fontSize: 12, color: 'var(--color-muted)' }}>
                    {formatDuration(latest.duration_ms)}
                  </span>
                  <Badge status={latest.status} />
                </div>
              </div>
            ) : null}

            {group.items.map((step) => (
              <div
                key={step.id || step.sequence_number}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 6,
                  paddingLeft: isPaired ? 10 : 0,
                  borderLeft: isPaired ? '2px solid var(--color-border-strong)' : 'none',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span
                      className="mono"
                      style={{
                        fontSize: 11.5,
                        fontWeight: 700,
                        color: 'var(--color-gold)',
                        backgroundColor: 'var(--color-gold-bg)',
                        padding: '2px 8px',
                        borderRadius: 'var(--radius-pill)',
                      }}
                    >
                      #{step.sequence_number}
                    </span>
                    <span className="mono" style={{ fontSize: 12, color: '#dccde8', fontWeight: 600 }}>
                      {step.event_type}
                    </span>
                    <span style={{ fontWeight: 600 }}>{step.step_name}</span>
                    {!isPaired && step.tool_name ? (
                      <span className="badge badge-purple mono">tool: {step.tool_name}</span>
                    ) : null}
                    {!isPaired && step.span_id ? (
                      <span className="mono" style={{ fontSize: 11, color: 'var(--color-muted)' }}>
                        [{step.span_id}]
                      </span>
                    ) : null}
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ fontSize: 12, color: 'var(--color-muted)' }}>
                      {step.status === 'RUNNING' ? 'In progress' : formatDuration(step.duration_ms)}
                    </span>
                    <Badge status={step.status} />
                  </div>
                </div>

                {step.input_summary ? (
                  <div style={{ fontSize: 12.5 }}>
                    <span style={{ color: 'var(--color-muted)', fontWeight: 600 }}>Input: </span>
                    <span className="mono" style={{ fontSize: 12 }}>{step.input_summary}</span>
                  </div>
                ) : null}

                {step.output_summary ? (
                  <div style={{ fontSize: 12.5 }}>
                    <span style={{ color: 'var(--color-muted)', fontWeight: 600 }}>Output: </span>
                    <span>{step.output_summary}</span>
                  </div>
                ) : null}

                {step.error_message ? (
                  <div style={{ fontSize: 12.5, color: 'var(--color-error)' }}>
                    <strong>{step.error_code || 'ERROR'}:</strong> {step.error_message}
                  </div>
                ) : null}

                <div style={{ fontSize: 11.5, color: 'var(--color-muted)', display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                  <span>Type: {step.step_type}</span>
                  <span>Started: {formatDateTime(step.started_at)}</span>
                  {step.completed_at ? <span>Completed: {formatDateTime(step.completed_at)}</span> : null}
                </div>
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}
