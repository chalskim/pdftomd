import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  deleteBatch,
  downloadBatch,
  downloadMarkdown,
  getHealth,
  listJobs,
  uploadJobs,
} from '../api.js'
import { formatBytes, formatWhen } from '../format.js'
import StatusBadge from '../components/StatusBadge.jsx'

export default function ListPage() {
  const [jobs, setJobs] = useState([])
  const [langs, setLangs] = useState(['eng'])
  const [ocrLang, setOcrLang] = useState('eng')
  const [ocrMode, setOcrMode] = useState('auto')
  const [selected, setSelected] = useState(() => new Set())
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null)
  const fileRef = useRef(null)

  const langOptions = useMemo(() => {
    const opts = []
    if (langs.includes('kor')) opts.push({ v: 'kor', label: '한국어' })
    if (langs.includes('kor') && langs.includes('eng'))
      opts.push({ v: 'kor+eng', label: '한국어 + 영어' })
    if (langs.includes('eng')) opts.push({ v: 'eng', label: '영어' })
    return opts.length ? opts : [{ v: 'eng', label: '영어' }]
  }, [langs])

  const refresh = useCallback(async () => {
    try {
      const data = await listJobs()
      setJobs(data.jobs)
    } catch (e) {
      setNotice({ kind: 'error', text: e.message })
    }
  }, [])

  useEffect(() => {
    ;(async () => {
      try {
        const h = await getHealth()
        setLangs(h.ocrLangs)
        if (h.ocrLangs.includes('kor')) setOcrLang('kor')
        else if (h.ocrLangs.length) setOcrLang(h.ocrLangs[0])
      } catch {
        /* ignore */
      }
      refresh()
    })()
  }, [refresh])

  const active = jobs.some((j) => j.status === 'queued' || j.status === 'processing')
  useEffect(() => {
    if (!active) return
    const t = setInterval(refresh, 1500)
    return () => clearInterval(t)
  }, [active, refresh])

  async function handleFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) =>
      f.name.toLowerCase().endsWith('.pdf'),
    )
    if (!files.length) {
      setNotice({ kind: 'error', text: 'PDF 파일만 업로드할 수 있습니다.' })
      return
    }
    setBusy(true)
    setNotice(null)
    try {
      await uploadJobs(files, { ocrLang, ocrMode })
      await refresh()
      setNotice({ kind: 'ok', text: `${files.length}개 파일의 변환을 시작했습니다.` })
    } catch (e) {
      setNotice({ kind: 'error', text: e.message })
    } finally {
      setBusy(false)
    }
  }

  function onDrop(e) {
    e.preventDefault()
    setDrag(false)
    handleFiles(e.dataTransfer.files)
  }

  const toggle = (id) =>
    setSelected((prev) => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })

  const allSelected = jobs.length > 0 && jobs.every((j) => selected.has(j.id))
  const toggleAll = () =>
    setSelected(allSelected ? new Set() : new Set(jobs.map((j) => j.id)))

  async function onBatchDownload() {
    const ids = jobs
      .filter((j) => selected.has(j.id) && j.status === 'done')
      .map((j) => j.id)
    if (!ids.length) {
      setNotice({ kind: 'error', text: '완료된 항목을 선택하세요.' })
      return
    }
    try {
      await downloadBatch(ids)
    } catch (e) {
      setNotice({ kind: 'error', text: e.message })
    }
  }

  async function onDownload(job) {
    try {
      await downloadMarkdown(job.id, job.filename.replace(/\.pdf$/i, '') + '.md')
    } catch (e) {
      setNotice({ kind: 'error', text: e.message })
    }
  }

  async function onBatchDelete() {
    const ids = [...selected]
    if (!ids.length) {
      setNotice({ kind: 'error', text: '삭제할 항목을 선택하세요.' })
      return
    }
    if (!window.confirm(`선택한 ${ids.length}개 항목을 삭제할까요?`)) return
    try {
      await deleteBatch(ids)
      setSelected(new Set())
      await refresh()
    } catch (e) {
      setNotice({ kind: 'error', text: e.message })
    }
  }

  return (
    <div className="page">
      <section className="masthead">
        <div>
          <p className="eyebrow">Convert · 판독 · 조판</p>
          <h1 className="page-title">
            PDF 를 <em>Markdown</em> 으로
          </h1>
          <p className="page-lead">
            PDF 를 올리면 제목 · 문단 · 리스트 · 표를 구조화된 Markdown 으로 바꿉니다.
            스캔 문서는 자동으로 OCR 처리합니다.
          </p>
        </div>
      </section>

      <section
        className={`dropzone ${drag ? 'is-drag' : ''} ${busy ? 'is-busy' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
        onClick={() => fileRef.current?.click()}
      >
        <input
          ref={fileRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(e) => {
            handleFiles(e.target.files)
            e.target.value = ''
          }}
        />
        <div className="dropzone-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24">
            <path d="M12 16V4M7 9l5-5 5 5M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
          </svg>
        </div>
        <div className="dropzone-text">
          <strong>{busy ? '업로드 중…' : 'PDF 파일을 끌어다 놓기'}</strong>
          <span>또는 클릭해서 선택 · 여러 파일 동시 업로드</span>
        </div>
        <div className="dropzone-settings" onClick={(e) => e.stopPropagation()}>
          <label>
            <span>OCR 언어</span>
            <select value={ocrLang} onChange={(e) => setOcrLang(e.target.value)}>
              {langOptions.map((o) => (
                <option key={o.v} value={o.v}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>OCR 범위</span>
            <select value={ocrMode} onChange={(e) => setOcrMode(e.target.value)}>
              <option value="auto">스캔 페이지만</option>
              <option value="always">모든 페이지</option>
              <option value="off">사용 안 함</option>
            </select>
          </label>
        </div>
      </section>

      {notice && (
        <div className={`notice notice--${notice.kind}`}>
          {notice.text}
          <button className="notice-close" onClick={() => setNotice(null)} aria-label="닫기">
            ×
          </button>
        </div>
      )}

      <section className="manifest">
        <div className="manifest-bar">
          <div className="manifest-title">
            <h2>변환 목록</h2>
            <span className="count">{jobs.length}건</span>
          </div>
          <div className="manifest-actions">
            <button className="btn" onClick={onBatchDownload} disabled={!selected.size}>
              선택 다운로드 (.zip)
            </button>
            <button
              className="btn btn--ghost"
              onClick={onBatchDelete}
              disabled={!selected.size}
            >
              선택 삭제
            </button>
            <button className="btn btn--ghost" onClick={refresh}>
              새로고침
            </button>
          </div>
        </div>

        {jobs.length === 0 ? (
          <div className="empty">
            <p>아직 변환한 문서가 없습니다.</p>
            <span>위 영역에 PDF 를 올려 시작하세요.</span>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th className="col-check">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={toggleAll}
                      aria-label="전체 선택"
                    />
                  </th>
                  <th>파일</th>
                  <th>상태</th>
                  <th>결과</th>
                  <th className="col-warn">경고</th>
                  <th className="col-ops">작업</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job, i) => (
                  <tr
                    key={job.id}
                    className={selected.has(job.id) ? 'is-selected' : ''}
                    style={{ animationDelay: `${Math.min(i * 28, 320)}ms` }}
                  >
                    <td className="col-check">
                      <input
                        type="checkbox"
                        checked={selected.has(job.id)}
                        onChange={() => toggle(job.id)}
                        aria-label={`${job.filename} 선택`}
                      />
                    </td>
                    <td>
                      <Link to={`/jobs/${job.id}`} className="file-link">
                        {job.filename}
                      </Link>
                      <div className="file-meta">
                        {formatBytes(job.size)} · {formatWhen(job.createdAt)}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={job.status} />
                      {job.status === 'processing' && (
                        <div className="progress">
                          <span style={{ width: `${job.progress}%` }} />
                        </div>
                      )}
                      {job.status === 'error' && job.error && (
                        <div className="row-error" title={job.error}>
                          {job.error}
                        </div>
                      )}
                    </td>
                    <td className="col-result">
                      {job.status === 'done' ? (
                        <>
                          <span>
                            {job.pages}페이지
                            <i>/</i>표 {job.tables}
                          </span>
                          {job.ocrPages > 0 && (
                            <span className="tag-ocr">OCR {job.ocrPages}</span>
                          )}
                        </>
                      ) : (
                        <span className="dim">—</span>
                      )}
                    </td>
                    <td className="col-warn">
                      {job.warningCount > 0 ? (
                        <span className="warn-chip">{job.warningCount}</span>
                      ) : (
                        <span className="dim">—</span>
                      )}
                    </td>
                    <td className="col-ops">
                      <div className="ops">
                        {job.status === 'done' && (
                          <button className="btn btn--sm" onClick={() => onDownload(job)}>
                            .md
                          </button>
                        )}
                        <Link className="btn btn--sm btn--ghost" to={`/jobs/${job.id}`}>
                          보기
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
