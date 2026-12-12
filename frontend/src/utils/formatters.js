export function formatDuration(ms) {
  if (ms === null || ms === undefined || Number.isNaN(Number(ms))) return '—'
  const n = Number(ms)
  if (n < 1000) return `${Math.round(n)} ms`
  return `${(n / 1000).toFixed(2)} s`
}

export function formatPercent(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—'
  return `${Number(val).toFixed(1)}%`
}

export function formatScore(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—'
  return `${Number(val).toFixed(1)}`
}

export function formatTokens(inputTokens, outputTokens) {
  const hasIn = inputTokens !== null && inputTokens !== undefined
  const hasOut = outputTokens !== null && outputTokens !== undefined
  if (!hasIn && !hasOut) return 'Not reported'
  const total = (hasIn ? Number(inputTokens) : 0) + (hasOut ? Number(outputTokens) : 0)
  return `${total.toLocaleString()} (${hasIn ? inputTokens : '?'} in / ${hasOut ? outputTokens : '?'} out)`
}

export function formatDateTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function truncateText(str, max = 72) {
  if (!str) return '—'
  if (str.length <= max) return str
  return `${str.slice(0, max - 1)}…`
}
