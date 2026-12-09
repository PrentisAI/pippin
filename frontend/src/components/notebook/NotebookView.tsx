/** Notes (the Notebook): one list of what you and Pip wrote down (a record of every run, written from the run; your
 *  clips; your notes), filtered by kind and project; each opens in full, with ← Notes back. Opened on a run from
 *  anywhere with openNotebook(). */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { NbClip, NbNote, NbOverview, NbRecord } from '../../types'
import { NotesList } from '../knowledge/NotesList'
import { MemoryView } from '../memory/MemoryView'
import { ClipsView } from './Clips'
import { Editor } from './Editor'
import { RunPage } from './RunPage'

type Sel = { kind: 'run'; cid: string; rid: string } | { kind: 'clips' } | { kind: 'note'; id: string } | { kind: 'saved' }

let pending: Sel | null = null
/** Open the notebook on a run's page (or the clips, a note), from anywhere in the console. */
export function openNotebook(sel: Sel) {
  pending = sel
  window.dispatchEvent(new CustomEvent('pippin:open-page', { detail: 'memory' }))
  window.dispatchEvent(new CustomEvent('pippin:open-notebook'))
}

export function NotebookView({ onOpenRun }: { onOpenRun: (cid: string, rid: string, report?: boolean) => void }) {
  const [data, setData] = useState<NbOverview | null>(null)
  const [records, setRecords] = useState<NbRecord[] | null>(null)
  const [clips, setClips] = useState<NbClip[]>([])
  const [error, setError] = useState<string | null>(null)
  // nothing open: the list of notes
  const [sel, setSel] = useState<Sel | null>(() => { const p = pending; pending = null; return p })
  const load = useCallback(async () => {
    try {
      const [d, c] = await Promise.all([api.notebook.get(), api.notebook.clips()])
      setData(d); setClips(c)
      window.dispatchEvent(new Event('pippin:knowledge-changed'))
    } catch (e) { setError(describeError(e)) }
    api.notebook.records().then(setRecords).catch((e) => { setRecords([]); setError(describeError(e)) })
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    const take = () => { if (pending) { setSel(pending); pending = null } }
    window.addEventListener('pippin:open-notebook', take)
    return () => window.removeEventListener('pippin:open-notebook', take)
  }, [])

  const newNote = async () => {
    try { const n = await api.notebook.newNote({}); await load(); setSel({ kind: 'note', id: n.note_id }) } catch (e) { setError(describeError(e)) }
  }
  const project = sel?.kind === 'run' ? data?.projects.find((p) => p.campaign_id === sel.cid) : undefined

  if (!sel) {
    return (
      <div className="kn-detail">
        {error && <p className="nb-err" style={{ padding: '12px 28px 0' }}>{error}</p>}
        <NotesList data={data} records={records} clips={clips} onNew={newNote}
          onRun={(cid, rid) => setSel({ kind: 'run', cid, rid })} onOpenRun={(cid, rid) => onOpenRun(cid, rid)}
          onNote={(id) => setSel({ kind: 'note', id })} onClips={() => setSel({ kind: 'clips' })} onSaved={() => setSel({ kind: 'saved' })} />
      </div>
    )
  }
  return (
    <div className="kn-detail">
      <button className="kn-back" type="button" onClick={() => { setSel(null); load() }}>← Notes</button>
      <div className="nbv-main">
        {!data ? <div className="nb-page"><p className="lit-sub">Loading…</p></div>
          : sel.kind === 'run' ? <RunPage key={`${sel.cid}/${sel.rid}`} campaignId={sel.cid} runId={sel.rid} project={project?.name ?? ''} onOpenRun={onOpenRun} clips={clips} />
          : sel.kind === 'clips' ? <ClipsView clips={clips} projects={data.projects} onChanged={load} />
          : sel.kind === 'note' ? <NotePage key={sel.id} id={sel.id} clips={clips} onChanged={load} onGone={() => { setSel(null); load() }} />
          : <MemoryView embedded />}
      </div>
    </div>
  )
}

function NotePage({ id, clips, onChanged, onGone }: { id: string; clips: NbClip[]; onChanged: () => void; onGone: () => void }) {
  const [n, setN] = useState<NbNote | null>(null)
  const [title, setTitle] = useState('')
  const [error, setError] = useState<string | null>(null)
  // a title typed and not yet saved is saved when the note is left
  const unsaved = useRef<string | null>(null)
  useEffect(() => {
    api.notebook.note(id).then((x) => { setN(x); setTitle(x.title) }).catch((e) => setError(describeError(e)))
    return () => { if (unsaved.current !== null) api.notebook.saveNote(id, { title: unsaved.current }).then(onChanged).catch(() => {}) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])
  if (error) return <div className="nb-page"><p className="nb-err">{error}</p></div>
  if (!n) return <div className="nb-page"><p className="lit-sub">Loading…</p></div>
  return (
    <article className="nb-page nb-note">
      <div className="nb-note-top">
        <input className="nb-note-title" value={title} placeholder="Untitled" aria-label="Title"
          onChange={(e) => { setTitle(e.target.value); unsaved.current = e.target.value }}
          onBlur={async () => { if (unsaved.current !== null) { unsaved.current = null; await api.notebook.saveNote(id, { title }); onChanged() } }}
          onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
        <button className="nb-btn quiet" onClick={async () => { if (window.confirm('Delete this note?')) { await api.notebook.deleteNote(id); onGone() } }}>Delete</button>
      </div>
      <Editor html={n.html} clips={clips} autofocus={!n.text} placeholder="Write as much as you like. Headings, lists and quotes from the toolbar; put in a clip where you need its words."
        onSave={async (html, text) => { await api.notebook.saveNote(id, { html, text }); if (!n.text) onChanged() }} />
    </article>
  )
}
