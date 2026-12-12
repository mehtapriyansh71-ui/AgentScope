import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react'

export function LoadingState({ message = 'Loading data...' }) {
  return (
    <div className="state-block" role="status" aria-live="polite">
      <div className="state-block-icon">
        <Loader2 size={20} className="spin" aria-hidden="true" />
      </div>
      <p className="state-block-title">{message}</p>
    </div>
  )
}

export function EmptyState({ icon: Icon = Inbox, title, description, action }) {
  return (
    <div className="state-block">
      <div className="state-block-icon">
        <Icon size={20} aria-hidden="true" />
      </div>
      <h3 className="state-block-title">{title}</h3>
      {description ? <p className="state-block-text">{description}</p> : null}
      {action ? <div style={{ marginTop: 6 }}>{action}</div> : null}
    </div>
  )
}

export function ErrorState({ title = 'Unable to load data', message, onRetry }) {
  return (
    <div className="state-block" role="alert">
      <div className="state-block-icon" style={{ color: 'var(--color-error)' }}>
        <AlertTriangle size={20} aria-hidden="true" />
      </div>
      <h3 className="state-block-title">{title}</h3>
      {message ? <p className="state-block-text">{message}</p> : null}
      {onRetry ? (
        <button type="button" className="btn btn-ghost btn-sm" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" />
          Retry
        </button>
      ) : null}
    </div>
  )
}
