import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../../api/client'
import type { ReachChannel, ReachSkillPlace, ReachStatus } from '../../../types'
import { Rubric } from './common'
import './reach.css'

const STATUS: Record<string, [string, string]> = {
  ready: ['Ready', 'ok'], search_ready: ['Ready to search', 'ok'], unverified: ['Added, not tried yet', 'idle'],
  needs_login: ['Needs you to log in', 'decide'], needs_user_action: ['Needs you', 'decide'], needs_setup: ['Being set up', 'idle'],
  not_added: ['Not added', 'idle'], cooldown: ['Resting (rate limit)', 'idle'], broken: ['Not working', 'idle'],
}

/** Where Agent Reach's setup put its skill for other AI tools, each with a way to take it out again. */
export function ReachSkills({ places, onChanged }: { places: ReachSkillPlace[]; onChanged: () => void }) {
  const [busy, setBusy] = useState('')
  const [said, setSaid] = useState('')
  if (!places.length) return null
  const out = async (folder: string) => {
    setBusy(folder); setSaid('')
    try {
      const r = await api.setup.unlinkReachSkill(folder)
      setSaid(r.remembered ? `Taken out of ${folder}.` : `Taken out of ${folder}. An “agent-reach update” may put it back; take it out again then.`)
      onChanged()
    } catch (e) { setSaid(describeError(e)) } finally { setBusy('') }
  }
  return (
    <div className="ar-skills">
      <p className="beyond-note">Its setup also put its skill into these AI tools’ skills folders, so they can use it too. Keep it, or take it out of any of them (only Agent Reach’s own link or copy is removed):</p>
      <ul>{places.map((p) => (
        <li key={p.path}><code>{p.folder}</code><button className="qbtn" type="button" disabled={!!busy} onClick={() => out(p.folder)}>{busy === p.folder ? 'Taking it out…' : 'Take it out'}</button></li>
      ))}</ul>
      {said && <p className="beyond-note" role="status">{said}</p>}
    </div>
  )
}

/**
 * Agent Reach, in Connectors: an optional local tool that lets the feed read what Pippin cannot reach itself
 * (Reddit, V2EX, Xiaohongshu, X searches without a key, and the words of videos and podcasts). Its channels and
 * their state, adding and removing them, logging in (the person does it, in its own browser window), a
 * transcription key, and its skill in other AI tools. The forums the feed reads through it are chosen in Sources.
 */
