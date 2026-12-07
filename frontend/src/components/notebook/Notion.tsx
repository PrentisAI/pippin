/** Notes and Notion: the strip under the Notes header (connect it, or what it does now), the "From Notion" cards for
 *  the pages you shared (read only: you edit them in Notion), and sending your own notes there as far as Connectors ›
 *  Notion allows (Off / When I do it / Also on its own). */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { NbNoteSummary, NbNotion, NbNotionPage } from '../../types'
import { goConnector, takeConnectorSaid } from '../connectors/go'
import { readPaper } from '../reader/open'
import './notion.css'

/** Notion in Notes, asked on open; asked again while the shared pages are being looked up. */
export function useNotion(on = true) {
  const [nt, setNt] = useState<NbNotion | null>(null)
  const tries = useRef(0)
  const load = useCallback(async () => {
    try { setNt(await api.notebook.notion()) } catch { /* Notes works without it */ }
  }, [])
  useEffect(() => { if (on) load() }, [on, load])
  // just connected, or the copy was old: the pages arrive in a few seconds
  useEffect(() => {
    if (!nt?.connected || !nt.reading || !(nt.checking || !nt.at) || tries.current >= 6) return
    const t = window.setTimeout(() => { tries.current += 1; load() }, 2500)
    return () => window.clearTimeout(t)
  }, [nt, load])
  return [nt, setNt, load] as const
}

const HOW: Record<NbNotion['level'], string> = { auto: 'by themselves, kept in sync', ask: 'when you send them', off: 'never: sending is off' }

export function NotionStrip({ nt, setNt, said }: { nt: NbNotion | null; setNt: (n: NbNotion) => void; said: string }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [back] = useState(() => takeConnectorSaid('memory'))
  if (!nt) return null
  const note = said || back
  if (!nt.connected) {
    return (
      <div className="ln-strip" role="note">
        <span className="ln-mark" aria-hidden="true">N</span>
        <p><b>Keep notes in Notion?</b> Connect it, and your lab notebook and meeting notes show up here next to your runs, and notes you write here can go to Notion.</p>
        <button className="kn-btn" type="button" onClick={() => goConnector('notion')}>Connect Notion</button>
      </div>
    )
  }
  const n = nt.pages.length
  const check = async () => {
    setBusy(true); setErr('')
    try { setNt(await api.notebook.notionRefresh()) } catch (e) { setErr(describeError(e)) } finally { setBusy(false) }
  }
  const looking = nt.reading && (nt.checking || !nt.at)
  return (
    <div className="ln-strip" role="note">
      <span className="ln-mark" aria-hidden="true">N</span>
      <div className="ln-say">
        <p><b>Notion is connected.</b>{' '}
          {!nt.reading ? 'Reading the pages you shared is off, so none show up here.'
            : looking ? 'Looking at the pages you shared…'
            : `${n === 0 ? 'No pages you shared show' : n === 1 ? 'One page you shared shows' : `${n} pages you shared show`} up here.`}{' '}
          Your notes go under “{nt.where || 'your page'}” in Notion {HOW[nt.level]}.</p>
        {nt.reading && nt.error && <p className="ln-err">Pip could not read Notion: {nt.error}</p>}
        {(note || err) && <p className={err ? 'ln-err' : 'ln-said'} aria-live="polite">{err || note}</p>}
      </div>
      <div className="ln-btns">
        {nt.reading && <button className="kn-q" type="button" disabled={busy || looking} onClick={check}>{busy ? 'Checking…' : 'Check now'}</button>}
        <button className="kn-btn" type="button" onClick={() => goConnector('notion')}>Manage</button>
      </div>
    </div>
  )
}

function when(t: number): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000)
  if (days < 1) return `today at ${d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`
  if (days < 2) return 'yesterday'
  if (days < 7) return `on ${d.toLocaleDateString('en-GB', { weekday: 'long' })}`
  return `on ${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}`
}

/** A page you shared with Notion. */
export function NotionCard({ p, project, onOpenRun, onWrite }: {
  p: NbNotionPage
  /** the project's name, when the list is not one project's */
  project?: string
  onOpenRun: (cid: string, rid: string) => void
  onWrite: (p: NbNotionPage) => void
}) {
  return (
    <article className="kn-card k-notion">
      <div className="kn-nk"><span className="kn-kind">From Notion</span>{project ? <span>{project}</span> : null}<span>edited in Notion {when(p.at)}</span></div>
      <h3>{p.title}</h3>
      {p.excerpt && <p className="kn-dek">{p.excerpt}</p>}
      {(p.run || p.papers.length > 0) && (
        <div className="ln-links">
          {p.run && <button className="ln-link" type="button" onClick={() => onOpenRun(p.run!.campaign_id, p.run!.run_id)}>Run · {p.run.name}</button>}
          {p.papers.map((x) => <button key={x.paper_id} className="ln-link" type="button" onClick={() => readPaper({ paper: x.paper_id, space: 'global', from: 'Notes' })}>{x.title}</button>)}
        </div>
      )}
      <p className="kn-foot">In Notion: {p.path}. Pip reads it and links it; you edit it in Notion.</p>
      <div className="kn-acts">
        <a className="kn-q strong" href={p.url} target="_blank" rel="noreferrer">Open in Notion ↗</a>
        <button className="kn-q" type="button" onClick={() => onWrite(p)}>Write a note on it</button>
      </div>
    </article>
  )
}

/** On one of your own notes: where it is in Notion, and Send to Notion when that is yours to do. */
export function NoteInNotion({ n, nt, onSent }: { n: NbNoteSummary; nt: NbNotion | null; onSent: (said: string) => void }) {
  const [busy, setBusy] = useState(false)
  if (!nt?.connected || nt.level === 'off') return null
  const at = nt.sent[n.note_id]
  const changed = !!at && (n.updated_at || 0) > at + 1
  const foot = !at ? '' : nt.level === 'auto' ? 'Also in Notion, kept in sync' : `Sent to Notion ${when(at)}${changed ? ', changed since' : ''}`
  const can = !at || (nt.level === 'ask' && changed)
  const send = async () => {
    setBusy(true)
    try {
      const r = await api.notebook.sendToNotion(n.note_id)
      onSent(`Sent to Notion, under “${r.under}”.${nt.level === 'auto' ? ' Edits here go there too.' : ' Send it again after you change it.'}`)
    } catch (e) { onSent(describeError(e)) } finally { setBusy(false) }
  }
  return (
    <>
      {foot && <span className="ln-foot">{foot}</span>}
      {can && <button className="kn-q" type="button" disabled={busy} onClick={send}>{busy ? 'Sending…' : at ? 'Send the changes' : 'Send to Notion'}</button>}
    </>
  )
}
