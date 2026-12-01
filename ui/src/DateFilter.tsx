// 期間の絞り込み: 「どの日付で」と「いつ」の 2 つのプルダウン。検索式の updated:… などの 1 トークンを読み書きする。
// 検索式にある書き方（今日・今週・<7d・a..b など）はそのまま使い、先の期間（今後 7 日・来月など）は日付の範囲に直す。
import { useEffect, useState } from 'react'
import { useStrings } from './strings'
import { TAB_TOKEN_SET, addToken, qv, splitTokens } from './util'

export const DATE_FIELDS = ['updated', 'created', 'due', 'start', 'closed'] as const
export type DateField = (typeof DATE_FIELDS)[number]
const FUTURE_FIELDS: DateField[] = ['due', 'start']

type Preset =
  | '' | 'today' | 'yesterday' | 'this-week' | 'last-week' | 'this-month' | 'last-month' | 'this-year'
  | 'past7' | 'past30' | 'next7' | 'next30' | 'next-week' | 'next-month' | 'custom'

const PAST: Preset[] = ['today', 'yesterday', 'this-week', 'last-week', 'this-month', 'last-month', 'this-year', 'past7', 'past30']
const FUTURE: Preset[] = ['next7', 'next30', 'next-week', 'next-month']
const WORDS = new Set(['today', 'yesterday', 'this-week', 'last-week', 'this-month', 'last-month', 'this-year'])

const pad = (n: number) => String(n).padStart(2, '0')
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)

/** 先の期間の日付の範囲（今日を含む） */
function futureRange(p: Preset, today = new Date()): [string, string] | null {
  if (p === 'next7') return [ymd(today), ymd(addDays(today, 7))]
  if (p === 'next30') return [ymd(today), ymd(addDays(today, 30))]
  if (p === 'next-week') {
    const mon = addDays(today, 7 - ((today.getDay() + 6) % 7))
    return [ymd(mon), ymd(addDays(mon, 6))]
  }
  if (p === 'next-month') {
    const a = new Date(today.getFullYear(), today.getMonth() + 1, 1)
    const b = new Date(today.getFullYear(), today.getMonth() + 2, 0)
    return [ymd(a), ymd(b)]
  }
  return null
}

/** 検索式の値 → プルダウンの状態 */
function parse(value: string): { preset: Preset | 'raw'; from: string; to: string } {
  const v = value.toLowerCase()
  if (WORDS.has(v)) return { preset: v as Preset, from: '', to: '' }
  if (v === '<7d') return { preset: 'past7', from: '', to: '' }
  if (v === '<30d') return { preset: 'past30', from: '', to: '' }
  const m = /^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$/.exec(v)
  if (m) {
    for (const p of FUTURE) {
      const r = futureRange(p)
      if (r && r[0] === m[1] && r[1] === m[2]) return { preset: p, from: m[1], to: m[2] }
    }
    return { preset: 'custom', from: m[1], to: m[2] }
  }
  let d = /^>=(\d{4}-\d{2}-\d{2})$/.exec(v)
  if (d) return { preset: 'custom', from: d[1], to: '' }
  d = /^<=(\d{4}-\d{2}-\d{2})$/.exec(v)
  if (d) return { preset: 'custom', from: '', to: d[1] }
  d = /^=?(\d{4}-\d{2}-\d{2})$/.exec(v)
  if (d) return { preset: 'custom', from: d[1], to: d[1] }
  return { preset: 'raw', from: '', to: '' }
}

/** プルダウンの状態 → 検索式の値（null は条件なし） */
function toValue(preset: Preset, from: string, to: string): string | null {
  if (!preset) return null
  if (WORDS.has(preset)) return preset
  if (preset === 'past7') return '<7d'
  if (preset === 'past30') return '<30d'
  const r = futureRange(preset)
  if (r) return `${r[0]}..${r[1]}`
  if (preset === 'custom') {
    if (from && to) return from <= to ? `${from}..${to}` : `${to}..${from}`
    if (from) return `>=${from}`
    if (to) return `<=${to}`
    return null
  }
  return null
}

