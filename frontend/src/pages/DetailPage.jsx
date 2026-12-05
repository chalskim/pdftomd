import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { downloadMarkdown, getJob } from '../api.js'
import { formatBytes, formatWhen } from '../format.js'
import StatusBadge from '../components/StatusBadge.jsx'

export default function DetailPage() {
  const { id } = useParams()
  const [job, setJob] = useState(null)
  const [tab, setTab] = useState('preview')
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState(null)
  const [actionError, setActionError] = useState(null)

  async function onDownload() {
    if (!job) return
    try {
      await downloadMarkdown(job.id, job.filename.replace(/\.pdf$/i, '') + '.md')
    } catch (e) {
      setActionError(e.message)
    }
  }

  const load = useCallback(async () => {
    try {
      const data = await getJob(id)
      setJob(data)
    } catch (e) {
      setError(e.message)
    }
  }, [id])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (!job) return
    if (job.status !== 'queued' && job.status !== 'processing') return
    const t = setInterval(load, 1500)
    return () => clearInterval(t)
  }, [job, load])

  async function copyMarkdown() {
    if (!job?.markdown) return
    try {
      await navigator.clipboard.writeText(job.markdown)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      /* ignore */
    }
  }

  if (error) {
    return (
      <div className="page">
        <Link to="/" className="backlink">
          ← 목록으로
        </Link>
        <div className="notice notice--error">{error}</div>
      </div>
    )
  }

  if (!job) {
    return (
      <div className="page">
        <div className="empty">
          <p>불러오는 중…</p>
        </div>
      </div>
    )
  }

  const stats = job.stats || {}
  const running = job.status === 'queued' || job.status === 'processing'

  return (
    <div className="page">
      <Link to="/" className="backlink">
        ← 목록으로
      </Link>

      <section className="detail-head">
        <div className="detail-head-main">
          <div className="detail-title-row">
            <h1 className="detail-title">{job.filename}</h1>
            <StatusBadge status={job.status} />
          </div>
          <div className="detail-sub">
            {formatBytes(job.size)} · {formatWhen(job.createdAt)} 생성
          </div>
        </div>
        <div className="detail-actions">
          <button
            className="btn btn--ghost"
            onClick={copyMarkdown}
            disabled={!job.markdown || running}
          >
            {copied ? '복사됨' : 'Markdown 복사'}
          </button>
          <button className="btn" onClick={onDownload} disabled={job.status !== 'done'}>
            .md 다운로드
          </button>
        </div>
      </section>

      {actionError && <div className="notice notice--error">다운로드 실패 · {actionError}</div>}

      {running && (
        <div className="notice notice--info">
          변환 중입니다… ({job.progress}%)
          <div className="progress progress--wide">
            <span style={{ width: `${job.progress}%` }} />
          </div>
        </div>
      )}

      {job.status === 'error' && (
        <div className="notice notice--error">변환 실패 · {job.error}</div>
      )}

      <div className="detail-grid">
        <div className="detail-main">
          <div className="tabs">
            <button
              className={tab === 'preview' ? 'is-active' : ''}
              onClick={() => setTab('preview')}
            >
              미리보기
            </button>
            <button
              className={tab === 'source' ? 'is-active' : ''}
              onClick={() => setTab('source')}
            >
              Markdown
            </button>
          </div>

          {tab === 'preview' ? (
            <article className="markdown-body">
              {job.markdown ? (
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {job.markdown}
                </ReactMarkdown>
              ) : (
                <p className="dim">표시할 내용이 없습니다.</p>
              )}
            </article>
          ) : (
            <pre className="markdown-source">{job.markdown || ''}</pre>
          )}
        </div>

        <aside className="detail-side">
          <div className="panel">
            <h3 className="panel-title">변환 결과</h3>
            <dl className="stat-list">
              <div>
                <dt>페이지</dt>
                <dd>{stats.pages ?? '—'}</dd>
              </div>
              <div>
                <dt>OCR 페이지</dt>
                <dd>{stats.ocrPages ?? 0}</dd>
              </div>
              <div>
                <dt>표</dt>
                <dd>{stats.tables ?? 0}</dd>
              </div>
              <div>
                <dt>글자 수</dt>
                <dd>{(stats.chars ?? 0).toLocaleString()}</dd>
              </div>
              <div>
                <dt>처리 시간</dt>
                <dd>{stats.seconds != null ? `${stats.seconds}s` : '—'}</dd>
              </div>
            </dl>
          </div>

          <div className={`panel ${job.warnings?.length ? 'panel--warn' : ''}`}>
            <h3 className="panel-title">
              경고 · 확인 필요
              {job.warnings?.length ? <span className="warn-chip">{job.warnings.length}</span> : null}
            </h3>
            {job.warnings?.length ? (
              <ul className="warn-list">
                {job.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            ) : (
              <p className="dim">없음</p>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
