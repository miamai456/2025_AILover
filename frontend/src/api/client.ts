const API_BASE = '/api'

function getAuthHeaders(): Record<string, string> {
  const t = localStorage.getItem('ailover_token')
  return t ? { Authorization: `Bearer ${t}` } : {}
}

async function fetchApi<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const url = new URL(path, window.location.origin)
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v != null && v !== '') url.searchParams.set(k, String(v))
    })
  }
  const res = await fetch(url.toString(), { headers: getAuthHeaders() })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

async function requestApi<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...getAuthHeaders(), ...(init.headers || {}) },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = data.detail
    const message = typeof detail === 'object' && detail?.message ? detail.message : typeof detail === 'string' ? detail : `API error: ${res.status}`
    throw new Error(message)
  }
  return data as T
}

export type ConversationSummary = {
  character_id: string
  character_name: string
  last_message: string
  last_role: string
  created_at?: string | null
}


export type AdminOverview = {
  users: number
  conversations: number
  messages: number
  characters: number
  model: { provider: string; model: string }
  metrics: any
}

export type AdminUser = {
  id: number
  username: string
  created_at?: string | null
  conversation_count: number
  message_count: number
}

export type AdminConversation = {
  conversation_id: number
  username: string
  character_id: string
  character_name: string
  created_at?: string | null
  recent_messages: Array<{ id: number; role: string; content: string; created_at?: string | null }>
}

export type PersonaAdminPayload = {
  character_id: string
  character_name: string
  override: Record<string, unknown>
  profile: Record<string, unknown>
  prompt_preview: string
}

export type MemoryItem = {
  id: string
  text: string
  category?: string
  weight?: number
  source?: string
  created_at?: string
  updated_at?: string
  expires_at?: string
  hit_count?: number
}

export const api = {
  adminMe: () => requestApi<{ username: string; is_admin: boolean }>('/admin/me'),
  adminOverview: () => requestApi<AdminOverview>('/admin/overview'),
  adminUsers: () => requestApi<AdminUser[]>('/admin/users'),
  adminConversations: (limit = 30) => requestApi<AdminConversation[]>(`/admin/conversations?limit=${limit}`),
  adminPersona: (characterId: string) => requestApi<PersonaAdminPayload>(`/admin/characters/${characterId}/persona`),
  saveAdminPersona: (characterId: string, body: Record<string, unknown>) =>
    requestApi<{ saved: boolean; character_id: string; override: Record<string, unknown> }>(`/admin/characters/${characterId}/persona`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteAdminPersona: (characterId: string) => requestApi<{ deleted: boolean }>(`/admin/characters/${characterId}/persona`, { method: 'DELETE' }),
  characters: (params?: {
    element?: string
    weapon?: string
    rarity?: number
    body_type?: string
    region?: string
    race?: string
    gender?: string
    zodiac?: string
    month?: number
    q?: string
  }) => fetchApi<import('../types/character').Character[]>(`${API_BASE}/characters`, params),
  character: (id: string) => fetchApi<import('../types/character').Character | null>(`${API_BASE}/characters/${id}`),
  stats: () => fetchApi<import('../types/character').Stats>(`${API_BASE}/characters/stats`),
  filterOptions: () =>
    fetchApi<{ race: string[]; gender: string[] }>(`${API_BASE}/characters/filter-options`),
  random: () => fetchApi<import('../types/character').Character | null>(`${API_BASE}/characters/random`),
  today: () => fetchApi<import('../types/character').Character | null>(`${API_BASE}/characters/today`),
  birthdayCalendar: () =>
    fetchApi<Record<string, Array<{ character_id: string; name: string; birthday: string; day: number; image_url?: string }>>>(
      `${API_BASE}/characters/birthday-calendar`
    ),
  conversations: () => requestApi<ConversationSummary[]>('/conversations'),
  memories: (characterId: string) => requestApi<MemoryItem[]>(`/memories/${characterId}`),
  updateMemory: (characterId: string, memoryId: string, body: { text: string; category?: string; weight?: number; ttl_days?: number }) =>
    requestApi<{ updated: boolean }>(`/memories/${characterId}/${memoryId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteMemory: (characterId: string, memoryId: string) => requestApi<{ deleted: boolean }>(`/memories/${characterId}/${memoryId}`, { method: 'DELETE' }),
  clearMemories: (characterId: string) => requestApi<{ deleted: number }>(`/memories/${characterId}`, { method: 'DELETE' }),
  deleteConversation: (characterId: string) => requestApi<{ deleted_messages: number; deleted_memories: number }>(`/conversations/${characterId}`, { method: 'DELETE' }),
  exportUserData: () => requestApi<unknown>('/privacy/export'),
  deleteAccount: () => requestApi<{ deleted: boolean }>('/privacy/account', { method: 'DELETE' }),
  chatStream: async (
    characterId: string,
    content: string,
    onChunk: (chunk: string) => void,
    options?: { signal?: AbortSignal; onEvent?: (event: string, data: unknown) => void },
  ) => {
    const r = await fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ character_id: characterId, content }),
      signal: options?.signal,
    })

    if (!r.ok) {
      const data = await r.json().catch(() => ({}))
      const detail = data.detail
      const message = typeof detail === 'object' && detail?.message ? detail.message : r.status === 429 ? (detail || 'Too many requests. Please try again later.') : `API error: ${r.status}`
      throw new Error(message)
    }

    const reader = r.body?.getReader()
    if (!reader) throw new Error('No response stream')
    const decoder = new TextDecoder()
    let reply = ''
    let buffer = ''

    const processBlock = (block: string) => {
      let event = 'message'
      const dataLines: string[] = []
      for (const raw of block.split('\n')) {
        const line = raw.trimEnd()
        if (line.startsWith('event:')) event = line.slice(6).trim()
        if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
      }
      const dataStr = dataLines.join('\n')
      if (!dataStr) return false
      const data = dataStr === '[DONE]' ? '[DONE]' : JSON.parse(dataStr)
      options?.onEvent?.(event, data)
      if (event === 'chunk' && data?.chunk) {
        reply += data.chunk
        onChunk(data.chunk)
      }
      if (event === 'error') throw new Error(data?.message || 'Chat failed')
      return event === 'done' || data === '[DONE]'
    }

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() || ''
      for (const block of blocks) {
        if (processBlock(block)) return { reply }
      }
    }
    if (buffer.trim()) processBlock(buffer)
    return { reply }
  },
  chat: (characterId: string, content: string) =>
    fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ character_id: characterId, content }),
    }).then(async (r) => {
      const data = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(r.status === 429 ? (data.detail || 'Too many requests. Please try again later.') : `API error: ${r.status}`)
      return data as { reply: string }
    }),
  messages: (characterId: string) =>
    fetchApi<{ id?: number; role: string; content: string; created_at?: string | null }[]>(`${API_BASE}/conversations/${characterId}/messages`),
}
