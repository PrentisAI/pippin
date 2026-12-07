import { Need } from '../../TodayView'
import { goProject, today } from './common'
import { MiniRail, changesByProject, clock, phaseLabel, runName, since, useWork } from './work'

/**
 * Project updates (The Orchard): everything across your projects that waits on you, answerable here; the runs
 * working now; and what changed since yesterday, by project.
 */
export function ProjectUpdates() {
  const w = useWork()
  const needs = w.today?.needs ?? []
  const n = needs.length, r = w.running.length
  const head = (n ? `${n} thing${n > 1 ? 's' : ''} need${n > 1 ? '' : 's'} you.` : 'Nothing needs you.')
    + (r ? ` ${r === 1 ? 'One run is' : `${r} runs are`} working.` : '')
  const groups = changesByProject(w)
  const done = () => { w.reload(); window.dispatchEvent(new Event('aurora:needs-changed')) }
  return (
    <div className="fp">
      <div className="fp-page">
        <div className="crumbs">Feed / Project updates · {today()}</div>
        <div style={{ display: 'grid', gap: 8 }}>
          <h1>{w.today ? head : 'Loading…'}</h1>
          <p className="sub">{w.today
            ? (w.today.changed.length ? `Since yesterday: ${w.today.changed.length} change${w.today.changed.length > 1 ? 's' : ''} across ${groups.length} place${groups.length > 1 ? 's' : ''}.` : 'Nothing changed since yesterday.')
            : ' '}</p>
          {w.error && <p className="err">{w.error}</p>}
        </div>

        <section className="section fp-needs" aria-labelledby="pu-needs">
          <div className="section-head"><h2 id="pu-needs">Needs you <span className="count">{n}</span></h2>
            <span className="faint" style={{ fontSize: 12.5 }}>Answer here, in your chat app, or from the notification</span></div>
          {n ? needs.map((x) => <Need key={`${x.kind}:${x.id}`} need={x} onDone={done} onOpenRun={(cid, rid) => goProject(cid, rid)} />)
            : <p className="calm">Nothing is waiting on you.</p>}
        </section>

        <section className="section" aria-labelledby="pu-work">
          <div className="section-head"><h2 id="pu-work">Working now</h2></div>
          {r ? w.running.map(({ project, run }) => {
            const max = run.max_cost_usd || 0
            return (
              <button key={run.run_id} type="button" className="card workcard" onClick={() => goProject(project.campaign_id, run.run_id)}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                  <b>{project.name} · {runName(run)}</b>
                  <span className={`pill ${run.status === 'awaiting_human' ? 'decide' : 'run'}`}>{run.status === 'awaiting_human' ? 'Waiting on you' : phaseLabel(run.phase)}</span>
                </div>
                <MiniRail phase={run.phase} />
                <div className="meters">
                  <div className="meter"><span>Cost</span><b>${run.cost_usd.toFixed(2)}{max ? ` of $${max.toFixed(0)}` : ''}</b>
                    {max > 0 && <div className="track"><span style={{ width: `${Math.min(100, run.cost_usd / max * 100)}%` }} /></div>}</div>
                  <div className="meter"><span>Running for</span><b>{since(run.started_at)}</b></div>
                  <div className="meter"><span>Decisions</span><b>{run.autonomy_mode === 'supervised' ? 'Waits for you' : 'Decides and tells you'}</b></div>
                </div>
              </button>
            )
          }) : <p className="calm">No run is working right now.</p>}
        </section>

        <section className="section" aria-labelledby="pu-since">
          <div className="section-head"><h2 id="pu-since">Since yesterday</h2></div>
          {groups.length ? (
            <div className="grid2">
              {groups.map(([cid, name, cs]) => (
                <div key={cid || 'other'} className="card section">
                  <div className="section-head"><b>{name}</b>
                    {cid ? <button className="qbtn" type="button" onClick={() => goProject(cid)}>Project →</button> : null}</div>
                  {cs.map((c, i) => (
                    <div key={i} className="verdict">
                      <span className="faint">{clock(c.at)}</span>
                      {c.run_id && c.campaign_id
                        ? <button type="button" style={c.tone === 'bad' ? { color: 'var(--red)' } : undefined} onClick={() => goProject(c.campaign_id!, c.run_id)}>{c.text}</button>
                        : <span>{c.text}</span>}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          ) : <p className="calm">Nothing changed since yesterday.</p>}
        </section>
      </div>
    </div>
  )
}
