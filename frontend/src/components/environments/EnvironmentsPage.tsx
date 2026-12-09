import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { EnvTalk, Environment, EnvironmentsView } from '../../types'
import { ago } from '../feed/common'
import { Rubric, useToast } from '../feed/daily/common'
import { EnvTalkView, EnvTellBox, envMark, type SaveButton } from './EnvTalk'
import '../feed/daily/daily.css'
import '../connectors/connectors.css'
import './environments.css'

/*
 * Environments: where your experiments run (prototype v29–v30), its own page just above Connectors. Each environment
 * is one row: where it runs, how software is set up, what each run gets, which projects use it by default and which
 * runs used it. A new one is set up by telling Pip; Change is a conversation too, and Remove never touches the
 * machine. This Mac is there from the start.
 */

const ASK = 'pippin.env.ask'
interface Ask { projectId?: string; project?: string; text?: string }

/** Open Environments with Pip ready to set one up (from a project's "Somewhere else… tell Pip"). */
export function goEnvironments(ask: Ask = {}) {
  try { sessionStorage.setItem(ASK, JSON.stringify(ask)) } catch { /* private window */ }
  window.dispatchEvent(new CustomEvent('pippin:open-page', { detail: 'environments' }))
}
function takeAsk(): Ask | null {
  try { const a = sessionStorage.getItem(ASK); sessionStorage.removeItem(ASK); return a ? JSON.parse(a) : null } catch { return null }
}
const openProject = (campaignId: string) => window.dispatchEvent(new CustomEvent('pippin:open-run', { detail: { campaignId } }))

