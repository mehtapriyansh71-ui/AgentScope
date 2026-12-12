import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FlaskConical,
  Loader2,
  PlayCircle,
  Radio,
  ShieldAlert,
  XCircle,
} from 'lucide-react'

const STATUS_MAP = {
  SUCCESS: { cls: 'badge-success', icon: CheckCircle2, label: 'Success' },
  FAILED: { cls: 'badge-error', icon: XCircle, label: 'Failed' },
  RUNNING: { cls: 'badge-info', icon: Loader2, label: 'Running', spin: true },
  QUEUED: { cls: 'badge-neutral', icon: Clock, label: 'Queued' },
  CANCELLED: { cls: 'badge-neutral', icon: XCircle, label: 'Cancelled' },
  SKIPPED: { cls: 'badge-neutral', icon: Clock, label: 'Skipped' },
  EVALUATED: { cls: 'badge-success', icon: CheckCircle2, label: 'Evaluated' },
  NEEDS_REVIEW: { cls: 'badge-gold', icon: AlertCircle, label: 'Needs Review' },
  NOT_APPLICABLE: { cls: 'badge-neutral', icon: ShieldAlert, label: 'Not Applicable' },
  DEMO: { cls: 'badge-purple', icon: FlaskConical, label: 'DEMO' },
  LIVE: { cls: 'badge-gold', icon: Radio, label: 'LIVE' },
  ACTIVE: { cls: 'badge-success', icon: PlayCircle, label: 'Active' },
  DISABLED: { cls: 'badge-neutral', icon: Clock, label: 'Disabled' },
  ARCHIVED: { cls: 'badge-neutral', icon: XCircle, label: 'Archived' },
  PASS: { cls: 'badge-success', icon: CheckCircle2, label: 'Pass' },
  FAIL: { cls: 'badge-error', icon: XCircle, label: 'Fail' },
}

export function Badge({ status, children, className = '' }) {
  const key = typeof status === 'string' ? status.toUpperCase() : ''
  const cfg = STATUS_MAP[key] || { cls: 'badge-neutral', icon: null, label: children || status }
  const Icon = cfg.icon
  return (
    <span className={`badge ${cfg.cls} ${className}`.trim()}>
      {Icon ? <Icon size={12} className={cfg.spin ? 'spin' : ''} aria-hidden="true" /> : null}
      <span>{children ?? cfg.label}</span>
    </span>
  )
}
