async function request(url, options = {}) {
  // FormData 上传由浏览器自动带 multipart boundary，不能手动设 Content-Type
  const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData
  const headers = isForm ? options.headers : { 'Content-Type': 'application/json', ...(options.headers || {}) }
  const response = await fetch(url, { ...options, headers })
  let data = null
  try {
    data = await response.json()
  } catch (error) {
    data = null
  }
  if (!response.ok) {
    const detail = data && data.detail
    let message = `请求失败（${response.status}）`
    if (typeof detail === 'string') {
      message = detail
    } else if (Array.isArray(detail) && detail.length) {
      message = detail.map((item) => item.msg || '').filter(Boolean).join('；') || message
    }
    const error = new Error(message)
    error.status = response.status
    if (
      response.status === 401 &&
      !url.startsWith('/api/auth/') &&
      typeof window !== 'undefined'
    ) {
      window.dispatchEvent(new Event('auth:unauthorized'))
    }
    throw error
  }
  return data
}

async function streamRequest(url, body, onEvent) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok || !response.body) {
    let data = null
    try {
      data = await response.json()
    } catch (error) {
      data = null
    }
    const detail = data && data.detail
    const message =
      typeof detail === 'string' ? detail : `请求失败（${response.status}）`
    const error = new Error(message)
    error.status = response.status
    if (response.status === 401 && typeof window !== 'undefined') {
      window.dispatchEvent(new Event('auth:unauthorized'))
    }
    throw error
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let sep
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const rawEvent = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const dataLine = rawEvent.split('\n').find((line) => line.startsWith('data: '))
      if (!dataLine) continue
      let event = null
      try {
        event = JSON.parse(dataLine.slice(6))
      } catch (error) {
        continue
      }
      onEvent(event)
    }
  }
}

export const api = {
  health: () => request('/api/health'),
  me: () => request('/api/auth/me'),
  register: (payload) =>
    request('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload) =>
    request('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  changePassword: (payload) =>
    request('/api/auth/change-password', { method: 'POST', body: JSON.stringify(payload) }),
  deleteAccount: () => request('/api/auth/account', { method: 'DELETE' }),
  presets: () => request('/api/presets'),
  llmConfig: () => request('/api/llm/config'),
  setLlmConfig: (payload) =>
    request('/api/llm/config', { method: 'POST', body: JSON.stringify(payload) }),
  clearLlmConfig: () => request('/api/llm/config', { method: 'DELETE' }),
  listSessions: (params = {}) => {
    const qs = new URLSearchParams()
    if (params.limit) qs.set('limit', params.limit)
    if (params.offset) qs.set('offset', params.offset)
    if (params.q) qs.set('q', params.q)
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return request(`/api/sessions${suffix}`)
  },
  getSession: (id) => request(`/api/sessions/${id}`),
  createSession: (payload) =>
    request('/api/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  deleteSession: (id) => request(`/api/sessions/${id}`, { method: 'DELETE' }),
  renameSession: (id, title) =>
    request(`/api/sessions/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) }),
  answer: (id, content) =>
    request(`/api/sessions/${id}/answer`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  answerStream: (id, content, onEvent) =>
    streamRequest(`/api/sessions/${id}/answer/stream`, { content }, onEvent),
  hint: (id) => request(`/api/sessions/${id}/hint`, { method: 'POST' }),
  skip: (id) => request(`/api/sessions/${id}/skip`, { method: 'POST' }),
  finish: (id) => request(`/api/sessions/${id}/finish`, { method: 'POST' }),

  // 简历 / JD 文件库：上传源文件（PDF / DOCX / TXT / MD）、查看提取文本、多版本与下载
  listResumes: (kind = 'resume') =>
    request(`/api/resumes?kind=${encodeURIComponent(kind)}`),
  getResume: (id) => request(`/api/resumes/${id}`),
  getResumeVersion: (id, version) => request(`/api/resumes/${id}/versions/${version}`),
  uploadResume: (file, name = '', kind = 'resume') => {
    const form = new FormData()
    form.append('file', file)
    if (name) form.append('name', name)
    if (kind && kind !== 'resume') form.append('kind', kind)
    return request('/api/resumes', { method: 'POST', body: form })
  },
  uploadResumeVersion: (id, file) => {
    const form = new FormData()
    form.append('file', file)
    return request(`/api/resumes/${id}/versions`, { method: 'POST', body: form })
  },
  renameResume: (id, name) =>
    request(`/api/resumes/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
  deleteResume: (id) => request(`/api/resumes/${id}`, { method: 'DELETE' }),
  setResumeCurrentVersion: (id, version) =>
    request(`/api/resumes/${id}/versions/${version}/current`, { method: 'POST' }),
  resumeDownloadUrl: (id, version) => `/api/resumes/${id}/versions/${version}/download`,
}
