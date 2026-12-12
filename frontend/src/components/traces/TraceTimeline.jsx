import { Badge } from '../common/Badge'
import { formatDateTime, formatDuration } from '../../utils/formatters'

export function TraceTimeline({ steps }) {
  if (!steps || steps.length === 0) {
    return (
      <div style={{ color: 'var(--color-muted)', fontSize: 13 }}>
        No trace events recorded yet.
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {steps.map((step) => {
        const isError = step.status === 'FAILED' || step.event_type === 'ERROR'
        return (
          <div
            key={step.id || step.sequence_number}
            style={{
              border: `1px solid ${isError ? 'rgba(217, 128, 128, 0.5)' : 'var(--color-border)'}`,
              backgroundColor: isError ? 'rgba(217, 128, 128, 0.06)' : 'var(--color-charcoal)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 14px',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <span
                  className="mono"
                  style={{
                    fontSize: 12,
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
                {step.tool_name ? (
                  <span className="badge badge-purple mono">tool: {step.tool_name}</span>
                ) : null}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={{ fontSize: 12, color: 'var(--color-muted)' }}>
                  {formatDuration(step.duration_ms)}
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
              <span>Time: {formatDateTime(step.started_at)}</span>
            </div>
          </div>
        )
      })}
    </div>
  )
}