/** 検索式の中の、期間の絞り込みが表している 1 トークン（タブのトークン due:overdue は除く） */
export function dateToken(expr: string): { field: DateField; value: string; token: string } | null {
  for (const t of splitTokens(expr)) {
    if (TAB_TOKEN_SET.has(t)) continue
    const m = /^([a-z]+):(.+)$/.exec(t)
    if (m && (DATE_FIELDS as readonly string[]).includes(m[1])) {
      return { field: m[1] as DateField, value: m[2].replace(/^"|"$/g, ''), token: t }
    }
  }
  return null
}

const selectStyle = { fontSize: 13, padding: '4px 6px', maxWidth: 200 }
const dateStyle = { fontSize: 13, padding: '3px 6px', border: '1px solid var(--border)', borderRadius: 6, background: 'var(--bg, transparent)', color: 'inherit' }

export default function DateFilter({ expr, setExpr }: { expr: string; setExpr: (e: string) => void }) {
  const S = useStrings()
  const cur = dateToken(expr)
  const [field, setFieldState] = useState<DateField>(cur?.field ?? 'updated')
  useEffect(() => {
    if (cur) setFieldState(cur.field)
  }, [cur?.field]) // eslint-disable-line react-hooks/exhaustive-deps
  const state = cur ? parse(cur.value) : { preset: '' as Preset, from: '', to: '' }
  const [custom, setCustom] = useState(state.preset === 'custom')
  useEffect(() => setCustom(state.preset === 'custom'), [cur?.value]) // eslint-disable-line react-hooks/exhaustive-deps
  const [from, setFrom] = useState(state.from)
  const [to, setTo] = useState(state.to)
  useEffect(() => {
    setFrom(state.from)
    setTo(state.to)
  }, [cur?.value]) // eslint-disable-line react-hooks/exhaustive-deps

  // 今のトークンだけを外して field:value を足す（タブの due:overdue など他のトークンは残す）
  const write = (f: DateField, value: string | null) => {
    const e = cur ? splitTokens(expr).filter((t) => t !== cur.token).join(' ') : expr
    setExpr(value ? addToken(e, `${f}:${qv(value)}`) : e)
  }

  const presets = FUTURE_FIELDS.includes(field) ? [...PAST, ...FUTURE] : PAST
  const preset: Preset | 'raw' = custom ? 'custom' : state.preset

  return (
    <span className="flex items-center gap-2" role="group" aria-label={S.dateFilter} style={{ flexWrap: 'wrap' }}>
      <select
        aria-label={S.dateFilterField}
        value={field}
        onChange={(e) => {
          const f = e.target.value as DateField
          setFieldState(f)
          if (!cur) return
          // 先の期間は期日と開始日だけ。合わない項目へ移したら条件を外す
          const keep = FUTURE.includes(state.preset as Preset) && !FUTURE_FIELDS.includes(f) ? null : cur.value
          write(f, keep)
        }}
        style={selectStyle}
      >
        {DATE_FIELDS.map((f) => <option key={f} value={f}>{S.dateFields[f]}</option>)}
      </select>
      <select
        aria-label={S.dateFilterRange}
        value={preset}
        onChange={(e) => {
          const p = e.target.value as Preset
          if (p === 'custom') {
            setCustom(true)
            const v = toValue('custom', from, to)
            if (v) write(field, v)
            return
          }
          setCustom(false)
          write(field, toValue(p, '', ''))
        }}
        style={selectStyle}
      >
        <option value="">{S.dateAny}</option>
        {preset === 'raw' && cur ? <option value="raw">{cur.value}</option> : null}
        {presets.map((p) => <option key={p} value={p}>{S.datePresets[p as Exclude<Preset, '' | 'custom'>]}</option>)}
        <option value="custom">{S.dateCustom}</option>
      </select>
      {custom ? (
        <>
          <input
            type="date"
            aria-label={S.dateFrom}
            value={from}
            onChange={(e) => {
              setFrom(e.target.value)
              write(field, toValue('custom', e.target.value, to))
            }}
            style={dateStyle}
          />
          <span className="text-muted">{S.dateRangeSep}</span>
          <input
            type="date"
            aria-label={S.dateTo}
            value={to}
            onChange={(e) => {
              setTo(e.target.value)
              write(field, toValue('custom', from, e.target.value))
            }}
            style={dateStyle}
          />
        </>
      ) : null}
    </span>
  )
}
