import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { ChatListing } from '../../types/pipChat'

const SHOWN = 6
const LANE = 12          // px between two lanes of the graph
const ROW = 26           // px, one side chat
const FOLD_KEY = 'pip.chat.fold'

/** Open a chat (and a side chat in it), or a new chat, on the Chat page. */
function openChat(detail: { chat?: string | null; side?: string | null; fresh?: boolean }) {
  window.dispatchEvent(new CustomEvent('aurora:open-chat', { detail }))
}

type Side = ChatListing['sides'][number]
const laneX = (k: number) => 6 + k * LANE

/**
 * One side chat's slice of the graph, drawn like a commit graph: the chat it came from runs down on its own lane,
 * the side chat curves out of it onto the next lane, and a lane goes on only while more side chats leave it.
 * Brought back: a filled dot. Lane 0 is the main chat.
 */
function GraphCell({ rows, i, width }: { rows: Side[]; i: number; width: number }) {
  const anc = ancestry(rows)
  const d = rows[i].depth + 1
  const lastChild = (owner: number) => {          // the last row that branches straight off this lane's owner
    let last = -1
    rows.forEach((r, j) => { if (anc[j][r.depth] === owner) last = j })
    return last
  }
  const h = ROW, mid = h / 2
  const lines: string[] = []
  for (let k = 0; k < d; k++) {
    const until = lastChild(anc[i][k])
    if (until > i) lines.push(`M${laneX(k)} 0V${h}`)
  }
  const xp = laneX(d - 1), xc = laneX(d)
  lines.push(`M${xp} 0C${xp} ${mid * 0.9} ${xc} ${mid * 0.2} ${xc} ${mid}`)
  if (lastChild(i + 1) > i) lines.push(`M${xc} ${mid}V${h}`)
  return (
    <svg className="cg" width={width} height={h} aria-hidden="true">
      {lines.map((p) => <path key={p} d={p} />)}
      <circle cx={xc} cy={mid} r={3.5} className={rows[i].done ? 'done' : ''} />
    </svg>
  )
}

/** For each row, who owns lanes 0..depth+1: 0 is the main chat, n is row n-1. */
function ancestry(rows: Side[]): number[][] {
  const stack: number[] = [0]
  return rows.map((r, j) => {
    stack.length = r.depth + 1
    const a = [...stack, j + 1]
    stack.push(j + 1)
    return a
  })
}

/**
 * The Chat group of the sidebar: your chats, each with its side chats drawn as a small graph under it (like a commit
 * graph: lanes, branch curves, a filled dot when brought back). A chat with side chats folds and unfolds; the open
 * chat unfolds by itself unless you folded it. On a phone only the chats are listed.
 */
export function ChatSidebar({ active }: { active: boolean }) {
  const [chats, setChats] = useState<ChatListing[]>([])
  const [cur, setCur] = useState<{ chat: string | null; side: string | null }>({ chat: null, side: null })
  const [more, setMore] = useState(false)
  const [fold, setFold] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(localStorage.getItem(FOLD_KEY) || '{}') } catch { return {} }
  })
  useEffect(() => {
    const load = () => api.pipChat.list().then(setChats).catch(() => {})
    const now = (e: Event) => setCur((e as CustomEvent<{ chat: string | null; side: string | null }>).detail)
    load()
    window.addEventListener('aurora:chats-changed', load)
    window.addEventListener('aurora:chat-current', now)
    return () => { window.removeEventListener('aurora:chats-changed', load); window.removeEventListener('aurora:chat-current', now) }
  }, [])
  const toggle = (id: string, open: boolean) => {
    const next = { ...fold, [id]: open }          // folded when it was open
    setFold(next)
    try { localStorage.setItem(FOLD_KEY, JSON.stringify(next)) } catch { /* private mode */ }
  }
  const named = chats.filter((c) => c.named || c.chat_id === cur.chat)
  const list = more ? named : named.slice(0, SHOWN)
  return (
    <div className="chat-group" aria-label="Chats">
      <div className="sidebar-section chat-group-h">Chats</div>
      {list.map((c) => {
        const here = active && cur.chat === c.chat_id
        const n = c.sides.length
        const open = n > 0 && (c.chat_id in fold ? !fold[c.chat_id] : cur.chat === c.chat_id)
        const width = laneX(Math.max(0, ...c.sides.map((s) => s.depth + 1))) + 8
        return (
          <div key={c.chat_id} className={`chat-tree${open ? ' open' : ''}`}>
            <div className={`chat-row${here && !cur.side ? ' active' : ''}`}>
              <button type="button" className="chat-item" title={c.named ? c.title : 'New chat'}
                onClick={() => openChat({ chat: c.chat_id })}>
                <span className="chat-dot" aria-hidden="true" />
                <span className="chat-body"><span className="chat-name">{c.named ? c.title : 'New chat'}</span>
                  {c.project_name && <small>{c.project_name}</small>}</span>
              </button>
              {n > 0 && (
                <button type="button" className="chat-fold" aria-expanded={open}
                  aria-label={`${open ? 'Hide' : 'Show'} ${n} side chat${n === 1 ? '' : 's'}`}
                  title={`${n} side chat${n === 1 ? '' : 's'}`} onClick={() => toggle(c.chat_id, open)}>
                  {!open && <span className="cf-n">{n}</span>}
                  <span className="cf-c" aria-hidden="true">{open ? '▾' : '▸'}</span>
                </button>
              )}
            </div>
            {open && c.sides.map((s, i) => (
              <button type="button" key={s.chat_id} className={`side-item${here && cur.side === s.chat_id ? ' cur' : ''}`}
                title={s.done ? `${s.title} · brought back` : s.title} onClick={() => openChat({ chat: c.chat_id, side: s.chat_id })}>
                <GraphCell rows={c.sides} i={i} width={width} />
                <span className="si-t">{s.title}</span>{s.done && <small aria-label="brought back">✓</small>}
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
