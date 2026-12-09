import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import PippinMark from '../PippinMark'
import type { ChatBrought, ChatMsg, ChatThread, ChatView as ChatData } from '../../types/pipChat'
import type { CampaignSummary } from '../../types'
import { Overview } from './Overview'
import { Tree, mergeLabel, pl, started, titleOf, whoWord } from './util'
import './chat.css'

/** What the sidebar or another page asks the Chat page to show. */
export interface ChatOpen { chat: string | null; side?: string | null; fresh?: boolean; project?: string; n: number }

const TIP_KEY = 'pippin.chatTipDone'

function tipDone(): boolean { try { return localStorage.getItem(TIP_KEY) === '1' } catch { return false } }

/** Tell the sidebar what is open, and that the list may have changed. */
function announce(chat: string | null, side: string | null, map: boolean) {
  window.dispatchEvent(new CustomEvent('pippin:chat-current', { detail: { chat, side: map ? null : side } }))
}
const changed = () => window.dispatchEvent(new Event('pippin:chats-changed'))

function Body({ text }: { text: string }) {
  return <div className="cv-body">{text.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
}

/** A name at the end of a sentence: its own question mark ends it, else a full stop. */
const end = (name: string) => /[?!.…]$/.test(name) ? name : name + '.'

function Dots() { return <span className="cv-dots" aria-label="Pip is writing"><i /><i /><i /></span> }

/**
 * Chat with Pip: a normal conversation. From any message, a side chat opens on the right while the main chat stays
 * put; bring back what helped (a summary, everything, or one message at a time), or nothing. Every change can be undone.
 * Overview shows the whole conversation as a canvas of cards.
 */
export function ChatView({ open, onOpenProject }: { open: ChatOpen; onOpenProject: (cid: string) => void }) {
  const [view, setView] = useState<ChatData | null>(null)
  const [error, setError] = useState('')
  const [side, setSide] = useState<string>('')          // the side chat open on the right ('' none)
  const [mob, setMob] = useState<'main' | 'side'>('main')
  const [mode, setMode] = useState<'chat' | 'map'>('chat')
  const [merging, setMerging] = useState<{ id: string; text: string; busy?: boolean } | null>(null)
  const [bringToOpen, setBringToOpen] = useState<string | null>(null)
  const [baseOpen, setBaseOpen] = useState<Record<string, boolean>>({})
  const [showArc, setShowArc] = useState(false)
  const [linkMenu, setLinkMenu] = useState(false)
  const [projects, setProjects] = useState<CampaignSummary[]>([])
  const [toast, setToast] = useState<{ text: string; undo?: () => Promise<unknown>; id: number } | null>(null)
  const [tip, setTip] = useState(tipDone())
  const [sel, setSel] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [waiting, setWaiting] = useState<{ thread: string; since: number } | null>(null)
  const [reveal, setReveal] = useState<string | null>(null)
  const chatId = view?.chat_id ?? null
  const tree = useMemo(() => view ? new Tree(view) : null, [view])

  const load = useCallback(async (id: string) => {
    try { const v = await api.pipChat.get(id); setView(v); setError(''); return v }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); return null }
  }, [])

  // open what was asked for: a chat (and a side chat in it), a new chat, or the latest one
  useEffect(() => {
    let gone = false
    ;(async () => {
      try {
        let v: ChatData
        if (open.fresh) v = await api.pipChat.create(open.project || '')
        else if (open.chat) v = await api.pipChat.get(open.chat)
        else {
          const list = await api.pipChat.list()
          v = list.length ? await api.pipChat.get(list[0].chat_id) : await api.pipChat.create()
        }
        if (gone) return
        setView(v); setError('')
        const s = open.side && v.chats.some((t) => t.chat_id === open.side && t.parent) ? open.side : ''
        setSide(s); setMob(s ? 'side' : 'main'); setMode('chat'); setMerging(null); setLinkMenu(false); setBringToOpen(null)
        if (open.fresh) changed()
        if (!v.chats[0]?.messages.length) setTimeout(() => document.getElementById('cvStartInput')?.focus(), 60)
      } catch (e) { if (!gone) setError(e instanceof Error ? e.message : String(e)) }
    })()
    return () => { gone = true }
  }, [open])

  useEffect(() => { announce(chatId, side || null, mode === 'map') }, [chatId, side, mode])
  useEffect(() => () => announce(null, null, false), [])

  // Pip answers in the background: look again until it has
  useEffect(() => {
    if (!chatId || !view) return
    if (waiting) {
      const t = view.chats.find((x) => x.chat_id === waiting.thread)
      const last = t?.messages[t.messages.length - 1]
      if ((last && last.who === 'pip' && !last.pending) || Date.now() - waiting.since > 90_000) { setWaiting(null); return }
    }
    if (!view.pending && !waiting) return
    const h = setTimeout(() => { load(chatId) }, 900)
    return () => clearTimeout(h)
  }, [view, waiting, chatId, load])

  // a message just added or jumped to: into view, and a short flash
  useEffect(() => {
    if (!reveal) return
    const h = setTimeout(() => {
      const el = document.querySelector<HTMLElement>(`[data-msg="${reveal}"]`)
      if (!el) return
      el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
      el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1200)
      setReveal(null)
    }, 40)
    return () => clearTimeout(h)
  }, [reveal, view, mode])

  useEffect(() => {
    if (!toast) return
    const h = setTimeout(() => setToast(null), 5000)
    return () => clearTimeout(h)
  }, [toast])

  useEffect(() => { if (linkMenu && !projects.length) api.campaigns.list().then((p) => setProjects(p.filter((c) => !c.example))).catch(() => {}) }, [linkMenu, projects.length])

  const say = (text: string, undo?: () => Promise<unknown>) => setToast({ text, undo, id: Date.now() })
  const fail = (e: unknown) => say(e instanceof Error ? e.message : String(e))
  const reload = async () => { if (chatId) await load(chatId); changed() }
  const openSide = (id: string) => {
    if (id === 'main') { setMob('main'); setMode('chat'); return }
    setSide(id); setMob('side'); setMode('chat'); setMerging(null); setBringToOpen(null)
    if (window.innerWidth < 980) setTimeout(() => document.querySelector('.cv-side')?.scrollIntoView({ block: 'start' }), 30)
  }

  if (error && !view) return <div className="cv-page"><div className="cv-wrap"><p className="cv-faint">{error}</p></div></div>
  if (!view || !tree) return <div className="cv-page"><div className="cv-wrap"><p className="cv-faint">Opening the chat…</p></div></div>

  const main = tree.main
  const all = tree.sides()
  const shown = all.filter((b) => !b.hidden)
  const hiddenN = all.length - shown.length
  const cur = side && tree.get(side) ? tree.get(side)! : null

  // ---------------------------------------------------------------- actions
  async function send(t: ChatThread, text: string) {
    const clean = text.trim()
    if (!clean) return
    setDrafts((d) => ({ ...d, [t.chat_id]: '' }))
    try {
      const r = await api.pipChat.say(t.chat_id, clean)
      setWaiting({ thread: t.chat_id, since: Date.now() })
      setReveal(r.msg_id)
      await reload()
      if (r.named) say(`Pip named this chat “${r.named}”. Click the title to change it.`)
    } catch (e) { setDrafts((d) => ({ ...d, [t.chat_id]: clean })); fail(e) }
  }
  async function branch(mid: string, title = '', first = '') {
    const found = tree!.find(mid)
    if (!found) return
    try {
      const r = await api.pipChat.side(found[0].chat_id, mid, title, first)
      setView(r.chat); changed()
      openSide(r.chat_id)
      setTimeout(() => document.querySelector<HTMLInputElement>(`form[data-thread="${r.chat_id}"] input`)?.focus(), 60)
    } catch (e) { fail(e) }
  }
  function landed(r: ChatBrought, text: string, picked: boolean) {
    say(text, async () => { await api.pipChat.undo(r.merge_id); await reload(); say('Undone') })
    if (!picked) {
      if (r.into === main.chat_id) { setSide(''); setMob('main') } else { setSide(r.into); setMob('side') }
      setReveal(r.card)
      if (r.followup) setWaiting(null)
    }
  }
  async function bringSummary(t: ChatThread, text: string) {
    if (!text.trim()) { say('Write something to bring back, or cancel'); return }
    try {
      const r = await api.pipChat.bring(t.chat_id, { mode: 'summary', text })
      setMerging(null); await reload(); landed(r, `Brought back to ${r.into_title}`, false)
    } catch (e) { fail(e) }
  }
  async function bringAll(t: ChatThread) {
    try { const r = await api.pipChat.bring(t.chat_id, { mode: 'whole' }); await reload(); landed(r, `Brought back to ${r.into_title}`, false) }
    catch (e) { fail(e) }
  }
  async function bringOne(t: ChatThread, m: ChatMsg) {
    try { const r = await api.pipChat.bring(t.chat_id, { mode: 'pick', msg_id: m.msg_id }); await reload(); landed(r, `Added to ${r.into_title}`, true) }
    catch (e) { fail(e) }
  }
  async function draftSummary(t: ChatThread) {
    setMerging({ id: t.chat_id, text: '', busy: true })
    try { const r = await api.pipChat.summary(t.chat_id); setMerging({ id: t.chat_id, text: r.text }) }
    catch (e) { setMerging({ id: t.chat_id, text: '' }); fail(e) }
    setTimeout(() => document.getElementById('cvMergeText')?.focus(), 40)
  }
  async function removeCard(m: ChatMsg) {
    try {
      await api.pipChat.remove(m.msg_id); await reload()
      const into = titleOf(tree!.get(m.chat_id))
      say(`Taken out of ${into}. The side chat is untouched.`, async () => { await api.pipChat.restore(m.msg_id); await reload() })
    } catch (e) { fail(e) }
  }
  async function setHidden(t: ChatThread, hidden: boolean) {
    try {
      await api.pipChat.change(t.chat_id, { hidden }); setMerging(null)
      if (hidden) { setSide(''); setMob('main') }
      await reload()
      if (hidden) say('Hidden. It’s still in Overview and under the message it came from.', async () => { await api.pipChat.change(t.chat_id, { hidden: false }); await reload() })
      else say('Shown again')
    } catch (e) { fail(e) }
  }
  async function change(body: Parameters<typeof api.pipChat.change>[1], toastText?: string) {
    if (!chatId) return
    try { await api.pipChat.change(chatId, body); await reload(); if (toastText) say(toastText) }
    catch (e) { fail(e) }
  }
  async function rename(t: ChatThread | null, value: string, el: HTMLElement) {
    const v = value.trim(), was = t ? titleOf(t) : view!.title
    if (!v || v === was) { el.textContent = was; return }
    try { await api.pipChat.change(t ? t.chat_id : chatId!, { title: v }); await reload(); say('Renamed') }
    catch (e) { el.textContent = was; fail(e) }
  }
  async function link(project: string) {
    const was = view!.project_name
    setLinkMenu(false)
    try {
      const v = await api.pipChat.change(chatId!, { project }); setView(v); changed()
      say(project ? `Linked to ${v.project_name}. Pip reads its runs and literature when it answers here.` : `Unlinked from ${was}. The chat stays as it is, on its own.`)
    } catch (e) { fail(e) }
  }

  // ---------------------------------------------------------------- pieces
  const editKeys = (e: React.KeyboardEvent<HTMLElement>) => { if (e.key === 'Enter') { e.preventDefault(); (e.target as HTMLElement).blur() } }

  function msg(t: ChatThread, m: ChatMsg) {
    if (m.kind === 'system') return <div className="cv-sys" data-msg={m.msg_id}>{m.text}</div>
    if (m.kind === 'merge' && m.merge) {
      const b = tree!.get(m.merge.branch)
      return (
        <div className="cmsg merge" data-msg={m.msg_id}>
          <div className="who"><span>↩ From the side chat <button type="button" className="cv-link" onClick={() => b && openSide(b.chat_id)}>{m.merge.title}</button> <span className="cv-faint">· {mergeLabel(m)}</span></span>
            <button type="button" className="cv-link mg-undo" title="Take this out again; the side chat stays as it is" onClick={() => removeCard(m)}>Remove</button></div>
          {m.merge.mode === 'summary' ? <Body text={m.text} />
            : m.merge.mode === 'whole' ? <details className="mg-fold"><summary>Show all {m.merge.items.length} messages</summary>{m.merge.items.map((x) => <div className="mini" key={x.msg_id}><b>{whoWord(x)}</b> {x.text}</div>)}</details>
            : <div>{m.merge.items.map((x) => <div className="mini" key={x.msg_id}><b>{whoWord(x)}</b> {x.text}</div>)}</div>}
        </div>
      )
    }
    if (m.pending) return <div className="cmsg pip" data-msg={m.msg_id}><div className="who"><PippinMark size={16} />Pip</div><div className="cv-body"><Dots /></div></div>
    const tgt = t.parent ? tree!.get(t.target) : undefined
    const kids = tree!.kids(t.chat_id, m.msg_id)
    const sug = m.widget && m.widget.type === 'suggest' && view!.lead === 'pippin' ? m.widget as { title: string; next: string } : null
    return (
      <div className={`cmsg ${m.who}${sel === m.msg_id ? ' sel' : ''}`} data-msg={m.msg_id} tabIndex={-1}
        onClick={(e) => { if (!(e.target as HTMLElement).closest('button, a, input, textarea')) setSel(sel === m.msg_id ? null : m.msg_id) }}>
        <div className="who">{m.who === 'pip' ? <><PippinMark size={16} />Pip</> : whoWord(m)}
          {m.brought && tree!.get(m.brought) && <span className="brought">✓ in {titleOf(tree!.get(m.brought))}</span>}</div>
        {m.text && <Body text={m.text} />}
        <div className="macts">
          <button type="button" className="strong" title="Follow a tangent without losing your place" onClick={() => branch(m.msg_id)}>↳ Side chat</button>
          {t.parent && !m.brought && tgt && <button type="button" className="strong" title={`Copy this message into ${titleOf(tgt)}`} onClick={() => bringOne(t, m)}>↩ Bring to {titleOf(tgt)}</button>}
        </div>
        {sug && (
          <div className="bsug"><span><PippinMark size={14} />Pip suggests a side chat: <b>{sug.title}</b></span>
            <span className="cv-row"><button type="button" className="cv-btn sm" onClick={() => branch(m.msg_id, sug.title, `Let’s look at this on the side: ${sug.title.charAt(0).toLowerCase() + sug.title.slice(1)}. ${sug.next}`)}>Open it</button>
              <button type="button" className="cv-link" onClick={async () => { await api.pipChat.notNow(m.msg_id); reload() }}>Not now</button></span></div>
        )}
        {kids.length > 0 && (
          <div className="bmarks">{kids.map((b) => (
            <button type="button" key={b.chat_id} className={`bmark${side === b.chat_id ? ' on' : ''}${b.hidden ? ' arc' : ''}`} onClick={() => openSide(b.chat_id)}>
              <span className="bm-ic" aria-hidden="true">↳</span><span className="bm-t">{titleOf(b)}</span><span className="bm-s">{b.status?.word}</span></button>
          ))}</div>
        )}
      </div>
    )
  }

  const typing = (t: ChatThread) => waiting?.thread === t.chat_id && !t.messages.some((m) => m.pending)
    ? <div className="cmsg pip"><div className="who"><PippinMark size={16} />Pip</div><div className="cv-body"><Dots /></div></div> : null

  function compose(t: ChatThread) {
    const isMain = !t.parent
    return (
      <form className="th-compose" data-thread={t.chat_id} onSubmit={(e) => { e.preventDefault(); send(t, drafts[t.chat_id] || '') }}>
        <input type="text" value={drafts[t.chat_id] || ''} autoComplete="off"
          onChange={(e) => setDrafts((d) => ({ ...d, [t.chat_id]: e.target.value }))}
          placeholder={isMain ? 'Write to Pip…' : `Ask on the side; ${titleOf(tree!.get(t.parent))} stays where you left it…`}
          aria-label={isMain ? 'Write to Pip' : 'Write in this side chat'} />
        <button className="cv-btn primary sm" type="submit">Send</button>
      </form>
    )
  }

  function base(t: ChatThread) {
    const items = t.base || []
    if (!items.length) return null
    const SHOW = 2, opened = !!baseOpen[t.chat_id], hid = opened ? 0 : Math.max(0, items.length - SHOW)
    let last = ''
    const toggle = () => setBaseOpen((b) => ({ ...b, [t.chat_id]: !b[t.chat_id] }))
    return (
      <div className="cv-base" role="group" aria-label="Earlier conversation">
        {hid > 0 ? <button type="button" className="base-more" onClick={toggle}>↑ Show {pl(hid, 'earlier message')}</button>
          : opened && items.length > SHOW ? <button type="button" className="base-more" onClick={toggle}>Show less</button> : null}
        {items.slice(hid).map((m) => {
          const th = tree!.get(m.chat_id)
          const lbl = m.chat_id !== last ? <div className="base-lbl">{th && th.parent ? `In ↳ ${titleOf(th)}` : 'In Main chat'}</div> : null
          last = m.chat_id
          const text = m.kind === 'merge' && m.merge ? `From “${m.merge.title}” · ${mergeLabel(m)}${m.merge.mode === 'summary' ? ': ' + m.text : ''}` : m.text
          const hop = m.hop ? tree!.get(m.hop) : undefined
          return (
            <div key={m.msg_id}>{lbl}
              <button type="button" className={`base-m ${m.kind === 'merge' ? 'merge' : m.who}${hop ? ' hop' : ''}`} aria-expanded="false" title="Click to show it all"
                onClick={(e) => { const b = e.currentTarget, f = b.classList.toggle('full'); b.setAttribute('aria-expanded', String(f)); b.title = f ? 'Click to shorten' : 'Click to show it all' }}>
                <span className="base-w">{whoWord(m)}</span><span className="base-t">{text}</span>
                {hop && <i>↳ {hop.chat_id === t.chat_id ? 'this side chat' : `“${titleOf(hop)}”`} started here</i>}
              </button>
            </div>
          )
        })}
        <div className="base-line"><span>Side chat starts here · Pip remembers everything above</span></div>
      </div>
    )
  }

  function sidePanel(t: ChatThread) {
    const par = tree!.get(t.parent)!
    const tgt = tree!.get(t.target) || main
    const path = tree!.path(t.chat_id)
    const fresh = t.status?.new ?? t.messages.length
    const label = (x: ChatThread) => tree!.path(x.chat_id).map(titleOf).join(' › ')
    const lastInto = t.merges.length ? tree!.get(t.merges[t.merges.length - 1].into) : undefined
    let foot: React.ReactNode = null
    if (t.hidden) foot = <div className="th-foot"><span className="cv-faint">Hidden from the list. Nothing was deleted.</span><button className="cv-btn sm" type="button" onClick={() => setHidden(t, false)}>Show it again</button></div>
    else if (merging && merging.id === t.chat_id) foot = (
      <form className="merge-form" onSubmit={(e) => { e.preventDefault(); bringSummary(t, merging.text) }}>
        <label htmlFor="cvMergeText" className="mg-help">Pip’s summary of {t.merges.length ? 'what’s new here' : 'this side chat'}. Edit anything, then add it.</label>
        <textarea id="cvMergeText" rows={3} value={merging.busy ? '' : merging.text} placeholder={merging.busy ? 'Pip is drafting it…' : ''}
          disabled={merging.busy} onChange={(e) => setMerging({ id: t.chat_id, text: e.target.value })} />
        <div className="cv-row"><button className="cv-btn primary sm" type="submit" disabled={merging.busy}>Add to {titleOf(tgt)}</button>
          <button type="button" className="cv-link" onClick={() => setMerging(null)}>Cancel</button></div>
      </form>
    )
    else if (!t.messages.length) foot = null
    else if (!fresh) foot = <div className="th-foot"><span className="cv-faint">✓ Everything here is in {end(titleOf(lastInto || tgt))} Keep talking; anything new can be brought back too.</span></div>
    else foot = (
      <div className="th-foot bring">
        <div className="bring-h">Bring back to {bringToOpen === t.chat_id
          ? <select autoFocus aria-label="Bring back to" value={tgt.chat_id} onBlur={() => setBringToOpen(null)}
              onChange={async (e) => { const v = e.target.value; setBringToOpen(null); try { await api.pipChat.change(t.chat_id, { bring_to: v === t.parent ? '' : v }); await reload(); say(`Things from this side chat now go to ${titleOf(tree!.get(v))}`) } catch (er) { fail(er) } }}>
              {(t.targets || []).map((id) => tree!.get(id)).filter(Boolean).map((x) => <option key={x!.chat_id} value={x!.chat_id}>{label(x!)}</option>)}
            </select>
          : <><b>{titleOf(tgt)}</b> <button type="button" className="cv-link" onClick={() => setBringToOpen(t.chat_id)}>change</button></>}</div>
        <div className="cv-row"><button className="cv-btn sm primary" type="button" onClick={() => draftSummary(t)}>Bring back a summary</button>
          <button className="cv-btn sm" type="button" onClick={() => bringAll(t)}>Bring back {t.merges.length ? `the ${pl(fresh, 'newer message')}` : 'everything'}</button></div>
        <p className="bring-note">Or hover one message above and choose “Bring to {titleOf(tgt)}”. You don’t have to bring anything back.</p>
      </div>
    )
    return (
      <section className={`cthread branch${t.hidden ? ' arc' : ''}`} aria-label="Side chat">
        <header className="th-head">
          <div className="bc">{path.map((p, i) => i < path.length - 1
            ? <span key={p.chat_id}><button type="button" className="cv-link" onClick={() => p.parent ? openSide(p.chat_id) : (setMob('main'))}>{titleOf(p)}</button><span className="cv-faint"> › </span></span>
            : <b key={p.chat_id} contentEditable suppressContentEditableWarning spellCheck={false} title="Click to rename"
                onKeyDown={editKeys} onBlur={(e) => rename(p, e.currentTarget.textContent || '', e.currentTarget)}>{titleOf(p)}</b>)}</div>
          <div className="th-tools"><button type="button" className="cv-link" onClick={() => setHidden(t, !t.hidden)}>{t.hidden ? 'Show' : 'Hide'}</button>
            <button type="button" className="qbtn" aria-label="Close side chat" onClick={() => { setSide(''); setMob('main') }}>×</button></div>
          <p className="cv-faint">The earlier conversation is shown in grey. {titleOf(par)} stays where you left it.</p>
        </header>
        {base(t)}
        <div className="msgs">{t.messages.length ? t.messages.map((m) => <Fragment key={m.msg_id}>{msg(t, m)}</Fragment>)
          : <p className="calm">A side chat. Ask whatever you wanted to ask; nothing here changes {titleOf(par)} unless you bring it back.</p>}{typing(t)}</div>
        {foot}{!t.hidden && compose(t)}
      </section>
    )
  }

  function stillOpen() {
    const q = tree!.lastQuestion(main)
    const openB = shown.filter((b) => (b.status?.new ?? 0) > 0)
    return (
      <aside className="cv-aside" aria-label="Still open">
        <div className="cv-aside-h"><PippinMark size={18} /><b>Still open</b></div>
        {q || openB.length ? <div className="cv-open">
          {q && <span className="so">{q}</span>}
          {openB.map((b) => <button key={b.chat_id} type="button" className="cv-link so" onClick={() => openSide(b.chat_id)}>↳ {titleOf(b)} ({b.status?.word})</button>)}
        </div> : <p className="cv-faint">Nothing open.</p>}
        <p className="cv-faint cv-small">Pip’s last open question and the side chats with something not brought back. Nothing here needs doing; bring back what helps, leave the rest.</p>
      </aside>
    )
  }

  const tabs = (
    <nav className="sidetabs" aria-label="Side chats">
      <button type="button" className={`mobonly${mob === 'main' ? ' on' : ''}`} onClick={() => setMob('main')}>Main chat</button>
      <button type="button" className={!cur ? 'on' : ''} onClick={() => { setSide(''); setMob(window.innerWidth < 980 ? 'side' : 'main') }}>Still open</button>
      {shown.map((b) => <button type="button" key={b.chat_id} className={side === b.chat_id ? 'on' : ''} onClick={() => openSide(b.chat_id)}>↳ {titleOf(b)}<small>{b.status?.word}</small></button>)}
      {all.filter((b) => b.hidden && (showArc || b.chat_id === side)).map((b) => <button type="button" key={b.chat_id} className={`arc${side === b.chat_id ? ' on' : ''}`} onClick={() => openSide(b.chat_id)}>↳ {titleOf(b)}<small>hidden</small></button>)}
      {hiddenN > 0 && <button type="button" className="arc-tog" aria-expanded={showArc} onClick={() => setShowArc(!showArc)}>{showArc ? 'Fewer' : `${hiddenN} hidden`}</button>}
    </nav>
  )

  const linkRow = (
    <div className="cv-linkrow">{view.project
      ? <><span className="cv-faint">Linked to</span> <button type="button" className="cv-link ink" onClick={() => onOpenProject(view.project)}>{view.project_name || view.project}</button>
        <button type="button" className="cv-link" onClick={() => setLinkMenu(!linkMenu)}>Change</button> <button type="button" className="cv-link" onClick={() => link('')}>Unlink</button></>
      : <><span className="cv-faint">On its own, not linked to a project.</span> <button type="button" className="cv-link" aria-expanded={linkMenu} onClick={() => setLinkMenu(!linkMenu)}>Link to a project</button></>}
      {linkMenu && (
        <div className="cv-linkmenu" role="menu" aria-label="Link to a project">
          <p className="cv-faint">Pip will read that project’s runs and papers when it answers here.</p>
          {projects.length ? projects.map((p) => <button type="button" role="menuitem" key={p.campaign_id} aria-current={view.project === p.campaign_id ? 'true' : undefined} onClick={() => link(p.campaign_id)}>{p.name}</button>)
            : <p className="cv-faint">No projects yet.</p>}
        </div>
      )}
    </div>
  )

  const blank = (
    <div className="cv-blank"><div className="blank">
      <div className="blank-h"><PippinMark size={40} /><div><h2>Start anywhere.</h2><p>Talk it through like any chat. When something comes up on the side, open a side chat from that message. Bring back what helps; leave the rest.</p></div></div>
      <form className="blank-form" onSubmit={(e) => { e.preventDefault(); send(main, drafts[main.chat_id] || '') }}>
        <textarea id="cvStartInput" rows={3} value={drafts[main.chat_id] || ''} aria-label="Your first message"
          placeholder="What if… · I keep wondering why… · Something in today’s papers doesn’t add up…"
          onChange={(e) => setDrafts((d) => ({ ...d, [main.chat_id]: e.target.value }))}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(main, drafts[main.chat_id] || '') } }} />
        <div className="blank-row"><span className="cv-faint">Enter sends · Shift+Enter for a new line</span><button className="cv-btn primary sm" type="submit">Send</button></div>
      </form>
    </div></div>
  )

  const body = !main.messages.length ? blank
    : mode === 'map' ? <Overview tree={tree} current={cur ? cur.chat_id : main.chat_id}
        onOpen={(id) => { if (id === main.chat_id) { setMode('chat'); setMob('main') } else openSide(id) }}
        onGoto={(mid) => { const f = tree.find(mid); if (!f) return; setMode('chat'); if (f[0].parent) { setSide(f[0].chat_id); setMob('side') } else setMob('main'); setReveal(mid) }} />
    : (
      <div className="chat-grid" data-mob={mob}>
        <section className="cthread main-th" aria-label="Main chat">
          <div className="msgs">{main.messages.map((m) => <Fragment key={m.msg_id}>{msg(main, m)}</Fragment>)}{typing(main)}</div>
          {!tip && <div className="cv-tip"><PippinMark size={18} /><span><b>Tip:</b> hover any message and choose <b>↳ Side chat</b> to follow a tangent without losing your place. Bring back what helps; leave the rest.</span>
            <button type="button" className="cv-link" onClick={() => { setTip(true); try { localStorage.setItem(TIP_KEY, '1') } catch { /* private window */ } }}>Got it</button></div>}
          {compose(main)}
        </section>
        <div className="side-col cv-side">{tabs}{cur ? sidePanel(cur) : stillOpen()}</div>
      </div>
    )

  const nMain = main.messages.filter((m) => m.kind !== 'system').length
  return (
    <div className="cv-page">
      <div className="cv-wrap">
        <div className="cv-topbar"><div className="cv-crumbs">Chat<span>/</span><span>{view.named ? view.title : 'New chat'}</span></div>
          <div className="cv-tools">
            <div className="seg" role="group" aria-label="Who leads">{([['me', 'You lead'], ['pippin', 'Pip leads']] as const).map(([k, l]) =>
              <button type="button" key={k} aria-pressed={view.lead === k} onClick={() => view.lead !== k && change({ lead: k })}>{l}</button>)}</div>
            <div className="seg" role="group" aria-label="View">{([['chat', 'Chat'], ['map', 'Overview']] as const).map(([k, l]) =>
              <button type="button" key={k} aria-pressed={mode === k} disabled={!main.messages.length && k === 'map'} onClick={() => setMode(k)}>{l}</button>)}</div>
          </div></div>
        <div className="chat-head">{view.named
          ? <h1 contentEditable suppressContentEditableWarning spellCheck={false} title="Click to rename" onKeyDown={editKeys}
              onBlur={(e) => rename(null, e.currentTarget.textContent || '', e.currentTarget)}>{view.title}</h1>
          : <h1 className="untitled">A new chat</h1>}
          <p className="sub">{main.messages.length ? `Started ${started(view.created_at)} · ${pl(nMain, 'message')} · ${shown.length ? pl(shown.length, 'side chat') : 'no side chats yet'}${hiddenN ? `, ${hiddenN} hidden` : ''}` : 'Pip names it after your first message'} · {view.lead === 'pippin' ? 'Pip leads: it pushes ahead and suggests side chats.' : 'You lead: Pip asks and challenges.'}</p>
          {linkRow}</div>
        {body}
      </div>
      {toast && (
        <div className={`cv-toast${toast.undo ? ' undo' : ''}`} role="status" key={toast.id}><span>{toast.text}</span>
          {toast.undo && <button type="button" onClick={async () => { const u = toast.undo!; setToast(null); try { await u() } catch (e) { fail(e) } }}>Undo</button>}</div>
      )}
    </div>
  )
}
