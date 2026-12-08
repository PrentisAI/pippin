import { useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { ProjectEnvironment } from '../../types'
import { goEnvironments } from './EnvironmentsPage'
import './environments.css'

const ELSEWHERE = '__tell_pip__'

/** "Runs on <This Mac> by default" on a project's page, changeable in place (prototype v30). */
export function EnvDefaultLine({ projectId, project }: { projectId: string; project: string }) {
  const [pe, setPe] = useState<ProjectEnvironment | null>(null)
  const [msg, setMsg] = useState('')
  useEffect(() => {
    let live = true
    api.environments.project(projectId).then((v) => { if (live) setPe(v) }).catch(() => { /* the line is a bonus */ })
    return () => { live = false }
  }, [projectId])
  if (!pe) return null
  return (
    <p className="env-line">
      <span>Runs on</span>
      <select aria-label={`Where ${project} runs by default`} value={pe.default} onChange={async (e) => {
        const id = e.target.value
        if (id === ELSEWHERE) { goEnvironments({ projectId, project }); return }
        setMsg('')
        try {
          await api.environments.setDefault(id, projectId)
          setPe({ ...pe, default: id })
          setMsg(`New runs of this project run on ${pe.environments.find((x) => x.id === id)?.name ?? id}.`)
        } catch (x) { setMsg(describeError(x)) }
      }}>
        {pe.environments.map((x) => <option key={x.id} value={x.id}>{x.name} · {x.where}</option>)}
        <option value={ELSEWHERE}>Somewhere else… tell Pip</option>
      </select>
      <span>by default</span>
      {msg && <span className="env-said" role="status">{msg}</span>}
    </p>
  )
}
