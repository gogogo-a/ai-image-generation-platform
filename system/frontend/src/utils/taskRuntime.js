const ACTIVE_STATUSES = ['processing', 'retrying']

export function hasRuntime(task) {
  const runtime = task?.runtime
  const items = runtime?.current_items || task?.generations?.flatMap((item) => item.runtime_items || []) || []
  return Boolean(runtime && (
    runtime.concurrency_limit > 0 ||
    runtime.attempt_count > 0 ||
    runtime.auto_retry_count > 0 ||
    items.length > 0
  ))
}

export function runItemStatusText(status) {
  const map = {
    queued: '排队中',
    processing: '处理中',
    retrying: '自动重试中',
    completed: '已完成',
    failed: '未完成',
    stopped: '已停止',
  }
  return map[status] || '等待中'
}

export function runItemStatusClass(status) {
  return {
    active: ACTIVE_STATUSES.includes(status),
    ready: status === 'completed',
    failed: ['failed', 'stopped'].includes(status),
  }
}

export function runtimeSummary(task) {
  const runtime = task?.runtime || {}
  const currentItems = runtime.current_items || []
  const activeItems = currentItems.filter((item) => ACTIVE_STATUSES.includes(item.status))
  const visibleActive = activeItems.length ? activeItems : currentItems.filter((item) => item.status === 'queued').slice(0, 3)
  const labels = visibleActive.map((item) => item.label).filter(Boolean).slice(0, 3)
  const parts = []
  if (runtime.concurrency_limit > 0) parts.push(`同时处理 ${runtime.concurrency_limit} 个`)
  if (runtime.active_workers > 0) parts.push(`正在处理 ${runtime.active_workers} 个`)
  if (runtime.auto_retry_count > 0) parts.push(`自动重试 ${runtime.auto_retry_count} 次`)
  return {
    parts,
    currentText: labels.length ? `当前：${labels.join('、')}` : '',
  }
}

export function runItemMeta(item) {
  const parts = []
  if (item.attempt_count > 0) parts.push(`第 ${item.attempt_count} 次尝试`)
  if (item.retry_count > 0) parts.push(`自动重试 ${item.retry_count} 次`)
  if (item.active_slot) parts.push(`处理位 ${item.active_slot}`)
  return parts.join(' · ')
}