export function AgentReach({ bare = false }: {
  /** in Connectors: no heading */
  bare?: boolean
}) {
  const [r, setR] = useState<ReachStatus | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [next, setNext] = useState<{ channel: string; text: string; sync: boolean } | null>(null)

  const load = useCallback(() => { api.reach.get().then(setR).catch((e) => setError(describeError(e))) }, [])
  useEffect(() => { load() }, [load])
  const pending = r && (r.install === 'running' || r.channels.some((c) => c.job === 'adding' || c.job === 'removing'))
  useEffect(() => {
    if (!pending) return
    const t = setInterval(load, 4000)
    return () => clearInterval(t)
  }, [pending, load])

  const act = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what); setError('')
    try { await fn() } catch (e) { setError(describeError(e)) } finally { setBusy('') }
  }
  if (!r) return error ? <section className="srcsec"><Rubric label="Agent Reach" /><p className="err">{error}</p></section> : null

  const head = bare ? null : (
    <>
      <Rubric label="More sources, through Agent Reach" />
      <p className="beyond-note">
        <a href={r.homepage} target="_blank" rel="noreferrer">Agent Reach</a> is an optional open-source tool (MIT) on this machine that reads what Pippin cannot reach on its own: Reddit, V2EX and Xiaohongshu; X searches without an X key, when the browser extension has not read X lately; and the words of the videos and podcast episodes Pip picks, so the briefing says what they cover rather than what they are called.
      </p>
    </>
  )

  if (!r.installed) {
    return (
      <section className="srcsec ar" aria-label="Agent Reach">
        {head}
        {!r.local ? <p className="beyond-note">Not installed on the server. Whoever runs it can install it from the setup checklist.</p> : (
          <div className="ar-install">
            <button className="btn sm" type="button" disabled={!!busy || r.install === 'running'}
              onClick={() => act('install', async () => { await api.setup.installAgentReach(); load() })}>
              {r.install === 'running' ? 'Installing… (a minute or two)' : r.install === 'failed' ? 'Try installing again' : `Install Agent Reach ${r.pinned}`}</button>
            <small>{r.note}</small>
          </div>
        )}
        {r.install === 'failed' && r.install_error && <pre className="ar-log">{r.install_error}</pre>}
        {error && <p className="err">{error}</p>}
      </section>
    )
  }

  const login = (c: ReachChannel, sync = false) => act(`login-${c.channel}`, async () => {
    const x = await api.reach.login(c.channel, sync)
    setR(x.reach)
    setNext(sync ? null : { channel: c.channel, text: x.next, sync: x.sync })
  })
  const xyz = r.channels.find((c) => c.channel === 'xiaoyuzhou')
  return (
    <section className="srcsec ar" aria-label="Agent Reach">
      {head}
      <p className="beyond-note">Version {r.version}{r.version !== r.pinned ? ` (Pippin is tested with ${r.pinned})` : ''}. Its sites, as it last checked them:</p>
      <div className="src-list">
        {r.channels.map((c) => {
          const [label, tone] = STATUS[c.status] ?? [c.status || 'Unknown', 'idle']
          const added = c.status !== 'not_added'
          return (
            <div key={c.channel} className={`src-row${added ? '' : ' paused'}`}>
              <div className="src-main"><span className="src-kind">{c.login ? 'Logs in as you' : 'Public'}</span><b>{c.name}</b>
                <small>{c.job === 'adding' ? 'Adding (it installs what it needs)…' : c.job === 'removing' ? 'Removing…'
                  : c.job === 'failed' ? c.job_error : c.problems[0] || (c.status === 'needs_login' ? 'Log in once, in Agent Reach’s own browser window' : '')}</small></div>
              <div className="src-yield"><span className={`pill ${tone}`}>{label}</span></div>
              {r.local && (
                <div className="src-acts">
                  {added && c.login && <button className="qbtn" type="button" disabled={!!busy} onClick={() => login(c)}>Log in</button>}
                  <button className="qbtn" type="button" disabled={!!busy || c.job === 'adding' || c.job === 'removing'}
                    onClick={() => act(`ch-${c.channel}`, async () => setR(await api.reach.channel(c.channel, !added)))}>{added ? 'Remove' : 'Add'}</button>
                </div>
              )}
            </div>
          )
        })}
      </div>
      {r.channels.some((c) => c.login) && (
        <p className="beyond-note ar-login">X, Reddit and Xiaohongshu read as a logged-in person. You log in yourself, in Agent Reach’s own browser window; Pippin never sees or stores a password. Consider a secondary account: automated reading can get an account limited. Pip asks these sites at most once every few hours.</p>
      )}
      {next && (
        <div className="ar-next" role="status">
          <p>{next.text || 'Log in in the window that opened.'}</p>
          {next.sync ? <button className="btn sm" type="button" disabled={!!busy} onClick={() => login({ channel: next.channel } as ReachChannel, true)}>I have logged in</button>
            : <button className="qbtn" type="button" onClick={() => { setNext(null); load() }}>Done</button>}
        </div>
      )}

      {xyz && (
        <div className="ar-key">
          <p className="focus-h">Podcast transcripts</p>
          {xyz.status === 'ready' ? <p className="beyond-note">Xiaoyuzhou episodes can be transcribed: Agent Reach has a speech key.</p>
            : r.keys.length > 0 && r.local ? (
              <p className="beyond-note">Transcribing Xiaoyuzhou episodes needs a speech key (Groq or OpenAI). Pippin has {r.keys.map((k) => k === 'groq' ? 'a Groq key' : 'an OpenAI key').join(' and ')}: give it to Agent Reach? It goes to it directly, never shown or logged.{' '}
                {r.keys.map((k) => <button key={k} className="btn sm" type="button" disabled={!!busy} onClick={() => act('key', async () => setR(await api.reach.key(k)))}>Use Pippin’s {k === 'groq' ? 'Groq' : 'OpenAI'} key</button>)}</p>
            ) : (
              <p className="beyond-note">Transcribing Xiaoyuzhou episodes needs a speech key. In your own terminal, run <code>agent-reach configure groq-key</code> and paste a Groq key when it asks (it is not shown). YouTube and Bilibili subtitles need none.</p>
            )}
        </div>
      )}

      {r.local && <ReachSkills places={r.skills} onChanged={load} />}
      {error && <p className="err">{error}</p>}
    </section>
  )
}
