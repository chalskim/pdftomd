const LABELS = {
  queued: '대기',
  processing: '변환 중',
  done: '완료',
  error: '실패',
}

export default function StatusBadge({ status }) {
  return (
    <span className={`badge badge--${status}`}>
      <i className="badge-dot" />
      {LABELS[status] || status}
    </span>
  )
}
