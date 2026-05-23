import { useEffect, useRef, useState } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { api, type ConversationSummary, type MemoryItem } from '../api/client'
import { getImageSrc } from '../utils/image'
import { useAuth } from '../contexts/AuthContext'
import type { Character } from '../types/character'

type Message = { id?: number; role: 'user' | 'assistant'; content: string; created_at?: string | null }

export default function ChatPage() {
  const { id } = useParams<{ id: string }>()
  const { token, isReady } = useAuth()
  const navigate = useNavigate()
  const [char, setChar] = useState<Character | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [status, setStatus] = useState('')
  const [lastPrompt, setLastPrompt] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  const loadSideData = (characterId: string) => {
    api.conversations().then(setConversations).catch(() => {})
    api.memories(characterId).then(setMemories).catch(() => setMemories([]))
  }

  useEffect(() => {
    if (isReady && !token) {
      navigate('/login', { state: { from: `/characters/${id}/chat` } })
      return
    }
    if (id) {
      api.character(id).then(setChar)
      if (token) {
        api.messages(id).then(msgs => setMessages(msgs as Message[])).catch(() => navigate('/login'))
        loadSideData(id)
      }
    }
    return () => abortRef.current?.abort()
  }, [id, token, isReady, navigate])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const appendAssistantChunk = (chunk: string) => {
    setMessages((m) => {
      const next = [...m]
      const lastIndex = next.length - 1
      if (lastIndex >= 0 && next[lastIndex].role === 'assistant') {
        next[lastIndex] = { ...next[lastIndex], content: next[lastIndex].content + chunk }
      }
      return next
    })
  }

  const send = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim()
    if (!text || !char || loading) return
    setInput('')
    setStatus('')
    setLastPrompt(text)
    setMessages((m) => [...m, { role: 'user', content: text }, { role: 'assistant', content: '' }])
    setLoading(true)
    const controller = new AbortController()
    abortRef.current = controller
    try {
      await api.chatStream(char.character_id, text, appendAssistantChunk, {
        signal: controller.signal,
        onEvent: (event, data) => {
          if (event === 'meta' && typeof data === 'object' && data) {
            setStatus(`Request ${String((data as { request_id?: string }).request_id || '').slice(0, 8)}`)
          }
          if (event === 'heartbeat') setStatus('\u6a21\u578b\u4ecd\u5728\u56de\u590d...')
        },
      })
      setStatus('')
      loadSideData(char.character_id)
    } catch (e) {
      const aborted = controller.signal.aborted
      const message = aborted ? '\u5df2\u53d6\u6d88\u672c\u6b21\u56de\u590d' : `\u53d1\u9001\u5931\u8d25: ${(e as Error).message}`
      setMessages((m) => {
        const next = [...m]
        const lastIndex = next.length - 1
        if (lastIndex >= 0 && next[lastIndex].role === 'assistant') {
          next[lastIndex] = { ...next[lastIndex], content: next[lastIndex].content || message }
        }
        return next
      })
      setStatus(aborted ? '' : message)
    } finally {
      setLoading(false)
      abortRef.current = null
    }
  }

  const cancel = () => abortRef.current?.abort()

  const retry = () => {
    if (lastPrompt) send(lastPrompt)
  }

  const copyMessage = async (content: string) => {
    await navigator.clipboard?.writeText(content)
    setStatus('\u5df2\u590d\u5236')
  }

  const clearConversation = async () => {
    if (!char || !window.confirm('\u786e\u8ba4\u5220\u9664\u8fd9\u4e2a\u89d2\u8272\u7684\u804a\u5929\u8bb0\u5f55\u548c\u8bb0\u5fc6\uff1f')) return
    await api.deleteConversation(char.character_id)
    setMessages([])
    setMemories([])
    loadSideData(char.character_id)
  }

  const removeMemory = async (memoryId: string) => {
    if (!char) return
    await api.deleteMemory(char.character_id, memoryId)
    setMemories((items) => items.filter((item) => item.id !== memoryId))
  }

  const exportData = async () => {
    const data = await api.exportUserData()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'ailover-user-data.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  if (!char) return <p>{'\u52a0\u8f7d\u4e2d...'}</p>

  const portrait = getImageSrc(
    (char.portraits && (char.portraits['\u7acb\u7ed82\u0032'] || char.portraits['\u7acb\u7ed82'])) ||
      char.official_intro?.portrait_url ||
      char.image_url
  )

  return (
    <div className="chat-shell">
      <aside className="chat-sidebar chat-history">
        <div className="chat-panel-title">{'\u6700\u8fd1\u804a\u5929'}</div>
        {conversations.length === 0 && <p className="chat-muted">{'\u6682\u65e0\u5386\u53f2'}</p>}
        {conversations.map((conv) => (
          <Link
            key={conv.character_id}
            to={`/characters/${conv.character_id}/chat`}
            className={`history-item ${conv.character_id === char.character_id ? 'active' : ''}`}
          >
            <span>{conv.character_name}</span>
            <small>{conv.last_message || '\u7ee7\u7eed\u5bf9\u8bdd'}</small>
          </Link>
        ))}
      </aside>

      <section className="chat-main">
        <header className="chat-header">
          <Link to={`/characters/${id}`} className="chat-back">{'\u8fd4\u56de'}</Link>
          <img src={portrait} alt={char.name} className="chat-avatar" />
          <div>
            <h1>{char.name}</h1>
            <p>{status || '\u5728\u7ebf'}</p>
          </div>
          <button type="button" onClick={clearConversation} className="ghost-button danger">{'\u6e05\u7a7a'}</button>
        </header>

        <div className="message-list">
          {messages.length === 0 && <div className="empty-chat">{'\u548c '}{char.name}{' \u6253\u4e2a\u62db\u547c\u5427'}</div>}
          {messages.map((m, i) => (
            <div key={`${m.id || i}-${m.role}`} className={`message-row ${m.role}`}>
              <div className="message-bubble">
                <p>{m.content}</p>
                {m.content && <button type="button" onClick={() => copyMessage(m.content)} className="message-tool">{'\u590d\u5236'}</button>}
              </div>
            </div>
          ))}
          {loading && <div className="typing">{'\u6b63\u5728\u8f93\u5165...'}</div>}
          <div ref={bottomRef} />
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send() }}>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send()
              }
            }}
            placeholder={'\u8f93\u5165\u6d88\u606f...'}
            disabled={loading}
            rows={1}
          />
          {loading ? (
            <button type="button" onClick={cancel} className="send-button secondary">{'\u505c\u6b62'}</button>
          ) : (
            <button type="submit" disabled={!input.trim()} className="send-button">{'\u53d1\u9001'}</button>
          )}
          <button type="button" onClick={retry} disabled={loading || !lastPrompt} className="icon-button">{'\u91cd\u8bd5'}</button>
        </form>
      </section>

      <aside className="chat-sidebar memory-panel">
        <div className="chat-panel-title">{'\u5979\u8bb0\u4f4f\u7684\u4e8b'}</div>
        {memories.length === 0 && <p className="chat-muted">{'\u6682\u65e0\u8bb0\u5fc6'}</p>}
        <div className="memory-list">
          {memories.map((memory) => (
            <div key={memory.id} className="memory-item">
              <span>{memory.text}</span>
              <small>{memory.category || 'other'} / {Math.round((memory.weight ?? 0.5) * 100)} / hit {memory.hit_count ?? 0}</small>
              <button type="button" onClick={() => removeMemory(memory.id)}>{'\u5220\u9664'}</button>
            </div>
          ))}
        </div>
        <button type="button" onClick={exportData} className="privacy-button">{'\u5bfc\u51fa\u6211\u7684\u6570\u636e'}</button>
      </aside>
    </div>
  )
}
