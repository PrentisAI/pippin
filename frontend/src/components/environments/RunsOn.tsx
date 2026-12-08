import { useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { EnvTalk, ProjectEnvironment } from '../../types'
import { EnvTalkView, EnvTellBox } from './EnvTalk'
import './environments.css'

/**
 * "Runs on" in New run (prototype v30): the saved environments, the project's default chosen, and "+ New environment",
 * which sets one up with Pip right here. Saving it offers this run or the project's default; either way it is kept
 * in Environments. When the choice isn't the project's default, "Make it the default for <project>".
 */
export function RunsOn({ campaignId, value, onChange }: { campaignId: string; value: string; onChange: (envId: string) => void }) {
  const [pe, setPe] = useState<ProjectEnvironment | null>(null)
  const [talk, setTalk] = useState<EnvTalk | null>(null)
  const [adding, setAdding] = useState(false)
  const [msg, setMsg] = useState('')
  const load = async (pick?: string) => {
    const v = await api.environments.project(campaignId)
    setPe(v)
    onChange(pick ?? (value && v.environments.some((x) => x.id === value) ? value : v.default))
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load().catch(() => setPe(null)) }, [campaignId])
  if (!pe) return null
  const project = pe.project || 'this project'
  const chosen = pe.environments.find((x) => x.id === value)
  return (
    <div className="proposal-meta envs env-runs">
      <span>Runs on:</span>
      <div className="seg" role="group" aria-label="Where this run runs">
        {pe.environments.map((x) => (
          <button key={x.id} type="button" aria-pressed={!adding && x.id === value} title={`${x.where} · ${x.resources}`}
            onClick={() => { setAdding(false); setMsg(''); onChange(x.id) }}>{x.short || x.name}</button>
        ))}
        <button type="button" aria-pressed={adding} onClick={() => { setAdding(true); setMsg('') }}>+ New environment</button>
      </div>
      {!adding && chosen && (
        <span className="env-hint">{chosen.where} · {chosen.resources}
          {chosen.id === pe.default ? ` · the default for ${project}` : <> · <button className="linkish" type="button" onClick={async () => {
            try { await api.environments.setDefault(chosen.id, campaignId); setPe({ ...pe, default: chosen.id }); setMsg(`${project} now runs on ${chosen.name} by default.`) }
            catch (e) { setMsg(describeError(e)) }
          }}>Make it the default for {project}</button></>}</span>
      )}
      {msg && <span className="env-hint" role="status">{msg}</span>}
      {adding && (talk ? (
        <EnvTalkView talk={talk} setTalk={setTalk}
          saves={[{ mode: 'run', label: 'Save, and use it for this run', primary: true }, { mode: 'proj', label: `Save, and make it ${project}’s default` }]}
          saveNote="Either way it is kept in Environments, where you can change it by talking to Pip."
          onClose={() => { setTalk(null); setAdding(false) }}
          onSaved={async (v, mode) => {
            setTalk(null); setAdding(false)
            const id = v.saved?.id
            await load(id).catch(() => {})
            setMsg(mode === 'proj' ? `Saved ${v.saved?.name ?? 'it'}; ${project} now runs there by default.` : `Saved ${v.saved?.name ?? 'it'}; this run runs there.`)
          }} />
      ) : (
        <EnvTellBox placeholder="Tell Pip where this run should run…"
          onStart={async (text) => { setTalk(await api.environments.talk(text, 'new-run', campaignId)) }} />
      ))}
    </div>
  )
}
