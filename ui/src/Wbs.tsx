import { useAppApi } from '@kirocrew/app-sdk'
import { Btn, EmptyState, ErrorNotice, SegmentedControl } from '@kirocrew/app-sdk/ui'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { useStrings } from './strings'
import type { ResultMeta, WbsGroup, WbsNode, WbsResult, WbsRollup } from './types'
import { API, box, errMessage, qs, shortProjectNames } from './util'

type Scale = 'fit' | 'month' | 'week'

const STORE = 'redmine-board:wbs'
const ROW = 28
// 左の固定列の幅（件名・担当・開始・期日・進捗）
const COLS = { subject: 340, assignee: 110, start: 64, due: 64, done: 64 }
const LEFT = COLS.subject + COLS.assignee + COLS.start + COLS.due + COLS.done
const DAY = 86_400_000

function load(): { group: WbsGroup; scale: Scale } {
  try {
    const v = JSON.parse(localStorage.getItem(STORE) || '{}')
    return { group: v.group || 'project', scale: v.scale || 'fit' }
  } catch {
    return { group: 'project', scale: 'fit' }
  }
}

const dayNo = (v: string) => Math.floor(Date.UTC(+v.slice(0, 4), +v.slice(5, 7) - 1, +v.slice(8, 10)) / DAY)

/** 2026-11-30 -> 11/30（今年以外は 25/11/30） */
function md(v: string | null | undefined, year: string): string {
  if (!v) return '—'
  const [y, m, d] = v.split('-')
  return `${y === year ? '' : `${y.slice(2)}/`}${+m}/${+d}`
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
  const [{ group, scale }, setPrefs] = useState(load)
  const [closed, setClosed] = useState<Set<string>>(new Set())
  const setPref = (p: Partial<{ group: WbsGroup; scale: Scale }>) =>
    setPrefs((prev) => {
      const next = { ...prev, ...p }
      localStorage.setItem(STORE, JSON.stringify(next))
      return next
    })

  const q = useQuery({
    queryKey: ['wbs', expr, group],
    queryFn: ({ signal }) => api.get<WbsResult>(`${API}/wbs${qs({ query: expr, group })}`, { signal }),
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
  const axis = useMemo(() => {
    const r = data?.range
    const today = data?.today ? dayNo(data.today) : Math.floor(Date.now() / DAY)
    const a = Math.min(r?.start ? dayNo(r.start) : today, today) - 3
    const b = Math.max(r?.end ? dayNo(r.end) : today, today) + 7
    const days = Math.max(14, b - a)
    const px = scale === 'week' ? 18 : scale === 'month' ? 4 : Math.min(18, Math.max(0.6, 1100 / days))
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
  }, [data, scale])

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

  const x = (v: string) => (dayNo(v) - axis.start) * axis.px
  const cell = (w: number, extra?: CSSProperties): CSSProperties => ({
    width: w, flex: `0 0 ${w}px`, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
    padding: '0 6px', ...extra,
  })

  const bar = (start: string | null | undefined, due: string | null | undefined, pct: number, opts: { summary: boolean; done: boolean; overdue: boolean }) => {
    const color = opts.done ? 'var(--muted, #999)' : opts.overdue ? 'var(--err, #d33)' : 'var(--accent, #3b82f6)'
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
          background: opts.summary ? 'color-mix(in srgb, var(--fg, #222) 25%, transparent)' : `color-mix(in srgb, ${color} 30%, transparent)`,
          outline: opts.overdue ? `1px solid ${color}` : undefined,
        }}
      >
        <div style={{ width: `${Math.min(100, Math.max(0, pct))}%`, height: '100%', background: opts.summary ? 'var(--fg, #222)' : color, opacity: opts.summary ? 0.7 : 1 }} />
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
        <Btn onClick={() => setClosed(new Set())}>{S.wbsExpandAll}</Btn>
        <Btn onClick={collapseAll}>{S.wbsCollapseAll}</Btn>
        <span className="text-sm" style={{ fontWeight: 600 }}>{S.wbsSummary(data.total, data.nodes)}</span>
        {q.isFetching ? <span className="text-sm text-muted">…</span> : null}
      </div>
      <p className="text-sm text-muted" style={{ margin: '0 0 8px', fontSize: 12 }}>{S.wbsHint}</p>
      {data.truncated ? <p className="text-sm text-muted" style={{ margin: '0 0 8px' }}>{S.wbsTruncated(data.total)}</p> : null}
      {!rows.length ? (
        <EmptyState icon="🗂" title={S.noIssues} />
      ) : (
        <div style={{ ...box.card, overflow: 'auto', maxHeight: 'calc(100vh - 280px)', fontSize: 13 }}>
          <div style={{ width: LEFT + axis.width, position: 'relative' }}>
            {/* 見出し */}
            <div style={{ display: 'flex', position: 'sticky', top: 0, zIndex: 2, background: 'var(--card)', borderBottom: '1px solid var(--border)', height: ROW }}>
              <div style={{ ...sticky, zIndex: 3, fontWeight: 600 }} className="text-sm">
                <div style={cell(COLS.subject)}>{S.wbsColSubject}</div>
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
              const done = ru ? ru.closed === ru.leaves : n!.status.isClosed
              const overdue = ru ? ru.overdue : !!(n!.dueDate && data.today && n!.dueDate < data.today && !n!.status.isClosed)
              const selected = n != null && n.id === selectedId
              const title = isGroup
                ? `${r.label}\n${md(start, year)} – ${md(due, year)} · ${pct}% · ${S.wbsCount(ru!.closed, ru!.leaves)}`
                : `#${n!.id} ${n!.subject}\n${md(start, year)} – ${md(due, year)} · ${pct}% · ${n!.status.name}${n!.matched ? '' : `\n${S.wbsContext}`}`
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
                    <div style={cell(COLS.subject, { paddingLeft: 6 + r.depth * 16, display: 'flex', alignItems: 'center', gap: 4 })}>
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
                  <div style={{ position: 'relative', width: axis.width, flex: `0 0 ${axis.width}px`, opacity: n && !n.matched ? 0.55 : 1 }}>
                    {grid}
                    {bar(start, due, pct, { summary: !!ru, done, overdue })}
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
