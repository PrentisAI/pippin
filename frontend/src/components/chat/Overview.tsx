import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ChatThread } from '../../types/pipChat'
import { Tree, clip, mergeLabel, pl, titleOf, whoWord } from './util'

// card width, gap between columns, head height, row height, padding, gap between cards, margin
const MP = { CW: 320, GAP: 118, HH: 50, RH: 30, PAD: 8, VG: 26, M: 28 }

interface Pos { x: number; y: number; h: number; t: ChatThread }
interface View { x: number; y: number; k: number }

function layout(tree: Tree): Record<string, Pos> {
  const pos: Record<string, Pos> = {}, colY: Record<number, number> = {}
  const all = tree.sides()
  const place = (t: ChatThread, want: number) => {
    const d = tree.depth(t), y = Math.max(want, colY[d] ?? -1e9), h = MP.HH + Math.max(1, t.messages.length) * MP.RH + MP.PAD
    pos[t.chat_id] = { x: MP.M + d * (MP.CW + MP.GAP), y, h, t }
    colY[d] = y + h + MP.VG
    t.messages.forEach((m, i) => all.filter((b) => b.parent === t.chat_id && b.from === m.msg_id)
      .forEach((b) => place(b, y + MP.HH + i * MP.RH + MP.RH / 2 - MP.HH / 2)))
  }
  place(tree.main, MP.M)
  return pos
}

/**
 * The whole conversation on a canvas: one card per chat, one row per message. A side chat sits beside the message it
 * came from (a solid line); dashed arrows show what was brought back. Drag or scroll to look around, ⌘/Ctrl + scroll
 * or the buttons to zoom.
 */
