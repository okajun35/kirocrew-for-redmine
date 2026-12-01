import { useAppApi } from '@kirocrew/app-sdk'
import { Btn, EmptyState, ErrorNotice, SegmentedControl } from '@kirocrew/app-sdk/ui'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { useStrings } from './strings'
import type { ResultMeta, WbsGroup, WbsHealth, WbsNode, WbsResult, WbsRollup } from './types'
import { API, box, errMessage, qs, shortProjectNames } from './util'

type Scale = 'fit' | 'month' | 'week'

const STORE = 'redmine-board:wbs'
const ROW = 28
// 左の固定列の幅（件名・担当・開始・期日・進捗）
const COLS = { subject: 340, assignee: 110, start: 64, due: 64, done: 64 }
// 件名の列は利用者が幅を変えられる（ドラッグ、ダブルクリックで最長の件名に合わせる）
const SUBJECT_MIN = 200
const SUBJECT_MAX = 900
const clampSubject = (w: number) => Math.round(Math.min(SUBJECT_MAX, Math.max(SUBJECT_MIN, w)))
const DAY = 86_400_000
// 時間軸は少なくとも今日からこの日数先まで出す（先の予定を置く場所）
const FUTURE_DAYS = 30

/** 5 段階の色。凡例・棒・件名の前の点で同じ色を使う */
export const HEALTH_ORDER: WbsHealth[] = ['overdue', 'behind', 'ontrack', 'planned', 'done']
export const HEALTH_COLOR: Record<WbsHealth, string> = {
  overdue: '#dc2626',
  behind: '#f59e0b',
  ontrack: '#16a34a',
  planned: '#60a5fa',
  done: '#9ca3af',
}

type Prefs = { group: WbsGroup; scale: Scale; subjectWidth: number; barLabels: boolean }

function load(): Prefs {
  const d: Prefs = { group: 'project', scale: 'fit', subjectWidth: COLS.subject, barLabels: true }
  try {
    const v = JSON.parse(localStorage.getItem(STORE) || '{}')
    return {
      group: v.group || d.group,
      scale: v.scale || d.scale,
      subjectWidth: typeof v.subjectWidth === 'number' ? clampSubject(v.subjectWidth) : d.subjectWidth,
      barLabels: typeof v.barLabels === 'boolean' ? v.barLabels : d.barLabels,
    }
  } catch {
    return d
  }
}

let measureCtx: CanvasRenderingContext2D | null = null
/** 13px の本文で描いたときの文字列の幅 */
function textWidth(text: string, bold = false): number {
  measureCtx = measureCtx ?? document.createElement('canvas').getContext('2d')
  if (!measureCtx) return text.length * 13
  measureCtx.font = `${bold ? 600 : 400} 13px ${getComputedStyle(document.body).fontFamily || 'sans-serif'}`
  return measureCtx.measureText(text).width
}

const dayNo = (v: string) => Math.floor(Date.UTC(+v.slice(0, 4), +v.slice(5, 7) - 1, +v.slice(8, 10)) / DAY)

/** 2026-11-30 -> 11/30（今年以外は 25/11/30） */
function md(v: string | null | undefined, year: string): string {
  if (!v) return '—'
  const [y, m, d] = v.split('-')
  return `${y === year ? '' : `${y.slice(2)}/`}${+m}/${+d}`
}

/** backend が health を返さない（古い版）ときに、同じ規則で画面側で決める。rb_core/wbs.py の health_of と同じ */
function healthOf(closed: boolean, doneRatio: number | null | undefined, start: string | null | undefined, due: string | null | undefined, today: string): WbsHealth {
  if (closed) return 'done'
  if (start && start > today) return 'planned'
  if (due && due < today) return 'overdue'
  const exp = expectedOf(start, due, today)
  if (exp != null && (doneRatio ?? 0) < exp - 10) return 'behind'
  return 'ontrack'
}

function expectedOf(start: string | null | undefined, due: string | null | undefined, today: string): number | null {
  if (!start || !due || start > due) return null
  const total = dayNo(due) - dayNo(start) + 1
  const passed = dayNo(today) - dayNo(start) + 1
  return Math.max(0, Math.min(100, Math.round((passed * 100) / total)))
}

