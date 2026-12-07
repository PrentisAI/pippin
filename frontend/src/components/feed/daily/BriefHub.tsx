import { useState } from 'react'
import { BriefingView } from '../BriefingView'
import { ForYou, MODULE_ICONS, Quiet, Rubric, byRel, fresh, goPage, goProject, minutes, today, useFeed, useItemActions, useToast } from './common'
import { changesByProject, phaseLabel, runName, useWork } from './work'

const EDITION = {
  morning: { label: 'Morning edition', hello: 'Good morning. Here is what grew overnight.' },
  evening: { label: 'Evening edition', hello: 'Good evening. Here is what moved today.' },
}

/**
 * The Briefing: the Feed's front page. The three sections by name (The Orchard: your projects; Fresh Picks: the
 * paper daily; Over the Fence: the news daily) with how much is in each, what waits on you, one or two things from
 * each section, and your projects a little further. The briefings Pippin wrote are under Past editions.
 */
export function BriefHub() {
  const w = useWork()
  const { feed, setFeed, error } = useFeed()
  const [toast, toastNode] = useToast()
  const actions = useItemActions(setFeed, toast)
  const [past, setPast] = useState(false)
  const ed = EDITION[new Date().getHours() < 14 ? 'morning' : 'evening']

  const items = feed ? fresh(feed.items).items : []
  const papers = items.filter((i) => i.is_paper).sort(byRel)
  const news = items.filter((i) => !i.is_paper).sort(byRel)
  const lead = papers[0]
  const picks = news.slice(0, 2)
  const needs = w.today?.needs ?? []
  const waiting = needs.length
  const last = feed?.digest?.last

  // a project shows here when something changed, runs, or waits on you
  const changed = changesByProject(w).filter(([cid]) => cid)
  const orchard = w.projects.filter((p) => !p.example && (p.needs_attention || p.active_experiments > 0 || changed.some(([cid]) => cid === p.campaign_id)))

  return (
    <div className="fp">
      <div className="fp-page">
        <div className="crumbs">Feed / Briefing</div>
        <div className="paper-col wide">
          <header className="hub-head">
            <div><h1>{ed.hello}</h1><p className="sub">New papers, the world around your work, and a little progress on every project.</p></div>
          </header>
          <p className="edline"><b>{today()}</b><span>{ed.label}</span>
            {last ? <span>Last briefing sent {new Date(last.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span> : null}
            <button className="qbtn" type="button" aria-expanded={past} onClick={() => setPast(!past)}>{past ? 'Hide past editions' : 'Past editions'}</button></p>
          {past && <section aria-label="Past editions" className="fp-past"><BriefingView onSaved={() => {}} onFollowing={() => goPage('sources')}
            toast={(t) => toast({ text: t.text, undo: t.action ? t.action[1] : undefined })} /></section>}

          <nav className="modules" aria-label="Sections of the briefing">
            <button type="button" className="module" onClick={() => goPage('feed')}>{MODULE_ICONS.orchard}<b>The Orchard</b><span className="plain">Project updates</span>
              <span className="count">{[waiting ? `${waiting} waiting on you` : '', w.running.length ? `${w.running.length} run${w.running.length > 1 ? 's' : ''} working` : ''].filter(Boolean).join(' · ') || 'All quiet'}</span></button>
            <button type="button" className="module" onClick={() => goPage('feed-papers')}>{MODULE_ICONS.picks}<b>Fresh Picks</b><span className="plain">Paper daily</span>
              <span className="count">{feed ? (papers.length ? `${papers.length} paper${papers.length > 1 ? 's' : ''} · about ${minutes(papers.length, 1.2)} min` : 'Nothing new yet') : '…'}</span></button>
            <button type="button" className="module" onClick={() => goPage('feed-news')}>{MODULE_ICONS.fence}<b>Over the Fence</b><span className="plain">News daily</span>
              <span className="count">{feed ? (news.length ? `${news.length} item${news.length > 1 ? 's' : ''} · about ${minutes(news.length, 0.5)} min` : 'Nothing new yet') : '…'}</span></button>
          </nav>

          <section className="bsec" aria-label="Waiting on you">
            <Rubric label={waiting ? `Waiting on you · ${waiting}` : 'Waiting on you'} tone="decide" />
            {waiting ? (
              <div className="waits">
                {needs.map((x) => (
                  <button key={`${x.kind}:${x.id}`} type="button" className="waitcard" onClick={() => goPage('feed')}>
                    <span className="wk">{x.kind === 'decision' ? `${x.project} · ${x.run}` : x.kind === 'skill' ? 'Skills · a skill to approve' : 'A paper alert'}</span>
                    <b>{x.title}</b><span className="go">Answer →</span>
                  </button>
                ))}
              </div>
            ) : <p className="calm">{w.today ? `Nothing is waiting on you.${w.running.length ? ` ${w.running.length === 1 ? 'One run keeps' : `${w.running.length} runs keep`} going on ${w.running.length === 1 ? 'its' : 'their'} own.` : ''}` : 'Looking…'}</p>}
          </section>

          {lead && (
            <section className="bsec" aria-label="Fresh Picks">
              <Rubric label="Fresh Picks · read this one first" tone="audit" />
              <article className="pick">
                <div className="meta-line">{lead.source}{lead.idv ? ` · ✓ ${lead.idv}` : ''}</div>
                <h3>{lead.title}</h3>
                {lead.summary && <p className="dek">{lead.summary.length > 320 ? `${lead.summary.slice(0, 320)}…` : lead.summary}</p>}
                <ForYou it={lead} />
                <div className="tagrow"><span className="end"><Quiet it={lead} actions={actions} />
                  <button className="qbtn strong" type="button" onClick={() => actions.read(lead)}>Read with Pip →</button></span></div>
              </article>
              <button className="more" type="button" onClick={() => goPage('feed-papers')}>All {papers.length} paper{papers.length > 1 ? 's' : ''} in Fresh Picks</button>
            </section>
          )}

          {picks.length > 0 && (
            <section className="bsec" aria-label="Over the Fence">
              <Rubric label="Over the Fence · the world around your work" tone="run" />
              {picks.map((it) => (
                <article key={it.item_id} className="pick">
                  <div className="meta-line">{it.label} · {it.source}</div>
                  <h3>{it.title}</h3>
                  {it.summary && <p className="dek">{it.summary.length > 280 ? `${it.summary.slice(0, 280)}…` : it.summary}</p>}
                  <ForYou it={it} />
                  <div className="tagrow"><span className="end"><Quiet it={it} actions={actions} />
                    {it.url && <a className="btn sm" href={it.url} target="_blank" rel="noreferrer">{it.open || 'Open'}</a>}</span></div>
                </article>
              ))}
              <button className="more" type="button" onClick={() => goPage('feed-news')}>All {news.length} item{news.length > 1 ? 's' : ''} in Over the Fence</button>
            </section>
          )}
          {feed && !lead && !picks.length && (
            <section className="bsec"><Rubric label="Fresh Picks and Over the Fence" />
              <p className="calm">Nothing new came in yet. <button className="linkish" type="button" onClick={() => goPage('sources')}>Choose what Pip reads for you</button>.</p></section>
          )}
          {error && <p className="err">{error}</p>}

          <section className="bsec" aria-label="The Orchard">
            <Rubric label="The Orchard · your projects, a little further" tone="ok" />
            {orchard.length ? orchard.map((p) => {
              const cs = changed.find(([cid]) => cid === p.campaign_id)?.[2] ?? []
              const runs = w.running.filter((r) => r.project.campaign_id === p.campaign_id)
              return (
                <article key={p.campaign_id} className="orch">
                  <div className="orch-head"><h3><button type="button" onClick={() => goProject(p.campaign_id)}>{p.name}</button></h3>
                    <span className={`pill ${p.needs_attention ? 'decide' : runs.length ? 'run' : 'idle'}`}>{p.needs_attention ? 'Waiting on you' : runs.length ? `Working · ${runName(runs[0].run)}` : 'Quiet'}</span></div>
                  <ul className="steps">
                    {cs.slice(0, 3).map((c, i) => <li key={i} className={c.tone === 'bad' ? 'bad' : ''}><span>{c.text}</span></li>)}
                    <li className="next"><span>{p.needs_attention ? 'Next: it waits for your answer' : runs.length ? `Next: ${phaseLabel(runs[0].run.phase).toLowerCase()}, then the rest of the run` : 'Next: nothing scheduled'}</span></li>
                  </ul>
                </article>
              )
            }) : <p className="calm">{w.projects.some((p) => !p.example) ? 'Your projects are quiet today.' : 'No projects yet. A question becomes one under Projects, + New question.'}</p>}
            <button className="more" type="button" onClick={() => goPage('feed')}>All project updates in The Orchard</button>
          </section>

          <footer className="sign"><p>A little further, every day.</p><small>Chosen for your projects. Keep what helps, skip the rest.</small></footer>
        </div>
      </div>
      {toastNode}
    </div>
  )
}
