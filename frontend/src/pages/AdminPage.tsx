import { useEffect, useMemo, useState } from 'react'
import { api, type AdminConversation, type AdminOverview, type AdminUser } from '../api/client'
import type { Character } from '../types/character'

type PersonaForm = {
  character_id: string
  identity: string
  speaking_style: string
  relationship_rules: string
  boundaries: string
  examples: string
  forbidden: string
}

const emptyForm: PersonaForm = {
  character_id: '',
  identity: '',
  speaking_style: '',
  relationship_rules: '',
  boundaries: '',
  examples: '',
  forbidden: '',
}

function lines(value: string): string[] | undefined {
  const items = value.split('\n').map((item) => item.trim()).filter(Boolean)
  return items.length ? items : undefined
}

function stringifyList(value: unknown): string {
  return Array.isArray(value) ? value.map(String).join('\n') : ''
}

export default function AdminPage() {
  const [allowed, setAllowed] = useState<boolean | null>(null)
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [conversations, setConversations] = useState<AdminConversation[]>([])
  const [characters, setCharacters] = useState<Character[]>([])
  const [form, setForm] = useState<PersonaForm>(emptyForm)
  const [promptPreview, setPromptPreview] = useState('')
  const [status, setStatus] = useState('')

  const selectedCharacter = useMemo(
    () => characters.find((item) => item.character_id === form.character_id),
    [characters, form.character_id],
  )

  const loadAdmin = async () => {
    try {
      await api.adminMe()
      setAllowed(true)
      const [overviewData, usersData, conversationsData, charsData] = await Promise.all([
        api.adminOverview(),
        api.adminUsers(),
        api.adminConversations(30),
        api.characters(),
      ])
      setOverview(overviewData)
      setUsers(usersData)
      setConversations(conversationsData)
      setCharacters(charsData)
      if (!form.character_id && charsData[0]) setForm((prev) => ({ ...prev, character_id: charsData[0].character_id }))
    } catch (e) {
      setAllowed(false)
      setStatus((e as Error).message)
    }
  }

  useEffect(() => {
    loadAdmin()
  }, [])

  useEffect(() => {
    if (!form.character_id || allowed !== true) return
    api.adminPersona(form.character_id).then((payload) => {
      const override = payload.override || {}
      setForm((prev) => ({
        ...prev,
        identity: typeof override.identity === 'string' ? override.identity : '',
        speaking_style: stringifyList(override.speaking_style),
        relationship_rules: stringifyList(override.relationship_rules),
        boundaries: stringifyList(override.boundaries),
        examples: stringifyList(override.examples),
        forbidden: stringifyList(override.forbidden),
      }))
      setPromptPreview(payload.prompt_preview)
    }).catch((e) => setStatus((e as Error).message))
  }, [form.character_id, allowed])

  const savePersona = async () => {
    if (!form.character_id) return
    const body = {
      identity: form.identity.trim() || undefined,
      speaking_style: lines(form.speaking_style),
      relationship_rules: lines(form.relationship_rules),
      boundaries: lines(form.boundaries),
      examples: lines(form.examples),
      forbidden: lines(form.forbidden),
    }
    await api.saveAdminPersona(form.character_id, body)
    const payload = await api.adminPersona(form.character_id)
    setPromptPreview(payload.prompt_preview)
    setStatus('Persona saved')
  }

  const resetPersona = async () => {
    if (!form.character_id) return
    await api.deleteAdminPersona(form.character_id)
    setForm((prev) => ({ ...prev, identity: '', speaking_style: '', relationship_rules: '', boundaries: '', examples: '', forbidden: '' }))
    const payload = await api.adminPersona(form.character_id)
    setPromptPreview(payload.prompt_preview)
    setStatus('Persona override cleared')
  }

  if (allowed === null) return <p>Loading admin...</p>
  if (!allowed) {
    return (
      <div className="admin-shell">
        <h1>Admin</h1>
        <p className="admin-muted">Admin access required. Add your username to ADMIN_USERNAMES in the backend .env.</p>
        {status && <p className="admin-error">{status}</p>}
      </div>
    )
  }

  return (
    <div className="admin-shell">
      <header className="admin-header">
        <div>
          <h1>Operations</h1>
          <p>Model, users, conversations, persona configuration, and memory governance.</p>
        </div>
        <button type="button" onClick={loadAdmin}>Refresh</button>
      </header>

      <section className="admin-grid stats-grid">
        <div><strong>{overview?.users ?? 0}</strong><span>Users</span></div>
        <div><strong>{overview?.conversations ?? 0}</strong><span>Conversations</span></div>
        <div><strong>{overview?.messages ?? 0}</strong><span>Messages</span></div>
        <div><strong>{overview?.characters ?? 0}</strong><span>Characters</span></div>
        <div><strong>{overview?.model?.model || '-'}</strong><span>{overview?.model?.provider || 'Model'}</span></div>
      </section>

      <section className="admin-grid two-col">
        <div className="admin-panel">
          <h2>Usage</h2>
          <div className="metric-list">
            <span>Requests: {overview?.metrics?.counters?.chat_requests_total ?? 0}</span>
            <span>Input tokens: {overview?.metrics?.counters?.input_tokens_est_total ?? 0}</span>
            <span>Output tokens: {overview?.metrics?.counters?.output_tokens_est_total ?? 0}</span>
            <span>Cost estimate: {overview?.metrics?.counters?.cost_est_total ?? 0}</span>
            <span>Average latency: {overview?.metrics?.derived?.avg_latency_ms ?? 0}ms</span>
          </div>
        </div>

        <div className="admin-panel">
          <h2>Users</h2>
          <div className="admin-table">
            {users.map((user) => (
              <div key={user.id} className="admin-row">
                <span>{user.username}</span>
                <small>{user.conversation_count} conv / {user.message_count} msg</small>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="admin-panel">
        <h2>Persona Config</h2>
        <div className="persona-layout">
          <div className="persona-form">
            <label>
              Character
              <select value={form.character_id} onChange={(e) => setForm((prev) => ({ ...prev, character_id: e.target.value }))}>
                {characters.map((char) => <option key={char.character_id} value={char.character_id}>{char.name}</option>)}
              </select>
            </label>
            <label>Identity<textarea value={form.identity} onChange={(e) => setForm((prev) => ({ ...prev, identity: e.target.value }))} /></label>
            <label>Speaking style<textarea value={form.speaking_style} onChange={(e) => setForm((prev) => ({ ...prev, speaking_style: e.target.value }))} /></label>
            <label>Relationship rules<textarea value={form.relationship_rules} onChange={(e) => setForm((prev) => ({ ...prev, relationship_rules: e.target.value }))} /></label>
            <label>Boundaries<textarea value={form.boundaries} onChange={(e) => setForm((prev) => ({ ...prev, boundaries: e.target.value }))} /></label>
            <label>Examples<textarea value={form.examples} onChange={(e) => setForm((prev) => ({ ...prev, examples: e.target.value }))} /></label>
            <label>Forbidden<textarea value={form.forbidden} onChange={(e) => setForm((prev) => ({ ...prev, forbidden: e.target.value }))} /></label>
            <div className="admin-actions">
              <button type="button" onClick={savePersona}>Save</button>
              <button type="button" onClick={resetPersona}>Clear override</button>
            </div>
            {status && <p className="admin-muted">{status}</p>}
          </div>
          <pre className="prompt-preview">{selectedCharacter ? promptPreview : 'Select a character'}</pre>
        </div>
      </section>

      <section className="admin-panel">
        <h2>Conversation Audit</h2>
        <div className="conversation-audit">
          {conversations.map((conv) => (
            <article key={conv.conversation_id}>
              <h3>{conv.character_name} <span>{conv.username}</span></h3>
              {conv.recent_messages.map((message) => (
                <p key={message.id}><b>{message.role}</b>: {message.content}</p>
              ))}
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}