export function Overview({ tree, current, onOpen, onGoto }: {
  tree: Tree
  current: string
  onOpen: (chatId: string) => void
  onGoto: (msgId: string) => void
}) {
  const vpRef = useRef<HTMLDivElement>(null)
  const [v, setView] = useState<View | null>(null)
  const vRef = useRef<View | null>(null)
  const setV = useCallback((nv: View) => { vRef.current = nv; setView(nv) }, [])
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; id: number; moved: boolean } | null>(null)
  const dragged = useRef(false)
  const [dragging, setDragging] = useState(false)

  const { pos, W, H, edges, labels } = useMemo(() => {
    const pos = layout(tree), ps = Object.values(pos)
    const W = Math.max(...ps.map((p) => p.x + MP.CW)) + MP.M, H = Math.max(...ps.map((p) => p.y + p.h)) + MP.M
    const rowY = (tid: string, mid: string) => {
      const p = pos[tid], i = p ? p.t.messages.findIndex((m) => m.msg_id === mid) : -1
      return i < 0 ? null : p.y + MP.HH + i * MP.RH + MP.RH / 2
    }
    const curve = (x0: number, y0: number, x1: number, y1: number, c0: number, c1: number): [string, number, number] =>
      [`M${x0},${y0} C${c0},${y0} ${c1},${y1} ${x1},${y1}`, (x0 + 3 * c0 + 3 * c1 + x1) / 8, (y0 + 3 * y0 + 3 * y1 + y1) / 8]
    const edges: React.ReactNode[] = [], labels: React.ReactNode[] = []
    const taken: [number, number][] = []
    const spot = (x: number, y: number) => { while (taken.some(([a, b]) => Math.abs(a - x) < 96 && Math.abs(b - y) < 22)) y += 24; taken.push([x, y]); return y }
    ps.forEach(({ t, x, y }) => {
      if (t.parent && pos[t.parent]) {
        const P = pos[t.parent], y0 = rowY(t.parent, t.from)
        if (y0 != null) {
          const x0 = P.x + MP.CW, y1 = y + MP.HH / 2, [d] = curve(x0, y0, x, y1, x0 + 56, x - 56)
          edges.push(<path key={`f${t.chat_id}`} d={d} className={`mp-fork${t.hidden ? ' arc' : ''}`} />,
            <circle key={`c${t.chat_id}`} cx={x0} cy={y0} r={4} className={`mp-dot${t.hidden ? ' arc' : ''}`} />)
        }
      }
      // one arrow per card: single messages brought one after the other share a card, and so an arrow
      const cards = new Map<string, { merge_id: string; into: string; card: string; upto: string; items: string[] }>()
      const order = t.messages.map((m) => m.msg_id)
      t.merges.forEach((r) => {
        const c = cards.get(r.card)
        if (!c) cards.set(r.card, { ...r, items: [...r.items] })
        else { c.items.push(...r.items); if (order.indexOf(r.upto) > order.indexOf(c.upto)) c.upto = r.upto }
      })
      cards.forEach((r) => {
        const D = pos[r.into], y0 = rowY(t.chat_id, r.upto), y1 = D ? rowY(r.into, r.card) : null
        if (y0 == null || y1 == null) return
        let x0: number, x1: number, c0: number, c1: number
        if (D.x < x) { x0 = x; x1 = D.x + MP.CW; c0 = x0 - 60; c1 = x1 + 60 }
        else if (D.x > x) { x0 = x + MP.CW; x1 = D.x; c0 = x0 + 60; c1 = x1 - 60 }
        else { x0 = x; x1 = D.x; c0 = x0 - 70; c1 = x1 - 70 }
        const [d, lx, ly] = curve(x0, y0, x1, y1, c0, c1)
        const card = tree.find(r.card)?.[1]
        const word = card?.merge?.mode === 'summary' ? 'summary' : card?.merge?.mode === 'whole' ? 'everything' : pl(r.items.length || 1, 'message')
        edges.push(<path key={`b${r.merge_id}`} d={d} className="mp-back" markerEnd="url(#cvArrow)" />)
        labels.push(<span key={`l${r.merge_id}`} className="mp-lbl" style={{ left: lx, top: spot(lx, ly) }}>↩ {word}</span>)
      })
    })
    return { pos, W, H, edges, labels }
  }, [tree])

  const fit = useCallback(() => {
    const vp = vpRef.current
    if (!vp) return
    const r = vp.getBoundingClientRect()
    const k = Math.max(0.4, Math.min(1, r.width / W, r.height / H))
    if (r.width < 600 && k < 0.7) { setV({ k: 0.7, x: 0, y: 0 }); return }
    setV({ k, x: Math.max(0, (r.width - W * k) / 2), y: H * k < r.height ? Math.max(0, (r.height - H * k) / 2) : 0 })
  }, [W, H, setV])
  useLayoutEffect(() => { if (!vRef.current) fit() }, [fit])

  const zoom = useCallback((f: number, px?: number, py?: number) => {
    const cur = vRef.current, vp = vpRef.current
    if (!cur || !vp) return
    const r = vp.getBoundingClientRect()
    if (px == null || py == null) { px = r.width / 2; py = r.height / 2 }
    const k = Math.max(0.3, Math.min(1.6, cur.k * f))
    setV({ x: px - (px - cur.x) * k / cur.k, y: py - (py - cur.y) * k / cur.k, k })
  }, [setV])

  // the wheel pans (and zooms with ⌘/Ctrl); it must not scroll the page meanwhile
  useEffect(() => {
    const vp = vpRef.current
    if (!vp) return
    const wheel = (e: WheelEvent) => {
      const cur = vRef.current
      if (!cur) return
      e.preventDefault()
      if (e.ctrlKey || e.metaKey) { const r = vp.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top) }
      else setV({ ...cur, x: cur.x - e.deltaX, y: cur.y - e.deltaY })
    }
    vp.addEventListener('wheel', wheel, { passive: false })
    return () => vp.removeEventListener('wheel', wheel)
  }, [zoom, setV])

  const down = (e: React.PointerEvent) => {
    if (!v || e.button > 0) return
    drag.current = { x: e.clientX, y: e.clientY, vx: v.x, vy: v.y, id: e.pointerId, moved: false }
  }
  const move = (e: React.PointerEvent) => {
    const d = drag.current
    if (!d || e.pointerId !== d.id || !vRef.current) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (!d.moved && Math.hypot(dx, dy) < 5) return
    if (!d.moved) { d.moved = true; setDragging(true); vpRef.current?.setPointerCapture(e.pointerId) }
    setV({ ...vRef.current, x: d.vx + dx, y: d.vy + dy })
  }
  const up = () => {
    if (!drag.current) return
    dragged.current = drag.current.moved
    drag.current = null; setDragging(false)
    setTimeout(() => { dragged.current = false }, 0)
  }
  // a drag is not a click on the card it ended on
  const guard = (e: React.MouseEvent) => { if (dragged.current) { e.stopPropagation(); e.preventDefault(); dragged.current = false } }

  const view = v || { x: 0, y: 0, k: 1 }
  return (
    <div className="cmap">
      <div className="cmap-bar"><p className="cv-faint">Each card is one chat. A side chat sits beside the message it came from; dashed arrows show what you brought back. Drag to look around, click any message to open it.</p>
        <div className="cmap-zoom" role="group" aria-label="Zoom">
          <button type="button" aria-label="Zoom out" onClick={() => zoom(1 / 1.2)}>−</button><span>{Math.round(view.k * 100)}%</span>
          <button type="button" aria-label="Zoom in" onClick={() => zoom(1.2)}>+</button><button type="button" onClick={fit}>Fit</button></div></div>
      <div className={`cmap-vp${dragging ? ' dragging' : ''}`} ref={vpRef} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onClickCapture={guard}>
        <div className="cmap-world" style={{ width: W, height: H, transform: `translate(${view.x}px,${view.y}px) scale(${view.k})` }}>
          <svg width={W} height={H} aria-hidden="true"><defs><marker id="cvArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" className="mp-arrow" /></marker></defs>{edges}</svg>
          {Object.values(pos).map(({ t, x, y }) => {
            const isMain = !t.parent
            return (
              <div key={t.chat_id} className={`mcard${isMain ? ' main' : ''}${t.hidden ? ' arc' : ''}${current === t.chat_id ? ' on' : ''}`} style={{ left: x, top: y, width: MP.CW }}>
                <button type="button" className="mc-head" onClick={() => onOpen(t.chat_id)}><span className="mc-t">{isMain ? 'Main chat' : '↳ ' + titleOf(t)}</span>
                  <small>{isMain ? pl(t.messages.filter((m) => m.kind !== 'system').length, 'message') : t.status?.word}</small></button>
                {t.messages.length ? t.messages.map((m) => {
                  const forks = tree.kids(t.chat_id, m.msg_id).length > 0
                  const text = m.kind === 'merge' && m.merge ? `From “${m.merge.title}” · ${mergeLabel(m)}` : m.pending ? '…' : clip(m.text, 120)
                  return (
                    <button type="button" key={m.msg_id} className={`mc-row ${m.kind === 'merge' ? 'merge' : m.who}${forks ? ' fork' : ''}`} title={clip(m.text || text, 300)} onClick={() => onGoto(m.msg_id)}>
                      <b>{whoWord(m)}</b><span>{text}</span>{m.brought && <i title="Brought back">✓</i>}</button>
                  )
                }) : <div className="mc-empty cv-faint">Empty so far</div>}
              </div>
            )
          })}
          {labels}
        </div>
      </div>
      <div className="cmap-legend cv-faint">
        <span><svg width="28" height="8" aria-hidden="true"><path d="M0,4 H28" className="mp-fork" /></svg>where a side chat started</span>
        <span><svg width="28" height="8" aria-hidden="true"><path d="M0,4 H26" className="mp-back" /></svg>what you brought back</span>
        <span>✓ brought back</span>
      </div>
    </div>
  )
}
