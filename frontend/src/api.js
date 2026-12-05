const BASE = '/api'

async function toJson(res) {
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      detail = data.detail || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return res.json()
}

export const getHealth = () => fetch(`${BASE}/health`).then(toJson)
export const listJobs = () => fetch(`${BASE}/jobs`).then(toJson)
export const getJob = (id) => fetch(`${BASE}/jobs/${id}`).then(toJson)
export const getMarkdown = (id) =>
  fetch(`${BASE}/jobs/${id}/markdown`).then((r) => r.text())

export async function uploadJobs(files, { ocrLang, ocrMode }) {
  const fd = new FormData()
  for (const f of files) fd.append('files', f)
  fd.append('ocrLang', ocrLang)
  fd.append('ocrMode', ocrMode)
  return fetch(`${BASE}/jobs`, { method: 'POST', body: fd }).then(toJson)
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  if ('download' in a) {
    a.href = url
    a.download = filename
    a.rel = 'noopener'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
  } else {
    window.open(url, '_blank')
  }
}

function saveUrl(url, filename) {
  const a = document.createElement('a')
  a.href = url
  a.rel = 'noopener'
  if (filename && 'download' in a) a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
}

export async function downloadMarkdown(id, filename) {
  const url = `${BASE}/jobs/${id}/download`
  const name = filename || `${id}.md`
  try {
    const res = await fetch(url)
    if (!res.ok) throw new Error('다운로드 실패')
    saveBlob(await res.blob(), name)
  } catch {
    saveUrl(url, name)
  }
}

export async function downloadBatch(ids) {
  const res = await fetch(`${BASE}/jobs/download`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  })
  if (!res.ok) {
    let detail = '다운로드 실패'
    try {
      detail = (await res.json()).detail || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  saveBlob(await res.blob(), 'pdftomd_markdown.zip')
}

export async function deleteBatch(ids) {
  return fetch(`${BASE}/jobs/delete`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  }).then(toJson)
}
