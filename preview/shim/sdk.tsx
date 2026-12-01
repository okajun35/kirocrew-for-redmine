// Preview replacement for @kirocrew/app-sdk.
// Normal mode forwards /api/... requests to preview/server.py. When
// window.__RB_FIXTURES is present (the static demo), GETs are answered from
// the recorded responses and writes receive a harmless fake success.
import React from 'react'

type FixtureFile = { responses?: Record<string, unknown> }

declare global {
  interface Window {
    __RB_FIXTURES?: FixtureFile
    __RB_LOCALE?: string
  }
}

export class AppApiError extends Error {
  readonly status: number
  readonly body: string

  constructor(status: number, body: string, message?: string) {
    super(message || `HTTP ${status}`)
    this.status = status
    this.body = body
  }
}

function canonicalPath(input: string): string {
  const url = new URL(input, window.location.origin)
  // current=1 は「画面に出している」印で、応答は変わらない。記録と照合の鍵から外す
  const entries = [...url.searchParams.entries()].filter(([k]) => k !== 'current')
  entries.sort(([ak, av], [bk, bv]) => (ak === bk ? av.localeCompare(bv) : ak.localeCompare(bk)))
  const params = new URLSearchParams()
  for (const [k, v] of entries) params.append(k, v)
  const q = params.toString()
  return url.pathname + (q ? `?${q}` : '')
}

function fixtureFile(): FixtureFile | null {
  return typeof window !== 'undefined' && window.__RB_FIXTURES ? window.__RB_FIXTURES : null
}

function clone<T>(v: T): T {
  return v == null ? v : JSON.parse(JSON.stringify(v))
}

function fixtureGet(path: string): unknown {
  const file = fixtureFile()
  const responses = file?.responses ?? {}
  const key = `GET ${canonicalPath(path)}`
  if (Object.prototype.hasOwnProperty.call(responses, key)) return clone(responses[key])
  const url = new URL(path, window.location.origin)
  if (url.pathname === '/api/apps/redmine-board/show') return {}
  const body = JSON.stringify({ error: `fixture not recorded: ${url.pathname}`, code: 'fixture_missing' })
  throw new AppApiError(404, body, 'fixture not recorded')
}

function fixtureRead(path: string): unknown {
  const responses = fixtureFile()?.responses ?? {}
  const key = `GET ${canonicalPath(path)}`
  return Object.prototype.hasOwnProperty.call(responses, key) ? clone(responses[key]) : undefined
}

function fakeWrite(path: string, body: unknown): unknown {
  const url = new URL(path, window.location.origin)
  const p = url.pathname
  if (p === '/api/chat/slots') return { key: 'preview-chat-slot' }
  if (p.endsWith('/settings/test')) {
    const meta = fixtureRead('/api/apps/redmine-board/meta') as { user?: unknown } | undefined
    return { ok: true, user: meta?.user ?? { id: 0, login: 'preview', name: 'Preview User', admin: false }, capabilities: { anySearchable: true } }
  }
  if (p.endsWith('/settings')) {
    const cur = (fixtureRead('/api/apps/redmine-board/settings') ?? {}) as Record<string, unknown>
    const patch = (body ?? {}) as Record<string, unknown>
    delete patch.apiKey
    return { ...cur, ...patch, apiKeySet: true }
  }
  if (p.endsWith('/sync/run')) {
    const cur = (fixtureRead('/api/apps/redmine-board/sync/status') ?? {}) as Record<string, unknown>
    return { started: false, ...cur }
  }
  if (p.endsWith('/views') || p.endsWith('/views/delete')) {
    const cur = (fixtureRead('/api/apps/redmine-board/views') ?? { views: [] }) as Record<string, unknown>
    return { ok: true, ...cur }
  }
  if (p.endsWith('/issue/comment')) {
    const id = (body as { id?: number } | undefined)?.id
    return { ok: true, issue: { id, subject: '', url: '' }, journalCount: 0 }
  }
  if (p.endsWith('/issue/status') || p.endsWith('/issue/assignee')) {
    return { ok: true, issue: { id: (body as { id?: number } | undefined)?.id } }
  }
  return { ok: true }
}

async function request<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  if (init.signal?.aborted) throw new DOMException('The operation was aborted', 'AbortError')

  // There is no host chat API in the preview. The slot is only a key for the
  // placeholder ChatEmbed, so answer it locally in both modes.
  if (path.startsWith('/api/chat/slots')) return { key: 'preview-chat-slot' } as T

  if (fixtureFile()) {
    if (method === 'GET') return fixtureGet(path) as T
    return fakeWrite(path, init.body ? JSON.parse(String(init.body)) : undefined) as T
  }

  const headers = new Headers(init.headers)
  if (init.body !== undefined && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const res = await fetch(path, { ...init, method, headers })
  const text = await res.text()
  if (!res.ok) throw new AppApiError(res.status, text, `${method} ${path} failed: HTTP ${res.status}`)
  return (text ? JSON.parse(text) : {}) as T
}

