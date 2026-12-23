async function request(url, options = {}) {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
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
}
