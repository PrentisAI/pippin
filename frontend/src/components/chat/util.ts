import type { ChatMsg, ChatThread, ChatView } from '../../types/pipChat'

export const pl = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`

export const titleOf = (t: ChatThread | undefined) => !t ? '' : !t.parent ? 'Main chat' : t.title || 'New side chat'

export const whoWord = (m: { who: string; kind?: string }) =>
  m.kind === 'merge' || m.who === 'merge' ? 'Back' : m.who === 'pip' ? 'Pip' : m.who === 'you' ? 'You' : 'Note'

export function clip(text: string, n: number): string {
  const p = (text || '').replace(/\s+/g, ' ').trim()
  return p.length > n ? p.slice(0, n - 1) + '…' : p
}

export const mergeLabel = (m: ChatMsg) => !m.merge ? '' : m.merge.mode === 'summary' ? 'Pip’s summary'
  : m.merge.mode === 'whole' ? `all ${m.merge.items.length} messages` : pl(m.merge.items.length, 'message')

export class Tree {
  byId: Record<string, ChatThread> = {}
  main: ChatThread
  view: ChatView
  constructor(view: ChatView) {
    this.view = view
    for (const t of view.chats) this.byId[t.chat_id] = t
    this.main = view.chats.find((t) => !t.parent) || view.chats[0]
  }
  get(id: string | null | undefined) { return id ? this.byId[id] : undefined }
  sides() { return this.view.chats.filter((t) => t.parent) }
  kids(tid: string, mid: string) { return this.sides().filter((b) => b.parent === tid && b.from === mid) }
  path(id: string): ChatThread[] {
    const out: ChatThread[] = []
    let t = this.get(id)
    while (t) { out.unshift(t); t = t.parent ? this.get(t.parent) : undefined }
    return out
  }
  depth(t: ChatThread) { return this.path(t.chat_id).length - 1 }
  find(mid: string): [ChatThread, ChatMsg] | null {
    for (const t of this.view.chats) { const m = t.messages.find((x) => x.msg_id === mid); if (m) return [t, m] }
    return null
  }
  /** The question Pip asked last in a chat, when it is still waiting for an answer. */
  lastQuestion(t: ChatThread): string | null {
    const last = t.messages[t.messages.length - 1]
    if (!last || last.who !== 'pip' || last.pending) return null
    const qs = last.text.replace(/\s+/g, ' ').match(/[^.?!]*\?/g)
    if (!qs) return null
    let q = qs[qs.length - 1].trim()
    let k: number
    while ((k = q.indexOf(': ')) > -1 && k < 32) q = q.slice(k + 2)
    return q.charAt(0).toUpperCase() + q.slice(1)
  }
}

export function started(ts: number): string {
  const d = new Date(ts * 1000), now = new Date()
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const days = Math.round((day(now) - day(d)) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 7) return d.toLocaleDateString('en', { weekday: 'long' })
  return d.toLocaleDateString('en', { month: 'short', day: 'numeric' })
}
