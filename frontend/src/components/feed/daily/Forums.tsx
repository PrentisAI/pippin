import { useState } from 'react'
import type { FeedSettings } from '../../../api/client'
import type { ConnectorRow, Following, ReachFollow } from '../../../types'
import { goConnector } from '../../connectors/go'
import './reach.css'

/* The forums the News daily reads through Agent Reach (subreddits, V2EX nodes, Xiaohongshu searches), chosen on the
 * Sources page. Logging in and setting the sites up is in Connectors: a forum whose connector is not working says so
 * and links there, and adding one whose connector is off connects it first, then follows. */

const WHAT: Record<ReachFollow['channel'], [ReachFollow['what'], string][]> = {
  reddit: [['subreddit', 'Subreddit'], ['search', 'Search']],
  v2ex: [['node', 'Node'], ['hot', 'Today’s hot topics']],
  xiaohongshu: [['search', 'Search']],
}
const FORUM: Record<ReachFollow['channel'], string> = { reddit: 'Reddit', v2ex: 'V2EX', xiaohongshu: 'Xiaohongshu' }
const PLACEHOLDER: Record<string, string> = { subreddit: 'e.g. MachineLearning', search: 'what to search for', node: 'e.g. python' }
/** the connector each forum is read through (V2EX needs no login: only Agent Reach itself) */
export const FORUM_CONNECTOR: Record<ReachFollow['channel'], string> = { reddit: 'reddit', xiaohongshu: 'xiaohongshu', v2ex: 'agent_reach' }

export function followLabel(f: ReachFollow): string {
  const site = FORUM[f.channel]
  if (f.what === 'subreddit') return `${site} · r/${f.value}`
  if (f.what === 'node') return `${site} · node ${f.value}`
  if (f.what === 'hot') return `${site} · hot topics`
  return `${site} · search “${f.value}”`
}

/** A short flag when a connector something here is read through is not working, linking to its row. */
export function ConnFlag({ c }: { c?: ConnectorRow }) {
  if (!c || c.state === 'on') return null
  return (
    <span className="src-flag">{c.state === 'need' ? `${c.name} needs you.` : `${c.name} is not connected, so nothing comes from here.`}{' '}
      <button className="linkish" type="button" onClick={() => goConnector(c.id)}>Fix it in Connectors</button></span>
  )
}

export function Forums({ f, conn, change }: {
  f: Following
  conn: Record<string, ConnectorRow>
  change: (label: string, body: FeedSettings) => Promise<void>
}) {
  const [ch, setCh] = useState<ReachFollow['channel']>('reddit')
  const [what, setWhat] = useState<ReachFollow['what']>('subreddit')
  const [value, setValue] = useState('')
  const follows = f.reach ?? []
  const options = WHAT[ch]
  const via = conn[FORUM_CONNECTOR[ch]]
  /** adding the first also turns on "Forums you name" (undo puts both back) */
  const set = (label: string, list: ReachFollow[]) => {
    const start = list.length > follows.length && !f.sources.includes('forums')
    change(label, start ? { reach: list, sources: [...f.sources, 'forums'] } : { reach: list }).catch(() => {})
  }
  const flagged = [...new Set(follows.map((x) => FORUM_CONNECTOR[x.channel]))].map((id) => conn[id]).filter((c) => c && c.state !== 'on')
  return (
    <div className="forums">
      {follows.length ? (
        <ul className="focus-list">{follows.map((x, i) => (
          <li key={i}><span>{followLabel(x)}</span><button className="qbtn" type="button"
            onClick={() => set(`Stopped reading ${followLabel(x)}`, follows.filter((_, k) => k !== i))}>Remove</button></li>
        ))}</ul>
      ) : <p className="beyond-note">None yet.</p>}
      {flagged.map((c) => <ConnFlag key={c.id} c={c} />)}
      <form className="focus-add ar-add" onSubmit={(e) => {
        e.preventDefault()
        const x: ReachFollow = { channel: ch, what, value: what === 'hot' ? '' : value.trim().replace(/^r\//, '') }
        if (what !== 'hot' && !x.value) return
        setValue('')
        if (via && via.state !== 'on') { goConnector(via.id, { follow: x }); return }
        set(`Reading ${followLabel(x)}`, [...follows, x])
      }}>
        <select value={ch} aria-label="Site" onChange={(e) => { const c = e.target.value as ReachFollow['channel']; setCh(c); setWhat(WHAT[c][0][0]) }}>
          {(Object.keys(FORUM) as ReachFollow['channel'][]).map((k) => <option key={k} value={k}>{FORUM[k]}</option>)}
        </select>
        {options.length > 1 && <select value={what} aria-label="What to read" onChange={(e) => setWhat(e.target.value as ReachFollow['what'])}>
          {options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>}
        {what !== 'hot' && <input value={value} onChange={(e) => setValue(e.target.value)} placeholder={PLACEHOLDER[what]} aria-label="Which" />}
        <button className="btn sm" type="submit" disabled={what !== 'hot' && !value.trim()}>
          {via && via.state !== 'on' ? `Connect ${via.name}, then follow` : 'Follow'}</button>
      </form>
    </div>
  )
}
