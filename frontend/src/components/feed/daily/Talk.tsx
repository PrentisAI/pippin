import { useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../../api/client'
import type { FeedSettings } from '../../../api/client'
import type { FeedChange, Following } from '../../../types'
import PippinMark from '../../PippinMark'

/* Tell Pip, on the Sources page: a short conversation instead of a one-shot change. Pip asks what it needs to know and
 * offers a few quick replies; a draft of the changes sits under the conversation and updates every turn, each change
 * can be unticked, and nothing changes until Apply. Pip then says what it did, with Undo on that message. The
 * conversation is kept per daily for the session (sessionStorage), so leaving Sources and coming back keeps it. */

export type Daily = 'news' | 'papers'
type Change = FeedChange & { on: boolean }
interface Msg { who: 'me' | 'pip'; text: string; chips?: string[]; undo?: FeedSettings | null }
interface Talk { msgs: Msg[]; draft: Change[] }

const NAME: Record<Daily, string> = { news: 'News daily', papers: 'Paper daily' }
const EXAMPLES: Record<Daily, string[]> = {
  news: ['X once a week is enough', 'Less from Bluesky and Mastodon', 'Only in the morning'],
  papers: ['More on benchmarks of ML potentials', 'Turn off Hugging Face', 'Skip quiet days'],
}
const KEY = (d: Daily) => `pippin.talk.${d}`
const load = (d: Daily): Talk | null => { try { return JSON.parse(sessionStorage.getItem(KEY(d)) || 'null') } catch { return null } }
const keep = (d: Daily, t: Talk | null) => { try { if (t) sessionStorage.setItem(KEY(d), JSON.stringify(t)); else sessionStorage.removeItem(KEY(d)) } catch { /* private window */ } }

/** The settings a change touches, as they are now: what Undo puts back. */
export function before(f: Following, body: FeedSettings): FeedSettings {
  const out: Record<string, unknown> = {}
  for (const k of Object.keys(body) as (keyof FeedSettings)[]) {
    if (k === 'accounts') out.accounts = Object.fromEntries(Object.keys(body.accounts!).map((s) => [s, f.accounts[s as keyof Following['accounts']]]))
    else if (k === 'digest') out.digest = { at: f.digest.at, at2: f.digest.at2, skip: f.digest.skip }
    else out[k] = (f as unknown as Record<string, unknown>)[k]
  }
  return out as FeedSettings
}

/** What a list of changes would set. */
export function applied(f: Following, changes: FeedChange[]): FeedSettings {
  let topics = [...f.topics], keywords = [...f.keywords], sources = [...f.sources]
  const digest = { at: f.digest.at, at2: f.digest.at2, skip: f.digest.skip }
  for (const c of changes) {
    const v = String(c.value ?? '')
    if (c.op === 'look') topics = [...topics, v]
    else if (c.op === 'unlook') { topics = topics.filter((t) => t.toLowerCase() !== v.toLowerCase()); keywords = keywords.filter((t) => t.toLowerCase() !== v.toLowerCase()) }
    else if (c.op === 'on') sources = [...new Set([...sources, v])]
    else if (c.op === 'off') sources = sources.filter((x) => x !== v)
    else if (c.op === 'times') { digest.at = c.at || digest.at; digest.at2 = c.at2 ?? '' }
    else if (c.op === 'skip') digest.skip = !!c.value
  }
  return { topics, keywords, sources, digest }
}

/** When the next briefing is written: "today at 20:30", "tomorrow at 07:00". */
function nextTime(f: Following): string {
  const now = new Date(), mins = now.getHours() * 60 + now.getMinutes()
  const times = [f.digest.at, f.digest.at2].filter(Boolean).map((t) => { const [h, m] = t.split(':').map(Number); return { t, at: h * 60 + m } }).sort((a, b) => a.at - b.at)
  if (!times.length) return 'in the next one'
  const later = times.find((x) => x.at > mins)
  return later ? `today at ${later.t}` : `tomorrow at ${times[0].t}`
}

const MARK: Record<FeedChange['op'], string> = { look: '+', on: '+', unlook: '−', off: '−', times: '~', skip: '~' }

export function TellPip({ f, setF, daily, setDaily, ask }: {
  f: Following
  setF: (f: Following) => void
  daily: Daily
  setDaily: (d: Daily) => void
  /** something said at the end of a daily: start the conversation with it */
  ask?: { daily: Daily; say: string; n: number } | null
}) {
  const [talk, setTalk] = useState<Talk | null>(() => load(daily))
  const [say, setSay] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const reply = useRef<HTMLInputElement>(null)
  const first = useRef<HTMLInputElement>(null)

  useEffect(() => { setTalk(load(daily)); setError('') }, [daily])
  const set = (t: Talk | null) => { setTalk(t); keep(daily, t) }

  /** a turn: what they said goes in, Pip's reply and the new draft come back */
  const send = async (text: string, from: Talk | null, d: Daily = daily) => {
    text = text.trim()
    if (!text || busy) return
    const base: Talk = from ?? { msgs: [], draft: [] }
    const msgs: Msg[] = [...base.msgs.map((m) => ({ ...m, chips: [] })), { who: 'me', text }]
    const t: Talk = { msgs, draft: base.draft }
    setTalk(t); keep(d, t); setBusy(true); setError('')
    try {
      const r = await api.feed.talk(d, msgs.map(({ who, text }) => ({ who, text })), base.draft)
      const next: Talk = { msgs: [...msgs, { who: 'pip', text: r.reply, chips: r.chips }], draft: r.draft.map((c) => ({ ...c, on: c.on !== false })) }
      setTalk(next); keep(d, next)
    } catch (e) { setError(describeError(e)) } finally { setBusy(false); window.setTimeout(() => reply.current?.focus({ preventScroll: true }), 0) }
  }

  // from the end of a daily: a new conversation on that daily
  useEffect(() => {
    if (!ask) return
    if (ask.daily !== daily) setDaily(ask.daily)
    if (ask.say.trim()) send(ask.say, null, ask.daily)
    else window.setTimeout(() => first.current?.focus(), 0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ask?.n])

  const apply = async () => {
    if (!talk) return
    const picked = talk.draft.filter((c) => c.on)
    if (!picked.length) return
    const body = applied(f, picked), prev = before(f, body)
    setBusy(true); setError('')
    try {
      const nf = await api.feed.settings(body)
      setF(nf)
      const n = picked.length
      set({ draft: [], msgs: [...talk.msgs.map((m) => ({ ...m, chips: [], undo: null })),
        { who: 'pip', text: `Done: ${n === 1 ? 'one change' : `${n} changes`} to the ${NAME[daily]}. You’ll see it ${nextTime(nf)}.`, undo: prev }] })
    } catch (e) { setError(describeError(e)) } finally { setBusy(false) }
  }
  const undo = async (i: number) => {
    if (!talk?.msgs[i]?.undo) return
    setBusy(true); setError('')
    try {
      setF(await api.feed.settings(talk.msgs[i].undo!))
      set({ ...talk, msgs: [...talk.msgs.map((m, k) => k === i ? { ...m, undo: null } : m), { who: 'pip', text: 'Undone. Everything is as it was before.' }] })
    } catch (e) { setError(describeError(e)) } finally { setBusy(false) }
  }

  const tabs = (
    <div className="seg" role="group" aria-label="Which daily">{(['news', 'papers'] as Daily[]).map((k) => (
      <button key={k} type="button" aria-pressed={daily === k} onClick={() => setDaily(k)}>{NAME[k]}</button>))}</div>
  )

  if (!talk?.msgs.length) {
    return (
      <section className="tell talk-start" aria-label="Tell Pip">
        <PippinMark size={46} book />
        <div className="talk-top"><b className="t">Tell Pip what you want {daily === 'news' ? 'to hear about' : 'to read'}</b>{tabs}</div>
        <form onSubmit={(e) => { e.preventDefault(); const v = say; setSay(''); send(v, null) }}>
          <input ref={first} type="text" value={say} onChange={(e) => setSay(e.target.value)} aria-label="Tell Pip what you want"
            placeholder={daily === 'news' ? 'e.g. less from X, only in the morning' : 'e.g. more on MLIP benchmarks for surfaces'} />
          <button className="btn primary sm" type="submit" disabled={!say.trim() || busy}>Send</button>
        </form>
        <div className="ex">{EXAMPLES[daily].map((e) => <button key={e} className="chipbtn" type="button" disabled={busy} onClick={() => send(e, null)}>{e}</button>)}</div>
        {error && <p className="err">{error}</p>}
      </section>
    )
  }

  const last = talk.msgs[talk.msgs.length - 1]
  const n = talk.draft.filter((c) => c.on).length
  return (
    <section className="talk" aria-label="Talking it over with Pip">
      <div className="talk-h"><PippinMark size={30} /><b>Talking it over with Pip</b>{tabs}
        <button className="qbtn" type="button" disabled={busy} onClick={() => { set(null); window.setTimeout(() => first.current?.focus(), 0) }}>New conversation</button></div>
      <div className="talk-log" aria-live="polite">
        {talk.msgs.map((m, i) => (
          <div key={i} className={`bubble ${m.who}`}>{m.text}
            {m.undo && <> <button className="qbtn" type="button" disabled={busy} onClick={() => undo(i)}>Undo</button></>}</div>
        ))}
        {busy && last.who === 'me' && <div className="bubble pip thinking">Pip is thinking…</div>}
      </div>
      {!busy && last.who === 'pip' && !!last.chips?.length && (
        <div className="talk-chips">{last.chips.map((c) => <button key={c} className="chipbtn" type="button" onClick={() => send(c, talk)}>{c}</button>)}</div>
      )}
      {talk.draft.length > 0 && (
        <div className="talk-draft">
          <div className="th">Draft · nothing changes until you apply it</div>
          <ul>{talk.draft.map((c, i) => (
            <li key={i}><label><input type="checkbox" checked={c.on} onChange={() => set({ ...talk, draft: talk.draft.map((x, k) => k === i ? { ...x, on: !x.on } : x) })} />
              <span className="mk" aria-hidden="true">{MARK[c.op]}</span><span>{c.label}</span></label></li>
          ))}</ul>
          <div className="btns"><button className="btn primary sm" type="button" disabled={!n || busy} onClick={apply}>Apply {n === 1 ? 'this change' : `${n} changes`}</button></div>
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); const v = say; setSay(''); send(v, talk) }}>
        <input ref={reply} type="text" value={say} onChange={(e) => setSay(e.target.value)} placeholder="Reply to Pip…" aria-label="Reply to Pip" />
        <button className="btn sm" type="submit" disabled={!say.trim() || busy}>Send</button>
      </form>
      {error && <p className="err">{error}</p>}
    </section>
  )
}
