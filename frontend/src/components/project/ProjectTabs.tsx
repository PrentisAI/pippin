/** A project's Thinking and Notes tabs. Thinking: the chats linked to the project (open one, start one here, or link
 *  a chat that is on its own), and the brainstorm. Notes: Knowledge / Notes filtered to the project. */
import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { NbClip, NbOverview, NbRecord } from '../../types'
import type { ChatListing } from '../../types/pipChat'
import { NotesList } from '../knowledge/NotesList'
import { openNotebook } from '../notebook/NotebookView'
import './project.css'

function when(t: number): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000)
  return days < 1 ? 'today' : days < 2 ? 'yesterday' : days < 7 ? d.toLocaleDateString('en-GB', { weekday: 'long' }) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}
const openChat = (detail: { chat: string | null; fresh?: boolean; project?: string }) =>
  window.dispatchEvent(new CustomEvent('pippin:open-chat', { detail }))

export function ProjectThinking({ campaignId, name, onNewRun, readOnly = false }: { campaignId: string; name: string; onNewRun: () => void
  /** An example: nothing can be linked to it. */
  readOnly?: boolean }) {
  const [chats, setChats] = useState<ChatListing[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => { api.pipChat.list().then(setChats).catch((e) => { setChats([]); setError(describeError(e)) }) }, [])
  useEffect(() => { load() }, [load])
  const here = (chats ?? []).filter((c) => c.project === campaignId)
  const loose = readOnly ? [] : (chats ?? []).filter((c) => !c.project).slice(0, 4)
  const link = async (c: ChatListing) => {
    try { await api.pipChat.change(c.chat_id, { project: campaignId }); load() } catch (e) { setError(describeError(e)) }
  }
  return (
    <div className="pj"><div className="pj-col">
      <section className="pj-sec" style={{ marginTop: 0 }}>
        <div className="pj-head"><h2>Chats linked to this project</h2>
          {!readOnly && <div className="pj-btns"><button className="pj-btn" type="button" onClick={() => openChat({ chat: null, fresh: true, project: campaignId })}>New chat here</button></div>}</div>
        {error && <p className="pj-faint">{error}</p>}
        {chats === null ? <p className="pj-faint">Loading…</p>
          : here.length ? (
            <div className="pj-chats">
              {here.map((c) => (
                <button key={c.chat_id} type="button" className="pj-chatrow" onClick={() => openChat({ chat: c.chat_id })}>
                  <b>{c.title || 'A new chat'}</b>
                  <span className="pj-faint">{c.sides.length ? `${c.sides.length} side chat${c.sides.length === 1 ? '' : 's'} · ` : ''}last {when(c.updated_at)}</span>
                </button>
              ))}
            </div>
          ) : <p className="pj-calm">{readOnly ? 'An example has no chats of its own; duplicate it as your project to think it through.'
            : <>No chat is linked to {name || 'this project'} yet. A chat here is answered with the project’s runs and notes in mind.</>}</p>}
        {loose.length > 0 && (
          <p className="pj-note">Chats on their own can join this project at any time: {loose.map((c, i) => (
            <span key={c.chat_id}>{i ? ', ' : ''}<button type="button" className="pj-link" onClick={() => link(c)}>link “{c.title || 'A new chat'}” here</button></span>
          ))}.</p>
        )}
      </section>
      <section className="pj-sec">
        <div className="pj-head"><h2>Brainstorm</h2></div>
        <div className="pj-card">
          <p>Think it through with the Mentor, the Skeptic, Methods and the Librarian. Ideas are kept as arguments, with evidence for and against, and one can be turned into a run.</p>
          <div className="pj-btns">
            <button className="pj-btn" type="button" onClick={() => window.dispatchEvent(new CustomEvent('pippin:open-brainstorm', { detail: campaignId }))}>Open the brainstorm</button>
            {!readOnly && <button className="pj-btn primary" type="button" onClick={onNewRun}>Plan a run</button>}
          </div>
        </div>
      </section>
    </div></div>
  )
}

export function ProjectNotes({ campaignId, onOpenRun }: { campaignId: string; onOpenRun: (rid: string) => void }) {
  const [data, setData] = useState<NbOverview | null>(null)
  const [records, setRecords] = useState<NbRecord[] | null>(null)
  const [clips, setClips] = useState<NbClip[]>([])
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    Promise.all([api.notebook.get(), api.notebook.clips({ campaign_id: campaignId })])
      .then(([d, c]) => { setData(d); setClips(c) }).catch((e) => setError(describeError(e)))
    api.notebook.records().then((rs) => setRecords(rs.filter((r) => r.campaign_id === campaignId))).catch(() => setRecords([]))
  }, [campaignId])
  const newNote = async () => {
    try { const n = await api.notebook.newNote({ campaign_id: campaignId }); openNotebook({ kind: 'note', id: n.note_id }) } catch (e) { setError(describeError(e)) }
  }
  return (
    <div className="pj"><div className="pj-col">
      {error && <p className="pj-faint">{error}</p>}
      <NotesList data={data} records={records} clips={clips} project={campaignId} onNew={newNote}
        onRun={(cid, rid) => openNotebook({ kind: 'run', cid, rid })} onOpenRun={(_, rid) => onOpenRun(rid)}
        onNote={(id) => openNotebook({ kind: 'note', id })} onClips={() => openNotebook({ kind: 'clips' })}
        onSaved={() => window.dispatchEvent(new CustomEvent('pippin:open-page', { detail: 'memory' }))} />
    </div></div>
  )
}
