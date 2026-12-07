import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../../api/client'
import type { FeedSettings } from '../../../api/client'
import type { ConnectorRow, FeedRoundRow, Following } from '../../../types'
import { FollowingView } from '../FollowingView'
import { ScholarView } from '../ScholarView'
import { ago } from '../common'
import { goConnector } from '../../connectors/go'
import { ConnFlag, Forums } from './Forums'
import { Interests, Switch } from './Interests'
import { TellPip, before, type Daily } from './Talk'
import { goProject, useToast } from './common'
import './sources.css'


/** The other places Pip can read, each a switch, under "More places". */
const MORE: [string, string, string][] = [
  ['social', 'Bluesky and Mastodon', 'Posts that link a paper, a dataset or a release.'],
  ['blogs', 'Blogs', 'The RSS and Atom feeds you added under All settings.'],
  ['code', 'GitHub', 'New code and releases by the people you follow.'],
  ['video', 'YouTube channels', 'Talks and paper reviews from the channels of people you follow.'],
  ['discussions', 'Discussions', 'Threads around the papers in your projects (Bluesky, Hacker News, OpenReview).'],
  ['forums', 'Forums you name', 'Subreddits, V2EX nodes and Xiaohongshu searches, read through Agent Reach. Choose them just below.'],
]
const SITE_NAME: Record<string, string> = { arxiv: 'arXiv', hf: 'Hugging Face', scholar: 'People you follow', v2ex: 'V2EX', twitter: 'X',
  x: 'X', bilibili: 'Bilibili', xiaohongshu: 'Xiaohongshu', youtube: 'YouTube', reddit: 'Reddit' }
/** the accounts Pip reads through (their logins are in Connectors) */
const ACCOUNTS = ['x', 'xiaohongshu', 'bilibili', 'youtube', 'reddit']

export function listNames(names: string[]): string {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}

function roundLine(r: FeedRoundRow): [string, React.ReactNode, React.ReactNode] {
  const where = SITE_NAME[r.site] ?? r.site
  const what = r.what === 'search' ? <>Searched <q>{r.q}</q></>
    : r.what === 'hot' ? 'Read what’s trending'
      : r.what === 'subreddit' ? `Read r/${r.q}` : r.what === 'node' ? `Read the ${r.q} node`
        : r.site === 'arxiv' ? 'New papers in your areas' : r.site === 'hf' ? 'Today’s picks' : 'New papers by people you follow'
  const got = r.error ? <span className="bad">didn’t work</span> : !r.found ? 'nothing' : r.new == null ? <><b>{r.found}</b> found</> : <><b>{r.found}</b> found, <b>{r.new}</b> new</>
  return [where, what, got]
}

/**
 * Sources: what Pip reads for you. Only reading choices live here: Tell Pip (a short conversation that ends in a
 * draft you apply, with Undo on Pip's "Done"), what you are into lately (a list; Pip turns each into
 * searches you can see and change), what the last round did, papers, when Pip writes, and more places (forums you
 * name among them). The accounts it reads through, their logins and Agent Reach are in Connectors; a line says which,
 * and a source whose connector is not working says so and links there. Every change can be undone. People, X pages,
 * blogs and where the briefing goes are under "All settings".
 */
