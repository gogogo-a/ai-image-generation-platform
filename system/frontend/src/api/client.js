const API_BASE = import.meta.env.VITE_API_BASE || ''

async function request(path, options = {}) {
  const token = localStorage.getItem('auth_token')
  const headers = new Headers(options.headers || {})
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  const contentType = response.headers.get('content-type') || ''
  const data = contentType.includes('application/json') ? await response.json() : null
  if (!response.ok) {
    if (response.status === 401) {
      localStorage.removeItem('auth_token')
      localStorage.removeItem('auth_user')
      if (!location.pathname.startsWith('/login') && !location.pathname.startsWith('/register')) {
        location.href = '/login'
      }
    }
    throw new Error(data?.detail || '操作失败，请稍后再试。')
  }
  return data
}

export const api = {
  login(payload) {
    return request('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  register(payload) {
    return request('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  getInviteInfo(code) {
    const query = new URLSearchParams({ code })
    return request(`/api/auth/invite?${query.toString()}`)
  },
  changePassword(payload) {
    return request('/api/auth/me/password', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  logout() {
    return request('/api/auth/logout', { method: 'POST' })
  },
  me() {
    return request('/api/auth/me')
  },
  getConfig() {
    return request('/api/config')
  },
  updateConfig(payload) {
    return request('/api/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  listApiKeys(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return request(`/api/api-keys${suffix}`)
  },
  fetchApiKeyModels(payload) {
    return request('/api/api-keys/models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  refreshApiKeyModels(id, payload) {
    return request(`/api/api-keys/${id}/models`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  createApiKey(payload) {
    return request('/api/api-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  updateApiKey(id, payload) {
    return request(`/api/api-keys/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  deleteApiKey(id) {
    return request(`/api/api-keys/${id}`, { method: 'DELETE' })
  },
  createGeneration(formData) {
    return request('/api/generations', {
      method: 'POST',
      body: formData,
    })
  },
  createBatchImage(formData) {
    return request('/api/batch-image', {
      method: 'POST',
      body: formData,
    })
  },
  listGenerations() {
    return request('/api/generations')
  },
  listTasks() {
    return request('/api/tasks')
  },
  listTasksPage(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    return request(`/api/tasks?${query.toString()}`)
  },
  listTaskChanges(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    return request(`/api/tasks/changes?${query.toString()}`)
  },
  getTask(id) {
    return request(`/api/tasks/${id}`)
  },
  stopTask(id) {
    return request(`/api/tasks/${id}/stop`, { method: 'POST' })
  },
  retryTask(id) {
    return request(`/api/tasks/${id}/retry`, { method: 'POST' })
  },
  updateTaskVisibility(id, payload) {
    return request(`/api/tasks/${id}/visibility`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  listTemplates(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return request(`/api/templates${suffix}`)
  },
  createTemplate(payload) {
    return request('/api/templates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  updateTemplate(key, payload) {
    return request(`/api/templates/${key}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  deleteTemplate(key) {
    return request(`/api/templates/${key}`, { method: 'DELETE' })
  },
  listUsers(params = {}) {
    const query = new URLSearchParams(params)
    return request(`/api/admin/users?${query.toString()}`)
  },
  getGrantOptions() {
    return request('/api/admin/grant-options')
  },
  updateUser(id, payload) {
    return request(`/api/admin/users/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  disableUser(id) {
    return request(`/api/admin/users/${id}`, { method: 'DELETE' })
  },
  listInvites(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return request(`/api/admin/invites${suffix}`)
  },
  createInvite(payload) {
    return request('/api/admin/invites', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  deleteInvite(id) {
    return request(`/api/admin/invites/${id}`, { method: 'DELETE' })
  },
  getReports(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    return request(`/api/admin/reports?${query.toString()}`)
  },
  listTitleTemplates(params = {}) {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return request(`/api/title/templates${suffix}`)
  },
  createTitleTemplate(payload) {
    return request('/api/title/templates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  updateTitleTemplate(key, payload) {
    return request(`/api/title/templates/${key}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  deleteTitleTemplate(key) {
    return request(`/api/title/templates/${key}`, { method: 'DELETE' })
  },
  listTitleConversations() {
    return request('/api/title/conversations')
  },
  createTitleConversation(payload) {
    return request('/api/title/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  getTitleConversation(id) {
    return request(`/api/title/conversations/${id}`)
  },
  renameTitleConversation(id, payload) {
    return request(`/api/title/conversations/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
  deleteTitleConversation(id) {
    return request(`/api/title/conversations/${id}`, { method: 'DELETE' })
  },
}

export function assetUrl(path) {
  return `${API_BASE}${path}`
}

export function authenticatedAssetUrl(path) {
  const token = localStorage.getItem('auth_token')
  if (!token) return assetUrl(path)
  const separator = path.includes('?') ? '&' : '?'
  return assetUrl(`${path}${separator}token=${encodeURIComponent(token)}`)
}

export function taskImagesDownloadUrl(taskId, imageIds = []) {
  const params = imageIds.length ? `?image_ids=${encodeURIComponent(imageIds.join(','))}` : ''
  return authenticatedAssetUrl(`/api/tasks/${taskId}/images/download${params}`)
}

export function comparisonDownloadUrl(imageId, inputIndexes = []) {
  const cleanIndexes = inputIndexes.length ? inputIndexes : [0]
  const params = `?input_indexes=${encodeURIComponent(cleanIndexes.join(','))}`
  return authenticatedAssetUrl(`/api/images/${imageId}/comparison/download${params}`)
}

export async function streamTitleMessage(conversationId, payload, onChunk) {
  const token = localStorage.getItem('auth_token')
  const response = await fetch(`${API_BASE}/api/title/conversations/${conversationId}/messages`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => null)
    throw new Error(data?.detail || '标题生成失败，请稍后再试。')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const waitForPaint = () => new Promise((resolve) => {
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => resolve())
    } else {
      setTimeout(resolve, 0)
    }
  })
  const handleEvent = async (part) => {
    const lines = part.split(/\r?\n/)
    const dataText = lines
      .filter((item) => item.startsWith('data:'))
      .map((item) => item.slice(5).trim())
      .join('\n')
    if (!dataText) return
    const data = JSON.parse(dataText)
    if (data.error) throw new Error(data.error)
    await onChunk(data)
    if (data.delta) await waitForPaint()
  }
  while (true) {
    const { done, value } = await reader.read()
    if (done) {
      buffer += decoder.decode()
      break
    }
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split(/\r?\n\r?\n/)
    buffer = parts.pop() || ''
    for (const part of parts) {
      await handleEvent(part)
    }
  }
  if (buffer.trim()) await handleEvent(buffer)
}
