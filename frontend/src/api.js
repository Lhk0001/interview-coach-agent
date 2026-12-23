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
    const message = typeof detail === 'string' ? detail : `请求失败（${response.status}）`
    throw new Error(message)
  }
  return data
}

export const api = {
  health: () => request('/api/health'),
  presets: () => request('/api/presets'),
  listSessions: () => request('/api/sessions'),
  getSession: (id) => request(`/api/sessions/${id}`),
  createSession: (payload) =>
    request('/api/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  deleteSession: (id) => request(`/api/sessions/${id}`, { method: 'DELETE' }),
  answer: (id, content) =>
    request(`/api/sessions/${id}/answer`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  hint: (id) => request(`/api/sessions/${id}/hint`, { method: 'POST' }),
  skip: (id) => request(`/api/sessions/${id}/skip`, { method: 'POST' }),
  finish: (id) => request(`/api/sessions/${id}/finish`, { method: 'POST' }),
}