export function SourcesPage() {
  const [f, setF] = useState<Following | null>(null)
  const [conn, setConn] = useState<Record<string, ConnectorRow>>({})
  const [counts, setCounts] = useState<Record<string, number | string>>({})
  const [error, setError] = useState<string | null>(null)
  const [daily, setDaily] = useState<Daily>('news')
  const [ask, setAsk] = useState<{ daily: Daily; say: string; n: number } | null>(null)
  const [all, setAll] = useState<null | 'all' | { person: string }>(null)
  const [allRows, setAllRows] = useState(false)
  const [toast, toastNode] = useToast()
  // back from Connectors after connecting a site to follow something on it
  useEffect(() => {
    const said = sessionStorage.getItem('pippin.sources.said')
    sessionStorage.removeItem('pippin.sources.said')
    if (said) toast({ text: said })
  }, [toast])

  const load = useCallback(() => {
    api.feed.following().then(setF).catch((e) => setError(describeError(e)))
    api.feed.get().then((v) => setCounts(v.counts || {})).catch(() => {})
    api.connectors.list().then((v) => setConn(Object.fromEntries(v.connectors.map((c) => [c.id, c])))).catch(() => {})
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    window.addEventListener('aurora:connectors-changed', load)
    return () => window.removeEventListener('aurora:connectors-changed', load)
  }, [load])
  // the end of a daily sent us here, maybe with something already said to Pip: that daily's conversation
  useEffect(() => {
    const take = () => {
      try {
        const h = JSON.parse(sessionStorage.getItem('pippin.sources') || 'null') as { daily: Daily; say: string } | null
        sessionStorage.removeItem('pippin.sources')
        if (h) setAsk({ daily: h.daily === 'papers' ? 'papers' : 'news', say: h.say || '', n: Date.now() })
      } catch { /* nothing handed over */ }
    }
    take()
    const on = (e: Event) => { if ((e as CustomEvent).detail === 'sources') window.setTimeout(take, 0) }
    window.addEventListener('aurora:open-page', on)
    return () => window.removeEventListener('aurora:open-page', on)
  }, [])

  /** Change some settings; the toast offers to undo it. */
  const change = useCallback(async (label: string, body: FeedSettings) => {
    if (!f) return
    const prev = before(f, body)
    setError(null)
    try {
      setF(await api.feed.settings(body))
      toast({ text: label, undo: async () => { try { setF(await api.feed.settings(prev)) } catch (e) { setError(describeError(e)) } } })
    } catch (e) { setError(describeError(e)); throw e }
  }, [f, toast])
  const quiet = (label: string, body: FeedSettings) => { change(label, body).catch(() => {}) }

  if (all === 'all') return <FollowingView onBack={() => { setAll(null); load() }} onPerson={(p) => setAll({ person: p })} backLabel="← Sources" />
  if (all && typeof all === 'object') return <ScholarView personId={all.person} onBack={() => setAll('all')} onFollowing={() => setAll('all')} onOpenProject={(cid) => goProject(cid)} />

  const on = new Set(f?.sources ?? [])
  const through = ACCOUNTS.map((id) => conn[id]).filter((c): c is ConnectorRow => !!c && c.state !== 'off')
  const reading = through.filter((c) => c.state === 'on').map((c) => c.name)
  const searching = f ? new Set([
    ...(f.interests ?? []).filter((x) => x.on).flatMap((x) => x.terms.map((t) => t.k.toLowerCase())),
    ...f.keywords.map((k) => k.toLowerCase()),
    ...(f.from_objectives ? f.derived.flatMap((d) => d.keywords.slice(0, 4).map((k) => k.toLowerCase())) : []),
  ]).size : 0
  const rows = f?.round?.rows ?? []
  const lastFound: Record<string, number> = {}
  for (const r of rows) if (r.what === 'search') lastFound[r.q] = (lastFound[r.q] ?? 0) + r.found
  const xRows: FeedRoundRow[] = (f?.x_round?.searches ?? []).map((s) => ({ site: 'twitter', what: 'search', q: s.q, found: s.posts, new: null, error: s.error }))
  const xPages: FeedRoundRow[] = Object.entries(f?.x_read?.pages ?? {}).filter(([u]) => !u.includes('/search')).map(([u, p]) => ({
    site: 'twitter', what: u.includes('/home') ? 'timeline' : 'page', q: u, found: p.posts, new: null, error: p.error ?? '' }))
  const shown = [...xPages, ...xRows, ...rows]
  const twice = !!f?.digest.at2
  const cats = f ? (f.topics.length ? f.topics : [...new Set(f.derived.flatMap((d) => d.categories))]) : []

  return (
    <div className="fp src2">
      <div className="fp-page">
        <div className="crumbs">Feed / Sources</div>
        <div className="paper-col wide">
          <header className="src-head">
            <h1>What Pip reads for you</h1>
            {f && <p className="lead">Pip reads <b>{reading.length ? listNames(reading) : 'none of your accounts yet'}</b>, searches
              for <b>{searching} {searching === 1 ? 'thing' : 'things'}</b> you care about, and writes at <b>{twice ? `${f.digest.at} and ${f.digest.at2}` : f.digest.at}</b>.</p>}
          </header>
          {error && <p className="err">{error}</p>}


          {f && (
            <p className="through">{through.length
              ? <>Reading through your {listNames(through.map((c) => c.state === 'need' ? `${c.name} (needs you)` : c.name))} connection{through.length === 1 ? '' : 's'}. Pip only reads: it never posts, likes, follows or messages.</>
              : 'Everything here is public: nothing to log in to.'}{' '}
              Logins and accounts are in <button className="linkish" type="button" onClick={() => goConnector()}>Connectors</button>.</p>
          )}
          {through.filter((c) => c.state === 'need').map((c) => <ConnFlag key={c.id} c={c} />)}

          {!f ? <p className="loading">Reading your sources…</p> : (
            <>
              <TellPip f={f} setF={setF} daily={daily} setDaily={setDaily} ask={ask} />

              <section className="s2" aria-labelledby="h-into">
                <h2 id="h-into">What you’re into lately</h2>
                <p className="s2-sub">As many things as you like, each in a word or a few sentences, in any language. Pip turns each into searches on your accounts and on arXiv. Pause one when it’s not this week’s thing.</p>
                <Interests f={f} change={change} lastFound={lastFound} />
              </section>

              <section className="s2" aria-labelledby="h-round">
                <div className="s2-head"><h2 id="h-round">What Pip did lately</h2>{f.round?.at ? <span className="when">{ago(f.round.at)}</span> : null}</div>
                <p className="s2-sub">Every few hours Pip reads your accounts and runs its searches. This is the last round, so you can see where things come from.</p>
                {shown.length ? (
                  <>
                    <div className="round">{(allRows ? shown : shown.slice(0, 8)).map((r, i) => {
                      const [where, what, got] = r.what === 'timeline' || r.what === 'page'
                        ? ['X', r.what === 'timeline' ? 'Read your timeline' : <>Read <span className="url">{r.q.replace(/^https:\/\/(www\.)?x\.com/, 'x.com')}</span></>,
                          r.error ? <span className="bad">didn’t work</span> : <><b>{r.found}</b> posts</>] as const
                        : r.site === 'twitter' ? ['X', <>Searched <q>{r.q}</q></>, r.error ? <span className="bad">didn’t work</span> : <><b>{r.found}</b> posts</>] as const
                          : roundLine(r)
                      return <div key={i} className="rrow" title={r.error || undefined}><span className="where">{where}</span><span className="what">{what}</span><span className="got">{got}</span></div>
                    })}</div>
                    {shown.length > 8 && <button className="qbtn" type="button" onClick={() => setAllRows(!allRows)}>{allRows ? 'Show less' : `Show all ${shown.length}`}</button>}
                  </>
                ) : <p className="beyond-note">Nothing yet: the first round runs within a few hours, or now from the News daily’s refresh.</p>}
              </section>

              <section className="s2" aria-labelledby="h-pap">
                <h2 id="h-pap">Papers</h2>
                <p className="s2-sub">New papers, matched to your projects and to what you’re into.</p>
                <div className="sw-list">
                  {([
                    ['arxiv', 'arXiv', cats.length ? `Every new paper in your areas: ${cats.slice(0, 5).join(', ')}.` : 'New papers for what you’re into; your areas come from your projects.'],
                    ['hf', 'Hugging Face Daily Papers', 'What the community picks each day, with upvotes.'],
                    ['scholar', 'People you follow', `New papers by the ${f.people.length} ${f.people.length === 1 ? 'person' : 'people'} you follow, and citations of your projects’ papers.`],
                  ] as const).map(([k, name, about]) => {
                    const got = counts[k === 'scholar' ? 'openalex' : k]
                    return (
                      <div key={k} className="sw-row">
                        <div className="t"><b>{name}</b><span>{about}{k === 'scholar' && <> <button className="linkish" type="button" onClick={() => setAll('all')}>Manage</button></>}</span></div>
                        <span className="today">{on.has(k) ? (typeof got === 'number' && got ? <><b>{got}</b> today</> : 'nothing today') : 'off'}</span>
                        <Switch on={on.has(k)} label={name} onChange={() => quiet(`${name}: ${on.has(k) ? 'off' : 'on'}`, { sources: on.has(k) ? f.sources.filter((x) => x !== k) : [...f.sources, k] })} />
                      </div>
                    )
                  })}
                </div>
              </section>

              <section className="s2" aria-labelledby="h-when">
                <h2 id="h-when">When Pip writes</h2>
                <p className="s2-sub">One briefing feeds both dailies, the News daily and the Paper daily.</p>
                <div className="opts">
                  <button className="opt" type="button" aria-pressed={!twice} onClick={() => twice && quiet(`Written once a day, at ${f.digest.at}`, { digest: { at: f.digest.at, at2: '', skip: f.digest.skip } })}>
                    <b>Once a day</b><span>Every morning at {f.digest.at}</span></button>
                  <button className="opt" type="button" aria-pressed={twice} onClick={() => !twice && quiet(`Written at ${f.digest.at} and 20:30`, { digest: { at: f.digest.at, at2: '20:30', skip: f.digest.skip } })}>
                    <b>Morning and evening</b><span>At {f.digest.at} and {f.digest.at2 || '20:30'}</span></button>
                </div>
                <label className="sw-check"><Switch on={f.digest.skip} label="Skip quiet days"
                  onChange={() => quiet(f.digest.skip ? 'Written every day, even quiet ones' : 'Quiet days are skipped', { digest: { at: f.digest.at, at2: f.digest.at2, skip: !f.digest.skip } })} />
                  Skip a day when nothing is worth your time</label>
              </section>

              <details className="more">
                <summary>More places Pip can read</summary>
                <div className="sw-list">
                  {MORE.map(([k, name, about]) => (
                    <div key={k} className="sw-row">
                      <div className="t"><b>{name}</b><span>{about}</span></div>
                      <span className="today">{on.has(k) ? (typeof counts[k] === 'number' && counts[k] ? <><b>{counts[k]}</b> today</> : '') : 'off'}</span>
                      <Switch on={on.has(k)} label={name} onChange={() => quiet(`${name}: ${on.has(k) ? 'off' : 'on'}`, { sources: on.has(k) ? f.sources.filter((x) => x !== k) : [...f.sources, k] })} />
                    </div>
                  ))}
                </div>
                <div className="forums-h"><b>Forums you name</b><span>Read only when “Forums you name” is on.</span></div>
                <Forums f={f} conn={conn} change={change} />
                <button className="more-link" type="button" onClick={() => setAll('all')}>All settings: people, X pages and searches, blogs, where the briefing goes →</button>
              </details>

            </>
          )}
        </div>
      </div>
      {toastNode}
    </div>
  )
}
