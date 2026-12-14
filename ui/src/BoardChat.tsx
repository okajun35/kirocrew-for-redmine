// Prototype: talk to Kiro in plain language; Kiro calls redmine_board_show and
// the page switches to that query. The chat runs in a slot this app owns, with
// the redmine-board-assistant agent (which has the app's MCP tools).
import { ChatEmbed, useAppApi } from '@kirocrew/app-sdk'
import { Btn, ErrorNotice } from '@kirocrew/app-sdk/ui'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useStrings } from './strings'
import { API, errCode, qs } from './util'

const errStatus = (e: unknown): number | null => {
  const st = (e as { status?: unknown })?.status
  return typeof st === 'number' ? st : null
}

const AGENT = 'redmine-board-assistant'
const SLOT_KEY = 'redmine-board:chat-slot'

// Reserve room for the header, conversation and composer on short screens.
const MIN_CHAT_HEIGHT = 240
const BOTTOM_GAP = 16

type DockRect = { left: number; top: number; width: number; height: number }

function useViewportDock(ref: { current: HTMLElement | null }) {
  const [dock, setDock] = useState<DockRect | null>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const ancestors: HTMLElement[] = []
    for (let p = el.parentElement; p; p = p.parentElement) ancestors.push(p)
    let raf = 0
    const update = () => {
      raf = 0
      const r = el.getBoundingClientRect()
      let pinTop = 8
      let visibleBottom = window.innerHeight
      for (const p of ancestors) {
        const oy = getComputedStyle(p).overflowY
        if (!['auto', 'scroll', 'hidden'].includes(oy)) continue
        const pr = p.getBoundingClientRect()
        pinTop = Math.max(pinTop, pr.top + 8)
        visibleBottom = Math.min(visibleBottom, pr.bottom)
        break
      }
      const bottom = visibleBottom - BOTTOM_GAP
      const top = Math.max(pinTop, Math.min(r.top, bottom - MIN_CHAT_HEIGHT))
      const next = {
        left: Math.round(r.left),
        top: Math.round(top),
        width: Math.round(r.width),
        height: Math.max(0, Math.floor(bottom - top)),
      }
      setDock((prev) => (
        prev && prev.left === next.left && prev.top === next.top && prev.width === next.width && prev.height === next.height ? prev : next
      ))
    }
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(update)
    }
    // Filters above the board can wrap without a window resize.
    const observer = new ResizeObserver(schedule)
    const container = el.parentElement?.parentElement
    // Advanced search and other controls may be mounted after the chat opens.
    const controls = new MutationObserver((records) => {
      for (const record of records) {
        record.removedNodes.forEach(node => { if (node instanceof Element) observer.unobserve(node) })
        record.addedNodes.forEach(node => { if (node instanceof Element) observer.observe(node, { box: 'border-box' }) })
      }
      schedule()
    })
    if (container) {
      controls.observe(container, { childList: true })
      observer.observe(container)
      for (const child of Array.from(container.children)) observer.observe(child, { box: 'border-box' })
    }
    update()
    window.addEventListener('resize', schedule)
    window.addEventListener('scroll', schedule)
    for (const parent of ancestors) parent.addEventListener('scroll', schedule)
    window.visualViewport?.addEventListener('resize', schedule)
    window.visualViewport?.addEventListener('scroll', schedule)
    return () => {
      controls.disconnect()
      observer.disconnect()
      if (raf) cancelAnimationFrame(raf)
      window.removeEventListener('resize', schedule)
      window.removeEventListener('scroll', schedule)
      for (const parent of ancestors) parent.removeEventListener('scroll', schedule)
      window.visualViewport?.removeEventListener('resize', schedule)
      window.visualViewport?.removeEventListener('scroll', schedule)
    }
  }, [ref])
  return dock
}

interface ShowRequest {
  seq?: number
  expr?: string
  tab?: 'list' | 'board' | 'wbs' | null
  summary?: string
  columns?: string[]
}