const RANK: WbsHealth[] = ['done', 'planned', 'ontrack', 'behind', 'overdue']
/** 子の中で一番悪い状態（backend が返さないとき用） */
function worstOf(nodes: WbsNode[], today: string): WbsHealth {
  let w: WbsHealth = 'done'
  const walk = (n: WbsNode) => {
    if (n.children.length) return n.children.forEach(walk)
    const h = n.health ?? healthOf(n.status.isClosed, n.doneRatio, n.startDate, n.dueDate, today)
    if (RANK.indexOf(h) > RANK.indexOf(w)) w = h
  }
  nodes.forEach(walk)
  return w
}

type Row =
  | { kind: 'group'; key: string; depth: 0; label: string; rollup: WbsRollup; hasKids: boolean }
  | { kind: 'issue'; key: string; depth: number; node: WbsNode; hasKids: boolean }

export default function Wbs({
  expr,
  selectedId,
  onSelect,
  onVisible,
  onResult,
}: {
  expr: string
  selectedId: number | null
  onSelect: (id: number) => void
  onVisible: (ids: number[]) => void
  onResult: (r: ResultMeta) => void
}) {
  const api = useAppApi()
  const S = useStrings()
  const [{ group, scale, subjectWidth, barLabels }, setPrefs] = useState(load)
  const [closed, setClosed] = useState<Set<string>>(new Set())
  const setPref = (p: Partial<Prefs>) =>
    setPrefs((prev) => {
      const next = { ...prev, ...p }
      localStorage.setItem(STORE, JSON.stringify(next))
      return next
    })

  const q = useQuery({
    queryKey: ['wbs', expr, group],
    queryFn: ({ signal }) => api.get<WbsResult>(`${API}/wbs${qs({ query: expr, group, current: '1' })}`, { signal }),
    placeholderData: keepPreviousData,
  })
  const data = q.data
  const year = (data?.today ?? '').slice(0, 4)

  const projectNames = useMemo(
    () => shortProjectNames((data?.groups ?? []).flatMap((g) => (g.projectName ? [g.projectName] : []))),
    [data],
  )

  // 開いている行だけを平らに並べる
  const rows: Row[] = useMemo(() => {
    const out: Row[] = []
    const walk = (n: WbsNode, depth: number) => {
      const key = `i:${n.id}`
      out.push({ kind: 'issue', key, depth, node: n, hasKids: n.children.length > 0 })
      if (!closed.has(key)) n.children.forEach((c) => walk(c, depth + 1))
    }
    for (const g of data?.groups ?? []) {
      if (group === 'none') {
        g.children.forEach((n) => walk(n, 0))
        continue
      }
      const name = g.name ?? S.wbsUnset
      const label = g.projectName && (group === 'category' || group === 'version')
        ? `${name} · ${projectNames.get(g.projectName) ?? g.projectName}`
        : name
      out.push({ kind: 'group', key: g.key, depth: 0, label, rollup: g.rollup, hasKids: g.children.length > 0 })
      if (!closed.has(g.key)) g.children.forEach((n) => walk(n, 1))
    }
    return out
  }, [data, closed, group, projectNames, S.wbsUnset])

  useEffect(() => {
    if (!data) return
    onResult(data)
    onVisible(rows.flatMap((r) => (r.kind === 'issue' ? [r.node.id] : [])))
  }, [data, rows]) // eslint-disable-line react-hooks/exhaustive-deps

  // 時間軸: 範囲の前に 3 日、後ろに 7 日。今日も入れる
  // 「全体」の目盛りは、見えている棒の欄の幅に収める
  const boxRef = useRef<HTMLDivElement>(null)
  const [boxWidth, setBoxWidth] = useState(1280)
  useEffect(() => {
    const el = boxRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setBoxWidth(el.clientWidth))
    ro.observe(el)
    setBoxWidth(el.clientWidth)
    return () => ro.disconnect()
  }, [data])
  const leftWidth = subjectWidth + COLS.assignee + COLS.start + COLS.due + COLS.done

  const axis = useMemo(() => {
    const r = data?.range
    const today = data?.today ? dayNo(data.today) : Math.floor(Date.now() / DAY)
    const a = Math.min(r?.start ? dayNo(r.start) : today, today) - 3
    const b = Math.max(r?.end ? dayNo(r.end) : today, today + FUTURE_DAYS) + 7
    const days = Math.max(14, b - a)
    const visible = Math.max(240, boxWidth - leftWidth - 2)
    const px = scale === 'week' ? 18 : scale === 'month' ? 4 : Math.min(18, Math.max(0.6, visible / days))
    const months: { x: number; label: string }[] = []
    const first = new Date(a * DAY)
    for (let d = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1)); ; d.setUTCMonth(d.getUTCMonth() + 1)) {
      const n = Math.floor(d.getTime() / DAY)
      if (n > a + days) break
      if (n >= a) months.push({ x: (n - a) * px, label: `${d.getUTCFullYear()}/${d.getUTCMonth() + 1}` })
    }
    const weeks: number[] = []
    if (px >= 8) {
      // 月曜の線
      for (let n = a; n <= a + days; n++) if (new Date(n * DAY).getUTCDay() === 1) weeks.push((n - a) * px)
    }
    return { start: a, px, width: Math.ceil(days * px), today: (today - a) * px, months, weeks }
  }, [data, scale, boxWidth, leftWidth])

  const healthBreakdown = (ru: WbsRollup) => {
    const parts = HEALTH_ORDER.filter((h) => ru.healthCounts?.[h]).map((h) => `${S.wbsHealth[h]} ${ru.healthCounts[h]}`)
    return parts.length ? S.inParens(S.listJoin(parts)) : ''
  }
  const totals = useMemo(() => {
    const t: Record<WbsHealth, number> = { done: 0, planned: 0, ontrack: 0, behind: 0, overdue: 0 }
    const today = data?.today ?? ''
    const leaf = (n: WbsNode) => {
      if (n.children.length) n.children.forEach(leaf)
      else t[n.health ?? healthOf(n.status.isClosed, n.doneRatio, n.startDate, n.dueDate, today)] += 1
    }
    for (const g of data?.groups ?? []) g.children.forEach(leaf)
    return t
  }, [data])

  const toggle = (key: string) =>
    setClosed((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  const collapseAll = () => setClosed(new Set(rows.filter((r) => r.hasKids).map((r) => r.key)))

  if (q.error) return <ErrorNotice message={errMessage(q.error, S.errorFor, S.errorGeneric)} />
  if (!data) return <p className="text-sm text-muted">{S.loading}</p>

  const LEFT = leftWidth
  const x = (v: string) => (dayNo(v) - axis.start) * axis.px
  const cell = (w: number, extra?: CSSProperties): CSSProperties => ({
    width: w, flex: `0 0 ${w}px`, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
    padding: '0 6px', ...extra,
  })

  const bar = (
    start: string | null | undefined, due: string | null | undefined, pct: number,
    opts: { summary: boolean; health: WbsHealth; expected: number | null },
  ) => {
    const color = HEALTH_COLOR[opts.health] ?? HEALTH_COLOR.ontrack
    if (!start && !due) return null
    if (!start || !due || start > due) {
      // 片方だけ（または逆転）: その日に菱形
      const at = x((due || start) as string)
      return (
        <div style={{ position: 'absolute', left: at - 5, top: ROW / 2 - 5, width: 10, height: 10, transform: 'rotate(45deg)', background: color }} />
      )
    }
    const left = x(start)
    const width = Math.max(axis.px, x(due) - left + axis.px)
    const h = opts.summary ? 8 : 14
    return (
      <div
        style={{
          position: 'absolute', left, top: (ROW - h) / 2, width, height: h,
          borderRadius: opts.summary ? 2 : 3, overflow: 'hidden',
          background: `color-mix(in srgb, ${color} ${opts.summary ? 35 : 28}%, transparent)`,
          outline: opts.health === 'overdue' ? `1px solid ${color}` : undefined,
        }}
      >
        <div style={{ width: `${Math.min(100, Math.max(0, pct))}%`, height: '100%', background: color, opacity: opts.summary ? 0.85 : 1 }} />
        {opts.expected != null && opts.health !== 'done' && opts.health !== 'planned' ? (
          // 今日までに進んでいるべき位置（ここより塗りが短ければ遅れ）
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: `calc(${opts.expected}% - 1px)`, width: 2, background: 'var(--fg, #222)', opacity: 0.55 }} />
        ) : null}
      </div>
    )
  }

  const grid = (
    <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      {axis.weeks.map((w) => (
        <div key={`w${w}`} style={{ position: 'absolute', left: w, top: 0, bottom: 0, borderLeft: '1px dotted var(--border)' }} />
      ))}
      {axis.months.map((m) => (
        <div key={`m${m.x}`} style={{ position: 'absolute', left: m.x, top: 0, bottom: 0, borderLeft: '1px solid var(--border)' }} />
      ))}
      <div style={{ position: 'absolute', left: axis.today, top: 0, bottom: 0, borderLeft: '2px solid var(--err, #d33)', opacity: 0.6 }} />
    </div>
  )

  const sticky: CSSProperties = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--card)', display: 'flex', alignItems: 'center', width: LEFT, flex: `0 0 ${LEFT}px`, borderRight: '1px solid var(--border)' }

  // 件名の列の幅をドラッグで変える
  const startResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    const x0 = e.clientX
    const w0 = subjectWidth
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    const move = (ev: PointerEvent) => setPrefs((prev) => ({ ...prev, subjectWidth: clampSubject(w0 + ev.clientX - x0) }))
    const up = () => {
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
      setPrefs((prev) => {
        localStorage.setItem(STORE, JSON.stringify(prev))
        return prev
      })
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
  }
  // ダブルクリック: 今見えている行のうち一番長い件名が収まる幅にする
  const fitSubject = () => {
    let w = 0
    for (const r of rows) {
      const text = r.kind === 'group' ? r.label : `#${r.node.id} ${r.node.subject}`
      const ru = r.kind === 'group' ? r.rollup : r.node.rollup
      const count = ru ? textWidth(S.wbsCount(ru.closed, ru.leaves)) * 0.85 + 8 : 0
      w = Math.max(w, 6 + r.depth * 16 + 18 + textWidth(text, r.kind === 'group') + count + 16)
    }
    setPref({ subjectWidth: clampSubject(w || COLS.subject) })
  }

  return (
    <div>
      <div className="flex items-center gap-2" style={{ marginBottom: 8, flexWrap: 'wrap' }}>
        <span className="text-sm text-muted">{S.wbsGroupLabel}</span>
        <SegmentedControl<WbsGroup>
          segments={[
            { key: 'project', label: S.wbsGroupProject },
            { key: 'category', label: S.wbsGroupCategory },
            { key: 'version', label: S.wbsGroupVersion },
            { key: 'assignee', label: S.wbsGroupAssignee },
            { key: 'none', label: S.wbsGroupNone },
          ]}
          value={group}
          onChange={(g) => {
            setClosed(new Set())
            setPref({ group: g })
          }}
          ariaLabel={S.wbsGroupLabel}
        />
        <span className="text-sm text-muted" style={{ marginLeft: 8 }}>{S.wbsScaleLabel}</span>
        <SegmentedControl<Scale>
          segments={[
            { key: 'fit', label: S.wbsScaleFit },
            { key: 'month', label: S.wbsScaleMonth },
            { key: 'week', label: S.wbsScaleWeek },
          ]}
          value={scale}
          onChange={(s) => setPref({ scale: s })}
          ariaLabel={S.wbsScaleLabel}
        />
        <Btn primary={barLabels} aria-pressed={barLabels} onClick={() => setPref({ barLabels: !barLabels })} title={S.wbsBarLabelsHint}>
          {S.wbsBarLabels}
        </Btn>
        <Btn onClick={() => setClosed(new Set())}>{S.wbsExpandAll}</Btn>
        <Btn onClick={collapseAll}>{S.wbsCollapseAll}</Btn>
        <span className="text-sm" style={{ fontWeight: 600 }}>{S.wbsSummary(data.total, data.nodes)}</span>
        {q.isFetching ? <span className="text-sm text-muted">…</span> : null}
      </div>
      <div role="list" aria-label={S.wbsLegend} className="flex items-center gap-2" style={{ flexWrap: 'wrap', margin: '0 0 6px', fontSize: 12 }}>
        <span className="text-muted">{S.wbsLegend}</span>
        {HEALTH_ORDER.map((h) => (
          <span
            key={h}
            role="listitem"
            title={S.wbsHealthRule[h]}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '2px 8px', border: '1px solid var(--border)', borderRadius: 12 }}
          >
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: HEALTH_COLOR[h] }} />
            <span>{S.wbsHealth[h]}</span>
            <span className="text-muted">{totals[h]}</span>
          </span>
        ))}
        <span className="text-muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span style={{ width: 2, height: 12, background: 'var(--fg, #222)', opacity: 0.55 }} />
          {S.wbsExpectedMark}
        </span>
      </div>
      <p className="text-muted" style={{ margin: '0 0 6px', fontSize: 11 }}>{S.wbsHealthNote}</p>
      <p className="text-sm text-muted" style={{ margin: '0 0 8px', fontSize: 12 }}>{S.wbsHint}</p>
      {data.truncated ? <p className="text-sm text-muted" style={{ margin: '0 0 8px' }}>{S.wbsTruncated(data.total)}</p> : null}
      {!rows.length ? (
        <EmptyState icon="🗂" title={S.noIssues} />
      ) : (
        <div ref={boxRef} style={{ ...box.card, overflow: 'auto', maxHeight: 'calc(100vh - 280px)', fontSize: 13 }}>
          <div style={{ width: LEFT + axis.width, position: 'relative' }}>
            {/* 見出し */}
            <div style={{ display: 'flex', position: 'sticky', top: 0, zIndex: 2, background: 'var(--card)', borderBottom: '1px solid var(--border)', height: ROW }}>
              <div style={{ ...sticky, zIndex: 3, fontWeight: 600 }} className="text-sm">
                <div style={cell(subjectWidth, { position: 'relative', overflow: 'visible' })}>
                  {S.wbsColSubject}
                  <div
                    role="separator"
                    aria-orientation="vertical"
                    aria-label={S.wbsResizeSubject}
                    title={S.wbsResizeSubject}
                    onPointerDown={startResize}
                    onDoubleClick={fitSubject}
                    style={{ position: 'absolute', top: -6, bottom: -6, right: -4, width: 8, cursor: 'col-resize', zIndex: 4, borderRight: '2px solid var(--border)' }}
                  />
                </div>
                <div style={cell(COLS.assignee)}>{S.wbsColAssignee}</div>
                <div style={cell(COLS.start)}>{S.wbsColStart}</div>
                <div style={cell(COLS.due)}>{S.wbsColDue}</div>
                <div style={cell(COLS.done, { textAlign: 'right' })}>{S.wbsColDone}</div>
              </div>
              <div style={{ position: 'relative', width: axis.width, flex: `0 0 ${axis.width}px` }}>
                {axis.months.map((m) => (
                  <span key={m.x} className="text-muted" style={{ position: 'absolute', left: m.x + 3, top: 6, fontSize: 11, whiteSpace: 'nowrap' }}>
                    {m.label}
                  </span>
                ))}
                <span style={{ position: 'absolute', left: axis.today + 3, top: 15, fontSize: 10, color: 'var(--err, #d33)' }}>{S.wbsToday}</span>
              </div>
            </div>
            {rows.map((r) => {
              const isGroup = r.kind === 'group'
              const n = r.kind === 'issue' ? r.node : null
              const ru = isGroup ? r.rollup : n!.rollup
              const start = ru ? ru.start : n!.startDate
              const due = ru ? ru.due : n!.dueDate
              const pct = ru ? ru.doneRatio : n!.status.isClosed ? 100 : n!.doneRatio ?? 0
              const today = data.today
              const health: WbsHealth =
                (ru ? ru.health : n!.health) ??
                (n
                  ? n.children.length ? worstOf(n.children, today) : healthOf(n.status.isClosed, n.doneRatio, start, due, today)
                  : worstOf(data.groups.find((g) => g.key === r.key)?.children ?? [], today))
              const expected = (ru ? ru.expectedRatio : n!.expectedRatio) ?? expectedOf(start, due, today)
              // 期日の文字を赤くするのは、その日付自体が過ぎているときだけ（親の色は子の一番悪いもの）
              const overdue = !!(due && data.today && due < data.today && health !== 'done')
              const selected = n != null && n.id === selectedId
              const title = isGroup
                ? `${r.label}\n${md(start, year)} – ${md(due, year)} · ${pct}% · ${S.wbsCount(ru!.closed, ru!.leaves)}\n${S.wbsHealth[health]}${healthBreakdown(ru!)}`
                : `#${n!.id} ${n!.subject}\n${md(start, year)} – ${md(due, year)} · ${pct}% · ${n!.status.name}\n${S.wbsHealth[health]}${expected != null && health !== 'done' && health !== 'planned' ? ` · ${S.wbsExpected(expected)}` : ''}${n!.matched ? '' : `\n${S.wbsContext}`}`
              return (
                <div
                  key={r.key}
                  title={title}
                  onClick={() => (n ? onSelect(n.id) : toggle(r.key))}
                  style={{
                    display: 'flex', height: ROW, borderBottom: '1px solid var(--border)', cursor: 'pointer',
                    background: selected ? 'var(--bg-hover)' : undefined,
                    fontWeight: isGroup ? 600 : undefined,
                  }}
                >
                  <div style={{ ...sticky, background: selected ? 'var(--bg-hover)' : 'var(--card)', opacity: n && !n.matched ? 0.55 : 1 }}>
                    <div style={cell(subjectWidth, { paddingLeft: 6 + r.depth * 16, display: 'flex', alignItems: 'center', gap: 4 })}>
                      <span
                        role={r.hasKids ? 'button' : undefined}
                        aria-expanded={r.hasKids ? !closed.has(r.key) : undefined}
                        onClick={(e) => {
                          if (!r.hasKids) return
                          e.stopPropagation()
                          toggle(r.key)
                        }}
                        style={{ width: 14, flex: '0 0 14px', textAlign: 'center', color: 'var(--muted)' }}
                      >
                        {r.hasKids ? (closed.has(r.key) ? '▸' : '▾') : ''}
                      </span>
                      <span
                        aria-label={S.wbsHealth[health]}
                        style={{ width: 8, height: 8, flex: '0 0 8px', borderRadius: '50%', background: HEALTH_COLOR[health] }}
                      />
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {isGroup ? r.label : (
                          <>
                            <span className="text-muted">#{n!.id} </span>
                            {n!.subject}
                          </>
                        )}
                      </span>
                      {ru ? (
                        <span className="text-muted" style={{ fontSize: 11, fontWeight: 400, flex: '0 0 auto' }}>
                          {S.wbsCount(ru.closed, ru.leaves)}
                        </span>
                      ) : null}
                    </div>
                    <div style={cell(COLS.assignee, { fontWeight: 400 })} className="text-muted">{n ? n.assignedTo?.name ?? '—' : ''}</div>
                    <div style={cell(COLS.start, { fontWeight: 400 })}>{md(start, year)}</div>
                    <div style={cell(COLS.due, { fontWeight: 400, color: overdue ? 'var(--err, #d33)' : undefined })} title={overdue ? S.wbsOverdue : undefined}>
                      {md(due, year)}
                    </div>
                    <div style={cell(COLS.done, { textAlign: 'right', fontWeight: 400 })}>{pct}%</div>
                  </div>
                  <div style={{ position: 'relative', width: axis.width, flex: `0 0 ${axis.width}px`, overflow: 'hidden', opacity: n && !n.matched ? 0.55 : 1 }}>
                    {grid}
                    {bar(start, due, pct, { summary: !!ru, health, expected })}
                    {barLabels && n && (start || due) ? (() => {
                      // 棒の右に件名。右に入らなければ棒の左に出す。左の列で切れた件名もここで読める
                      const span = !!(start && due && start <= due)
                      const a = span ? x(start as string) : x((due || start) as string) - 6
                      const z = span ? x(due as string) + axis.px : x((due || start) as string) + 6
                      const w = (textWidth(n.subject) * 11) / 13
                      const right = z + 4 + w <= axis.width || a - 4 - w < 0
                      return (
                        <span
                          className="text-muted"
                          style={{
                            position: 'absolute', top: 0, lineHeight: `${ROW}px`, fontSize: 11, fontWeight: 400,
                            whiteSpace: 'nowrap', pointerEvents: 'none',
                            ...(right ? { left: z + 4 } : { right: axis.width - a + 4 }),
                          }}
                        >
                          {n.subject}
                        </span>
                      )
                    })() : null}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