function raw(path: string, init: RequestInit = {}): Promise<Response> {
  if (fixtureFile()) {
    return Promise.resolve().then(async () => {
      const data = (init.method || 'GET').toUpperCase() === 'GET' ? fixtureGet(path) : fakeWrite(path, init.body)
      return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
  }
  return fetch(path, init)
}

export function useAppApi() {
  return {
    raw,
    request,
    get: <T = unknown>(path: string, init?: RequestInit) => request<T>(path, { ...init, method: 'GET' }),
    post: <T = unknown>(path: string, body?: unknown, init?: RequestInit) =>
      request<T>(path, { ...init, method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
    put: <T = unknown>(path: string, body?: unknown, init?: RequestInit) =>
      request<T>(path, { ...init, method: 'PUT', body: body === undefined ? undefined : JSON.stringify(body) }),
    patch: <T = unknown>(path: string, body?: unknown, init?: RequestInit) =>
      request<T>(path, { ...init, method: 'PATCH', body: body === undefined ? undefined : JSON.stringify(body) }),
    del: <T = unknown>(path: string, init?: RequestInit) => request<T>(path, { ...init, method: 'DELETE' }),
  }
}

function toastHost(): HTMLElement {
  let host = document.querySelector<HTMLElement>('.rb-toast-host')
  if (!host) {
    host = document.createElement('div')
    host.className = 'rb-toast-host'
    document.body.appendChild(host)
  }
  return host
}

export function notifyPreview(message: string, opts?: { type?: 'info' | 'success' | 'error' }) {
  if (typeof document === 'undefined') return
  const el = document.createElement('div')
  el.className = `rb-toast rb-toast-${opts?.type ?? 'info'}`
  el.textContent = message
  toastHost().appendChild(el)
  window.setTimeout(() => el.remove(), 3600)
}

export function useNotify() {
  return notifyPreview
}

export function activeLocale(): string {
  if (typeof window === 'undefined') return 'en'
  if (window.__RB_LOCALE) return window.__RB_LOCALE
  const q = new URLSearchParams(window.location.search).get('lang')
  if (q) return q
  try {
    const saved = window.localStorage.getItem('redmine-board:locale')
    if (saved) return saved
  } catch {
    /* ignore */
  }
  return window.navigator.language || 'en'
}

export function useLanguageGeneration(): number {
  return 0
}

function dateOf(value: Date | string | number | null | undefined): Date | null {
  if (value == null || value === '') return null
  const d = value instanceof Date ? value : new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

export function fmtDate(value: Date | string | number | null | undefined): string {
  const d = dateOf(value)
  return d ? new Intl.DateTimeFormat(activeLocale(), { dateStyle: 'medium' }).format(d) : '—'
}

export function fmtDateTime(value: Date | string | number | null | undefined): string {
  const d = dateOf(value)
  return d ? new Intl.DateTimeFormat(activeLocale(), { dateStyle: 'medium', timeStyle: 'short' }).format(d) : '—'
}

export function fmtTime(value: Date | string | number | null | undefined): string {
  const d = dateOf(value)
  return d ? new Intl.DateTimeFormat(activeLocale(), { timeStyle: 'short' }).format(d) : '—'
}

export function fmtNumber(value: number): string {
  return new Intl.NumberFormat(activeLocale()).format(value)
}

export function fmtCurrency(value: number): string {
  return new Intl.NumberFormat(activeLocale(), { style: 'currency', currency: 'JPY' }).format(value)
}

export function fmtRelative(value: Date | string | number | null | undefined): string {
  const d = dateOf(value)
  if (!d) return '—'
  const mins = Math.round((d.getTime() - Date.now()) / 60000)
  return new Intl.RelativeTimeFormat(activeLocale(), { numeric: 'auto' }).format(Math.round(mins / 60), 'hour')
}

export function compareText(a: string, b: string): number {
  return a.localeCompare(b, activeLocale())
}

export function useChatLauncher() {
  return {
    openChat: () => {
      const ja = activeLocale().toLowerCase().startsWith('ja')
      notifyPreview(ja ? 'プレビューではチャットは開けません' : 'Chat is not available in the preview', { type: 'info' })
    },
  }
}

export function ChatEmbed({ placeholder }: { placeholder?: string }) {
  const ja = activeLocale().toLowerCase().startsWith('ja')
  return (
    <div className="rb-chat-unavailable">
      <div>
        <strong>{ja ? 'プレビューではチャットは使えません' : 'Chat is not available in the preview'}</strong>
        <p>{placeholder || (ja ? 'Kiro Crew 上ではここにチャットが表示されます。' : 'On Kiro Crew, the embedded chat appears here.')}</p>
      </div>
    </div>
  )
}

export function useTheme() {
  return { mode: 'light' as const, accent: '#2563eb', colorTheme: 'light' }
}

export function useAppInfo() {
  return {
    name: 'redmine-board',
    version: 'preview',
    permissions: { api: ['/api/apps/redmine-board'], events: [] },
    active: true,
  }
}

export function useNavigate() {
  return () => undefined
}

export function useAppEvents(_event: string, _callback: (data: unknown) => void): void {
  // The preview has no host event bus.
}

export function useNavBadge() {
  return () => undefined
}

export function checkSubscribeAllowed() {
  return { level: 'unknown' as const, hint: 'preview' }
}

export const APP_SDK_LEVEL = 1
