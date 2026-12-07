import { useState } from 'react'
import type { FeedItem } from '../../../types'
import { Endmark, ForYou, Quiet, Rubric, SrcLine, byRel, fresh, itemWhen, minutes, today, useFeed, useItemActions, useToast } from './common'

function Mast({ kicker, title, meta, children }: { kicker: string; title: string; meta: string; children?: React.ReactNode }) {
  return <header className="mast"><div className="kicker">{kicker}</div><h1>{title}</h1><p className="meta">{meta}</p>{children}</header>
}

function trim(s: string, n: number) { return s.length > n ? `${s.slice(0, n).replace(/\s+\S*$/, '')}…` : s }

/** The first sentence of a text (for "In short"). */
function sentence(s: string): string {
  const m = s.replace(/\s+/g, ' ').match(/^.{20,240}?[.!?](\s|$)/)
  return (m ? m[0] : trim(s, 200)).trim()
}

function flash(id: string) {
  const el = document.getElementById(`fi-${id}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash')
}

/**
 * News daily (Over the Fence), written like a morning paper: three sentences in short, the one or two items worth
 * your time opened up, the rest one line each, and an end.
 */
export function NewsDaily() {
  const { feed, setFeed, following, error } = useFeed()
  const [toast, toastNode] = useToast()
  const actions = useItemActions(setFeed, toast)
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const got = feed ? fresh(feed.items.filter((i) => !i.is_paper)) : { items: [], today: true }
  const live = got.items.slice().sort(byRel)
  const num = (it: FeedItem) => live.indexOf(it) + 1
  // worth your time: the best one or two that touch a project, else the best one
  const feat = live.filter((i) => i.rel >= 4 && i.fits.length).slice(0, 2)
  const featured = feat.length ? feat : live.slice(0, 1)
  const rest = live.filter((i) => !featured.includes(i))
  const lede = live.slice(0, 3).filter((i) => i.summary || i.title)

  const acts = (it: FeedItem) => (
    <div className="acts">
      {it.url && <a className="btn sm" href={it.url} target="_blank" rel="noreferrer">{it.open || 'Open'}</a>}
      {it.url && it.kind !== 'video' && <button className="btn sm" type="button" onClick={() => actions.read(it)}>Read with Pip</button>}
      <Quiet it={it} actions={actions} />
    </div>
  )
  return (
    <div className="fp">
      <div className="fp-page">
        <div className="crumbs">Feed / News daily · {today()}</div>
        <div className="paper-col">
          <Mast kicker="Over the Fence · News daily" title={got.today ? 'What changed in your field since yesterday' : 'What changed in your field lately'}
            meta={!feed ? 'Loading…' : !live.length ? 'Nothing from the people and places you follow in the last few days' : `${live.length} item${live.length === 1 ? '' : 's'} · about ${minutes(live.length, 0.5)} min${got.today ? '' : ' · nothing new since yesterday, so the last few days'}`}>
            <SrcLine following={following} daily="news" />
          </Mast>
          {error && <p className="err">{error}</p>}
          {lede.length > 0 && (
            <section className="lede" aria-label="In short">
              <div className="kicker">In short</div>
              <p>{lede.map((it) => (
                <span key={it.item_id}>{sentence(it.summary || it.title)}
                  <button className="fn" type="button" aria-label={`Go to item ${num(it)}`} onClick={() => {
                    if (!featured.includes(it)) setOpen((o) => ({ ...o, [it.item_id]: true }))
                    setTimeout(() => flash(it.item_id), 30)
                  }}>{num(it)}</button>{' '}</span>
              ))}</p>
            </section>
          )}
          {featured.length > 0 && (
            <section className="bsec">
              <Rubric label="Worth your time" />
              {featured.map((it) => (
                <article key={it.item_id} className="story" id={`fi-${it.item_id}`}>
                  <div className="numeral" aria-hidden="true">{num(it)}</div>
                  <div className="story-body">
                    <div className="meta-line">{it.label} · {it.source} · {itemWhen(it)}</div>
                    <h3>{it.url ? <a href={it.url} target="_blank" rel="noreferrer">{it.title}</a> : it.title}</h3>
                    {it.summary && <p className="dek">{trim(it.summary, 360)}</p>}
                    <ForYou it={it} />
                    {acts(it)}
                  </div>
                </article>
              ))}
            </section>
          )}
          {rest.length > 0 && (
            <section className="bsec">
              <Rubric label="Also today" />
              <div className="briefs">
                {rest.map((it) => (
                  <div key={it.item_id} className="brief-row" id={`fi-${it.item_id}`}>
                    <button className="brief-head" type="button" aria-expanded={!!open[it.item_id]} onClick={() => setOpen((o) => ({ ...o, [it.item_id]: !o[it.item_id] }))}>
                      <span className="numeral sm" aria-hidden="true">{num(it)}</span>
                      <span className="bh-title">{it.title}</span>
                      <span className="bh-proj">{it.fits[0]?.project || it.label}</span>
                    </button>
                    {open[it.item_id] && (
                      <div className="brief-more">
                        <div className="meta-line">{it.label} · {it.source} · {itemWhen(it)}</div>
                        {it.summary && <p className="dek">{trim(it.summary, 360)}</p>}
                        <ForYou it={it} />
                        {acts(it)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}
          {feed && <Endmark text={live.length ? "That's everything for today." : 'Nothing came in yet.'} daily="news" />}
        </div>
      </div>
      {toastNode}
    </div>
  )
}

/**
 * Paper daily (Fresh Picks): the one to read first, then the rest by the project they bear on, then what is worth
 * reading beyond your projects. Every paper's identity is checked before it shows (✓ arXiv / DOI).
 */
export function PaperDaily() {
  const { feed, setFeed, following, error } = useFeed()
  const [toast, toastNode] = useToast()
  const actions = useItemActions(setFeed, toast)
  const got = feed ? fresh(feed.items.filter((i) => i.is_paper)) : { items: [], today: true }
  const live = got.items.slice().sort(byRel)
  const lead = live.find((p) => p.fits.length) ?? live[0]
  const rest = live.filter((p) => p !== lead)
  const groups = new Map<string, FeedItem[]>()
  for (const p of rest) {
    const k = p.fits[0]?.project || ''
    groups.set(k, [...(groups.get(k) ?? []), p])
  }
  const ordered = [...groups.entries()].sort(([a], [b]) => (a ? 0 : 1) - (b ? 0 : 1))
  const perProj = ordered.filter(([k]) => k).map(([k, v]) => `${v.length + (lead?.fits[0]?.project === k ? 1 : 0)} for ${k}`)
  const wider = live.filter((p) => !p.fits.length).length
  const split = [...perProj, ...(wider ? [`${wider} from further afield`] : [])].join(', ')

  const cite = (p: FeedItem) => (
    <div className="pcite"><span className="ctitle">{p.title}</span>{p.people.length ? ` · ${p.people.slice(0, 3).map(([n]) => n).join(', ')}${p.people.length > 3 ? ' et al.' : ''}` : ''}
      {' · '}{p.source}{p.idv ? <> · <span className="ok">✓ {p.idv}</span></> : null} · {itemWhen(p)}</div>
  )
  return (
    <div className="fp">
      <div className="fp-page">
        <div className="crumbs">Feed / Paper daily · {today()}</div>
        <div className="paper-col">
          <Mast kicker="Fresh Picks · Paper daily" title={got.today ? "Today's papers, picked for you" : 'Recent papers, picked for you'}
            meta={feed ? `${live.length} paper${live.length === 1 ? '' : 's'}${split ? ` · ${split}` : ''} · every identity checked before it shows` : 'Loading…'}>
            <SrcLine following={following} daily="papers" />
          </Mast>
          {error && <p className="err">{error}</p>}
          {lead && (
            <article className="lead-paper" id={`fi-${lead.item_id}`}>
              <div className="lp-kicker"><span>Read this first</span><span>about {minutes(1, 12)} min</span></div>
              <h2 className="lp-take">{lead.fits[0]?.why ? sentenceOf(lead.summary) || lead.title : lead.title}</h2>
              {cite(lead)}
              {lead.fits[0]?.why ? <p className="lp-why">{lead.fits[0].why}</p> : lead.why ? <p className="lp-why">{lead.why}</p> : null}
              <div className="acts">
                <button className="btn primary sm" type="button" onClick={() => actions.read(lead)}>Read with Pip</button>
                {lead.url && <a className="btn sm" href={lead.pdf_url || lead.url} target="_blank" rel="noreferrer">{lead.open || 'Open'}</a>}
                <Quiet it={lead} actions={actions} />
              </div>
            </article>
          )}
          {ordered.map(([proj, items]) => (
            <section key={proj || 'wider'} className="bsec">
              <Rubric label={proj ? `For ${proj}` : 'Also worth reading'} tone={proj ? 'run' : 'idle'} />
              {items.map((p) => (
                <article key={p.item_id} className="paper" id={`fi-${p.item_id}`}>
                  <p className="takeaway">{sentenceOf(p.summary) || p.title}</p>
                  {cite(p)}
                  <ForYou it={p} />
                  <div className="acts"><button className="qbtn strong" type="button" onClick={() => actions.read(p)}>Read with Pip →</button><Quiet it={p} actions={actions} /></div>
                </article>
              ))}
            </section>
          ))}
          {feed && <Endmark text={live.length ? "That's everything for today." : 'No papers came in yet.'} daily="papers" />}
        </div>
      </div>
      {toastNode}
    </div>
  )
}

/** A paper's first sentence, as its takeaway ('' when it has no summary). */
function sentenceOf(s: string): string {
  return s ? sentence(s) : ''
}
