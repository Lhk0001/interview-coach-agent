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
  hint: (id) => request(`/api/sessions/${id}/hint`, { method: 'POST' }),
  skip: (id) => request(`/api/sessions/${id}/skip`, { method: 'POST' }),
  finish: (id) => request(`/api/sessions/${id}/finish`, { method: 'POST' }),
}
