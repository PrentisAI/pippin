import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { ChatListing } from '../../types/pipChat'

const SHOWN = 6

/** Open a chat (and a side chat in it), or a new chat, on the Chat page. */
function openChat(detail: { chat?: string | null; side?: string | null; fresh?: boolean }) {
  window.dispatchEvent(new CustomEvent('aurora:open-chat', { detail }))
}

/**
 * The Chat group of the sidebar: your chats, each with its visible side chats indented under it (nested ones one
 * level further, ✓ when everything is brought back, the open one in bold). On a phone only the chats are listed.
 */
export function ChatSidebar({ active }: { active: boolean }) {
  const [chats, setChats] = useState<ChatListing[]>([])
  const [cur, setCur] = useState<{ chat: string | null; side: string | null }>({ chat: null, side: null })
  const [more, setMore] = useState(false)
  useEffect(() => {
    const load = () => api.pipChat.list().then(setChats).catch(() => {})
    const now = (e: Event) => setCur((e as CustomEvent<{ chat: string | null; side: string | null }>).detail)
    load()
    window.addEventListener('aurora:chats-changed', load)
    window.addEventListener('aurora:chat-current', now)
    return () => { window.removeEventListener('aurora:chats-changed', load); window.removeEventListener('aurora:chat-current', now) }
  }, [])
  const named = chats.filter((c) => c.named || c.chat_id === cur.chat)
  const list = more ? named : named.slice(0, SHOWN)
  return (
    <div className="chat-group" aria-label="Chats">
      <div className="sidebar-section chat-group-h">Chats</div>
      {list.map((c) => {
        const here = active && cur.chat === c.chat_id
        return (
          <div key={c.chat_id}>
            <button type="button" className={`chat-item${here && !cur.side ? ' active' : ''}`} title={c.named ? c.title : 'New chat'}
              onClick={() => openChat({ chat: c.chat_id })}>
              <span className="chat-dot" aria-hidden="true" />
              <span className="chat-body"><span className="chat-name">{c.named ? c.title : 'New chat'}</span>
                <small>{c.project_name || 'On its own'}</small></span>
            </button>
            {c.sides.map((s) => (
              <button type="button" key={s.chat_id} className={`side-item${here && cur.side === s.chat_id ? ' cur' : ''}`}
                style={{ '--d': s.depth } as React.CSSProperties} title={s.title} onClick={() => openChat({ chat: c.chat_id, side: s.chat_id })}>
                <span className="si-t">↳ {s.title}</span>{s.done && <small aria-label="brought back">✓</small>}
              </button>
            ))}
          </div>
        )
      })}
      {named.length > SHOWN && <button type="button" className="chat-more" onClick={() => setMore(!more)}>{more ? 'Fewer' : `${named.length - SHOWN} more`}</button>}
      <button type="button" className="chat-new" onClick={() => openChat({ fresh: true })}><span aria-hidden="true">+</span><span className="chat-name">New chat</span></button>
    </div>
  )
}