/** Poll the agent's latest "show this" request and hand newer ones to onShow. */
export function useShowRequests(onShow: (r: ShowRequest) => void) {
  const api = useAppApi()
  const last = useRef<number | null>(null)
  const cb = useRef(onShow)
  cb.current = onShow
  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const r = await api.get<ShowRequest>(`${API}/show`)
        if (!alive || !r?.seq) return
        if (last.current === null) last.current = r.seq // ignore a stale request on page load
        else if (r.seq > last.current) {
          last.current = r.seq
          cb.current(r)
        }
      } catch {
        /* the next tick retries */
      }
    }
    tick()
    const t = setInterval(tick, 2000)
    return () => {
      alive = false
      clearInterval(t)
    }
  }, [api])
}

export default function BoardChat({ onClose }: { onClose: () => void }) {
  const api = useAppApi()
  const S = useStrings()
  const anchorRef = useRef<HTMLDivElement | null>(null)
  const dock = useViewportDock(anchorRef)
  const [slot, setSlot] = useState<string | null>(() => localStorage.getItem(SLOT_KEY))
  // 前に保存した会話がまだゲートウェイにあるかを確かめてから出す。
  // 閉じられた・消えた会話をそのまま開くと「このセッションのメッセージを読み込めませんでした」になるため
  const [checked, setChecked] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!slot || checked === slot) return
    let alive = true
    api
      .get(`/api/chat/slots/${encodeURIComponent(slot)}${qs({ limit: 1 })}`)
      .then(() => alive && setChecked(slot))
      .catch((e) => {
        if (!alive) return
        if (errStatus(e) === 404 || errCode(e) === 'slot_not_found') {
          // 無くなっていたら新しい会話を作り直す
          localStorage.removeItem(SLOT_KEY)
          setSlot(null)
        } else {
          setChecked(slot) // 一時的な失敗は ChatEmbed に任せる（再試行ボタンがある）
        }
      })
    return () => {
      alive = false
    }
  }, [api, slot, checked])

  useEffect(() => {
    if (slot) return
    api
      .post<Record<string, unknown>>('/api/chat/slots', { agent: AGENT })
      .then((row) => {
        const key = String(row.key ?? row.slot ?? row.name ?? '')
        if (!key) throw new Error('no slot key in response')
        localStorage.setItem(SLOT_KEY, key)
        setChecked(key)
        setSlot(key)
      })
      .catch((e) => setErr(String(e?.message ?? e)))
  }, [api, slot])

  return (
    <div ref={anchorRef} style={{ width: 380, flex: '0 0 380px' }}>
      <div
        style={{
          position: 'fixed', zIndex: 20,
          left: dock?.left ?? 0, top: dock?.top ?? 0, width: dock?.width ?? 380, height: dock?.height ?? 0,
          visibility: dock ? 'visible' : 'hidden', overflow: 'hidden', boxSizing: 'border-box',
          display: 'flex', flexDirection: 'column',
          border: '1px solid var(--border)', borderRadius: 8, background: 'var(--card)', color: 'var(--fg, inherit)',
        }}
      >
        <div className="flex items-center gap-2" style={{ padding: '6px 8px', borderBottom: '1px solid var(--border)' }}>
          <strong style={{ fontSize: 13, flex: 1 }}>{S.chatTitle}</strong>
          <Btn
            type="button"
            onClick={() => {
              localStorage.removeItem(SLOT_KEY)
              setSlot(null)
            }}
          >
            {S.chatNewConversation}
          </Btn>
          <Btn type="button" onClick={onClose}>✕</Btn>
        </div>
        {err ? <ErrorNotice message={err} /> : null}
        <div style={{ flex: 1, minHeight: 0 }}>
          {slot && checked === slot ? (
            <ChatEmbed
              slotKey={slot}
              agent={AGENT}
              frameless
              startAtBottom
              placeholder={S.chatPlaceholder}
            />
          ) : null}
        </div>
      </div>
    </div>
  )
}