export function EnvironmentsPage() {
  const [view, setView] = useState<EnvironmentsView | null>(null)
  const [error, setError] = useState('')
  const [talk, setTalk] = useState<EnvTalk | null>(null)
  const [confirm, setConfirm] = useState('')
  const [back, setBack] = useState<{ id: string; name: string } | null>(null)
  const [toast, toastNode] = useToast()
  const say = useCallback((text: string) => toast({ text }), [toast])

  const reload = useCallback(async () => {
    try { setView(await api.environments.list()) } catch (e) { setError(describeError(e)) }
  }, [])
  useEffect(() => { reload() }, [reload])
  // asked for from a project: Pip starts at once, and saving can make it that project's default
  useEffect(() => {
    const take = () => {
      const a = takeAsk()
      if (!a) return
      setBack(a.projectId ? { id: a.projectId, name: a.project ?? 'the project' } : null)
      api.environments.talk(a.text ?? '', 'page', a.projectId ?? '').then(setTalk).catch((e) => setError(describeError(e)))
    }
    take()
    const on = (e: Event) => { if ((e as CustomEvent).detail === 'environments') window.setTimeout(take, 0) }
    window.addEventListener('pippin:open-page', on)
    return () => window.removeEventListener('pippin:open-page', on)
  }, [])

  if (!view) return (
    <div className="fp cx envp"><div className="fp-page"><div className="crumbs">Environments</div>
      <div className="paper-col wide">{error ? <p className="err">{error}</p> : <p className="loading">Looking at where your runs can run…</p>}</div></div></div>
  )

  const saves: SaveButton[] = talk?.project_id
    ? [{ mode: 'proj', label: `Save, and use it for ${talk.project}`, primary: true }, { mode: 'save', label: 'Save' }]
    : [{ mode: 'save', label: 'Save', primary: true }, { mode: 'new', label: 'Save, and use it for new projects' }]

  const row = (e: Environment) => {
    const defaults = [...e.default_for.map((d) => d.project), ...(e.default_new ? ['New projects'] : [])]
    return (
      <div key={e.id} id={`env-${e.id}`} className="cn-row envp-row">
        <span className="cn-mark" aria-hidden="true">{envMark(e.kind)}</span>
        <div className="cn-main"><b>{e.name}</b><span className="cn-via">{e.where}</span>
          <p>{e.software_text} · {e.resources}</p>
          {e.notes && <p className="env-note-line">Your note: {e.notes}</p>}
          <div className="cn-used">{defaults.length ? <>Default for {defaults.map((d) => <span key={d} className="cn-chip">{d}</span>)}</>
            : 'Not a default; pick it when you start a run'}</div>
          <div className="cn-used">{e.used.length ? <>Used by {e.used.map((u) => (
            <button key={u.run_id} type="button" className="cn-chip linkish-chip" title={`${u.project}: ${u.run}, ${ago(u.at)}`}
              onClick={() => window.dispatchEvent(new CustomEvent('pippin:open-run', { detail: { campaignId: u.project_id, runId: u.run_id } }))}>
              {u.project}: {u.run}</button>))}</>
            : e.made_for ? `Made for ${e.made_for}; not used by a run yet` : 'Not used by a run yet'}</div></div>
        <div className="cn-st">{e.state.ok ? <span className="pill ok" title={e.state.text}>Works</span>
          : <span className="pill decide" title={e.state.text}>Needs you</span>}</div>
        <div className="cn-acts">
          <button className="btn sm" type="button" onClick={async () => {
            setConfirm('')
            try { setTalk(await api.environments.change(e.id)); setBack(null) } catch (x) { say(describeError(x)) }
          }}>Change</button>
          {!e.builtin && <button className="qbtn" type="button" onClick={() => setConfirm(confirm === e.id ? '' : e.id)}>Remove</button>}
        </div>
        {!e.state.ok && <p className="cn-need" style={{ gridColumn: '2 / -1', margin: 0 }}>{e.state.text}</p>}
        {confirm === e.id && (
          <div className="env-confirm">
            <p>Remove {e.name}? Pippin forgets it; nothing on {e.host || 'the machine'} is touched, and the runs that used it keep their
              files.{defaults.length ? ` ${defaults.join(', ')} will run on This Mac.` : ''}</p>
            <div className="env-acts"><button className="btn sm" type="button" onClick={async () => {
              try { const v = await api.environments.remove(e.id); setView(v); setConfirm(''); say(`Removed ${e.name}. Nothing on ${e.host || 'the machine'} was touched.`) }
              catch (x) { say(describeError(x)) }
            }}>Remove</button><button className="qbtn" type="button" onClick={() => setConfirm('')}>Keep it</button></div>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="fp cx envp">
      <div className="fp-page">
        <div className="crumbs">Environments</div>
        <div className="paper-col wide">
          <header className="hub-head">
            <div><h1>Environments</h1>
              <p className="sub">Where your experiments run: this Mac, a GPU machine, your lab’s cluster. Each project runs in its default
                environment, and you can switch for one run when you start it.</p></div>
          </header>
          {error && <p className="err">{error}</p>}
          <section className="srcsec" aria-label="Your environments">
            <Rubric label="Your environments" />
            <p className="cn-gnote">Add one by telling Pip in your own words. Pip checks what it can, asks only what it can’t find out, and tests it
              before anything is saved. Pip never types a password; it connects with your SSH key.</p>
            {view.environments.map(row)}
            {back && !talk && <p className="env-back"><button className="linkish" type="button" onClick={() => openProject(back.id)}>Back to {back.name}</button></p>}
            {talk ? (
              <EnvTalkView talk={talk} setTalk={setTalk} saves={saves}
                saveNote={talk.edit ? '' : 'Nothing is saved until you do. You can change it later by talking to Pip again.'}
                onClose={() => { setTalk(null); reload() }}
                onSaved={(v, mode) => {
                  setView(v); setTalk(null)
                  const n = v.saved?.name ?? 'It'
                  say(mode === 'proj' && back ? `Saved. ${back.name} now runs on ${n}.` : mode === 'new' ? `Saved ${n}, the default for new projects.` : `Saved ${n}.`)
                }} />
            ) : view.may_add_machines ? (
              <EnvTellBox placeholder="Tell Pip where else you run experiments…" onStart={async (text) => { setTalk(await api.environments.talk(text)) }} />
            ) : (
              <p className="cn-gnote">Machines over SSH and clusters are set up by whoever runs this Pippin, because Pip uses its SSH keys.</p>
            )}
          </section>
        </div>
      </div>
      {toastNode}
    </div>
  )
}
