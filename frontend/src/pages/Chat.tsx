import React, { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api'

type Session = {
    sessionId: string
    name: string
    lastMessageAt: string
}

type ChatMessage = {
    role: 'user' | 'assistant'
    content: string
    timestamp?: string
}

function newSessionId(): string {
    // Works in modern browsers
    return crypto.randomUUID()
}

export default function Chat() {
    const [sessions, setSessions] = useState<Session[]>([])
    const [activeSessionId, setActiveSessionId] = useState<string>(() => newSessionId())
    const [messages, setMessages] = useState<ChatMessage[]>([])
    const [input, setInput] = useState('')
    const [apiKey, setApiKey] = useState<string>(() => localStorage.getItem('rentpi_llm_api_key') || '')
    const [loadingSessions, setLoadingSessions] = useState(false)
    const [sending, setSending] = useState(false)
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        localStorage.setItem('rentpi_llm_api_key', apiKey)
    }, [apiKey])

    const loadSessions = async () => {
        setLoadingSessions(true)
        setError(null)
        try {
            const res = await apiRequest<any>('/chat/sessions')
            setSessions(res.sessions || [])
        } catch (e: any) {
            setError(e.message)
        } finally {
            setLoadingSessions(false)
        }
    }

    const loadHistory = async (sessionId: string) => {
        setError(null)
        try {
            const res = await apiRequest<any>(`/chat/${encodeURIComponent(sessionId)}/history`)
            setMessages(res.messages || [])
        } catch (e: any) {
            setMessages([])
        }
    }

    useEffect(() => {
        loadSessions()
    }, [])

    useEffect(() => {
        // try to load history for an existing session when selected
        const exists = sessions.some((s) => s.sessionId === activeSessionId)
        if (exists) loadHistory(activeSessionId)
    }, [activeSessionId, sessions])

    const title = useMemo(() => {
        const s = sessions.find((x) => x.sessionId === activeSessionId)
        return s?.name || 'New Chat'
    }, [sessions, activeSessionId])

    const send = async () => {
        if (!input.trim()) return
        const userMsg: ChatMessage = { role: 'user', content: input }
        setMessages((m) => [...m, userMsg])
        setInput('')
        setSending(true)
        setError(null)
        try {
            const res = await apiRequest<any>('/chat', {
                method: 'POST',
                headers: apiKey.trim() ? { 'X-LLM-API-KEY': apiKey.trim() } : undefined,
                body: JSON.stringify({ sessionId: activeSessionId, message: userMsg.content })
            })
            setMessages((m) => [...m, { role: 'assistant', content: res.reply }])
            await loadSessions()
        } catch (e: any) {
            setError(e.message)
        } finally {
            setSending(false)
        }
    }

    return (
        <div className="chatLayout">
            <div className="chatSidebar">
                <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>Sessions</strong>
                    <button
                        onClick={() => {
                            setActiveSessionId(newSessionId())
                            setMessages([])
                        }}
                    >
                        New Chat
                    </button>
                </div>

                <div className="input" style={{ marginTop: 12 }}>
                    <label className="muted" style={{ fontSize: 12 }}>
                        AI API Key (optional)
                    </label>
                    <input
                        type="password"
                        value={apiKey}
                        placeholder="Paste your Gemini/OpenAI key"
                        onChange={(e) => setApiKey(e.target.value)}
                    />
                    <div className="muted" style={{ fontSize: 12 }}>
                        Stored locally in your browser.
                    </div>
                </div>

                {loadingSessions && <div className="muted">Loading…</div>}
                {error && <div className="card">{error}</div>}
                <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {sessions.map((s) => (
                        <button
                            key={s.sessionId}
                            onClick={() => setActiveSessionId(s.sessionId)}
                            style={{ textAlign: 'left' }}
                        >
                            <div><strong>{s.name}</strong></div>
                            <div className="muted" style={{ fontSize: 12 }}>{s.lastMessageAt}</div>
                        </button>
                    ))}
                </div>
            </div>
            <div className="chatMain">
                <div style={{ marginBottom: 10 }}>
                    <strong>{title}</strong>
                </div>
                <div className="messages">
                    {messages.map((m, idx) => (
                        <div key={idx} className={`bubble ${m.role === 'user' ? 'user' : 'assistant'}`}>
                            {m.content}
                        </div>
                    ))}
                    {sending && <div className="muted">Assistant is typing…</div>}
                </div>
                <div className="chatInputRow">
                    <input
                        style={{ flex: 1 }}
                        value={input}
                        disabled={sending}
                        placeholder="Ask about rentals, categories, availability…"
                        onChange={(e) => setInput(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter') send()
                        }}
                    />
                    <button disabled={sending} onClick={send}>
                        Send
                    </button>
                </div>
            </div>
        </div>
    )
}
