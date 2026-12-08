import { useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { EnvCard, EnvTalk, EnvironmentsView } from '../../types'
import PippinMark from '../PippinMark'
import './environments.css'

/*
 * Setting up where runs run, by talking to Pip (prototype v28–v30). Pip looks around first, asks only what it could
 * not find out, tests each step for real (the steps tick as they run) and says which step failed and how to fix it.
 * It ends with a card you can keep changing in words; nothing is saved until you save it. Changing an environment is
 * the same conversation: Pip proposes the change, and it applies only on Apply.
 *
 * Used on the Environments page and, without leaving the page, in New run (the proposal card's "Runs on").
 */

export type SaveMode = 'save' | 'run' | 'proj' | 'new'
export interface SaveButton { mode: SaveMode; label: string; primary?: boolean }

/** Pip's text: **name** is bold. */
export function Said({ text }: { text: string }) {
  const parts = text.split('**')
  return <>{parts.map((p, i) => (i % 2 ? <b key={i}>{p}</b> : <span key={i}>{p}</span>))}</>
}

const MARK: Record<string, string> = { 'local-docker': '⌂', 'local-host': '◻', ssh: '▣', slurm: '⌁' }
export const envMark = (kind: string) => MARK[kind] ?? '◻'

function CardView({ c }: { c: EnvCard }) {
  return (
    <div className="env-card">
      <h4>{c.name}</h4>
      <dl>
        <dt>Where</dt><dd>{c.where}</dd>
        <dt>Software</dt><dd>{c.software_text}</dd>
        <dt>Each run gets</dt><dd>{c.resources}</dd>
        <dt>How a run works there</dt><dd>{c.how}</dd>
        {c.notes ? <><dt>Your note</dt><dd>{c.notes}</dd></> : null}
        {c.tested ? <><dt>Tested</dt><dd>{c.tested.text}</dd></> : null}
      </dl>
    </div>
  )
}

export function EnvTalkView({ talk, setTalk, onSaved, onClose, saves, saveNote }: {
  talk: EnvTalk
  setTalk: (t: EnvTalk | null) => void
  onSaved: (v: EnvironmentsView, mode: SaveMode) => void
  onClose: () => void
  saves: SaveButton[]
  saveNote: string
}) {
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const busy = talk.busy || sending

  // while Pip tests, ask again: each step ticks as it runs
  useEffect(() => {
    if (!talk.busy) return
    const t = window.setTimeout(() => { api.environments.getTalk(talk.id).then(setTalk).catch((e) => setErr(describeError(e))) }, 700)
    return () => window.clearTimeout(t)
  }, [talk, setTalk])
  useEffect(() => { log.current?.lastElementChild?.scrollIntoView({ block: 'nearest' }) }, [talk.msgs.length])
  useEffect(() => { if (!busy) input.current?.focus({ preventScroll: true }) }, [busy])

  const act = async (fn: () => Promise<EnvTalk>) => {
    setSending(true); setErr('')
    try { setTalk(await fn()) } catch (e) { setErr(describeError(e)) } finally { setSending(false) }
  }
  const send = (t: string) => { const v = t.trim(); if (!v || busy) return; setText(''); act(() => api.environments.reply(talk.id, v)) }
  const save = async (mode: SaveMode) => {
    setSending(true); setErr('')
    try { onSaved(await api.environments.save(talk.id, mode), mode) } catch (e) { setErr(describeError(e)) } finally { setSending(false) }
  }
  const last = talk.msgs[talk.msgs.length - 1]
  const chips = !busy && last?.who === 'pip' ? last.chips : []

  return (
    <section className="envt" aria-label={talk.head}>
      <div className="envt-h"><PippinMark size={30} /><b>{talk.head}</b>
        <button className="qbtn" type="button" onClick={() => { api.environments.close(talk.id).catch(() => {}); onClose() }}>Close</button></div>
      <div className="envt-log" ref={log} aria-live="polite">
        {talk.msgs.map((m, i) => (
          <div key={i} className={`envt-b ${m.who}`}>
            {m.text && <span><Said text={m.text} /></span>}
            {m.test && m.test.length > 0 && (
              <>
                <div className="env-test-h">{m.test.some((s) => s.st === 'run') ? 'Testing…' : 'Tested'}</div>
                <ul className="env-test">{m.test.map((s, j) => <li key={j} className={s.st}>{s.t}</li>)}</ul>
              </>
            )}
            {m.code && <code className="env-code">{m.code}</code>}
            {m.after && <span>{m.after}</span>}
            {m.card && talk.card && (
              <>
                <CardView c={talk.card} />
                <div className="env-acts">{saves.map((s) => (
                  <button key={s.mode} className={`btn sm${s.primary ? ' primary' : ''}`} type="button" disabled={busy} onClick={() => save(s.mode)}>{s.label}</button>
                ))}</div>
                <p className="env-note">{saveNote}</p>
              </>
            )}
            {m.change && talk.pending && (
              <>
                <code className="env-change">{talk.pending.label}</code>
                <div className="env-acts">
                  <button className="btn sm primary" type="button" disabled={busy} onClick={() => act(() => api.environments.apply(talk.id))}>Apply</button>
                  <button className="qbtn" type="button" disabled={busy} onClick={() => act(() => api.environments.skip(talk.id))}>Not now</button>
                </div>
              </>
            )}
          </div>
        ))}
        {sending && !talk.busy && <div className="envt-b pip thinking">…</div>}
      </div>
      {chips.length > 0 && <div className="envt-chips">{chips.map((c) => (
        <button key={c} className="chipbtn" type="button" onClick={() => send(c)}>{c}</button>))}</div>}
      <form className="env-form" onSubmit={(e) => { e.preventDefault(); send(text) }}>
        <input ref={input} value={text} onChange={(e) => setText(e.target.value)} disabled={busy} aria-label="Reply to Pip"
          placeholder={talk.busy ? 'Pip is testing…' : 'Reply to Pip…'} />
        <button className="btn sm" type="submit" disabled={busy || !text.trim()}>Send</button>
      </form>
      {err && <p className="err">{err}</p>}
    </section>
  )
}

const EXAMPLES = ['I use the lab’s SLURM cluster', 'I have a GPU machine I SSH into', 'Only this Mac, without Docker']

/** Where a new environment starts: say it in your own words, or pick an example. */
export function EnvTellBox({ placeholder, onStart, disabled }: { placeholder: string; onStart: (text: string) => Promise<void>; disabled?: boolean }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (t: string) => {
    if (busy) return
    setBusy(true); setErr('')
    try { await onStart(t.trim()) } catch (e) { setErr(describeError(e)) } finally { setBusy(false) }
  }
  return (
    <div className="env-tell">
      <PippinMark size={28} />
      <form className="env-form" onSubmit={(e) => { e.preventDefault(); go(text) }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} aria-label={placeholder} disabled={busy || disabled} />
        <button className="btn sm primary" type="submit" disabled={busy || disabled}>{busy ? 'Pip is looking…' : 'Tell Pip'}</button>
      </form>
      <div className="envt-chips">{EXAMPLES.map((x) => (
        <button key={x} className="chipbtn" type="button" disabled={busy || disabled} onClick={() => go(x)}>{x}</button>))}</div>
      {err && <p className="err">{err}</p>}
    </div>
  )
}
