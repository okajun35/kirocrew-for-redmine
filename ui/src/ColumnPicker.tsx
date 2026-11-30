import { Btn } from '@kirocrew/app-sdk/ui'
import { BASIC_COLUMNS, HISTORY_COLUMNS, isHistory } from './columns'
import { useStrings } from './strings'
import { box } from './util'

/** Checkbox list with up/down reordering. `value` is the effective, ordered column list. */
export default function ColumnPicker({
  value,
  label,
  customFields,
  onChange,
  onReset,
  onClose,
}: {
  value: string[]
  label: (key: string) => string
  customFields: { id: number; name: string }[]
  onChange: (cols: string[]) => void
  onReset: () => void
  onClose: () => void
}) {
  const S = useStrings()
  const move = (i: number, d: number) => {
    const j = i + d
    if (j < 0 || j >= value.length) return
    const n = [...value]
    ;[n[i], n[j]] = [n[j], n[i]]
    onChange(n)
  }
  const remove = (k: string) => onChange(value.filter((x) => x !== k))
  const add = (k: string) => onChange([...value, k])
  const cfKeys = customFields.map((c) => `cf:${c.id}`)
  const group = (title: string, keys: readonly string[]) => {
    const rest = keys.filter((k) => !value.includes(k))
    if (!rest.length) return null
    return (
      <div style={{ marginTop: 8 }}>
        <div className="text-sm text-muted">{title}</div>
        {rest.map((k) => (
          <label key={k} className="text-sm" style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '2px 0' }}>
            <input type="checkbox" checked={false} onChange={() => add(k)} aria-label={`${S.columnsAdd}: ${label(k)}`} />
            {label(k)}
          </label>
        ))}
      </div>
    )
  }
  return (
    <div
      role="dialog"
      aria-label={S.columnsTitle}
      style={{
        ...box.card, position: 'absolute', right: 0, top: '100%', zIndex: 20, width: 300,
        maxHeight: '60vh', overflowY: 'auto', padding: 10, background: 'var(--card)',
        boxShadow: '0 4px 16px rgba(0,0,0,.2)',
      }}
    >
      <div className="flex items-center gap-2">
        <strong className="text-sm" style={{ flex: 1 }}>{S.columnsTitle}</strong>
        <Btn type="button" onClick={onReset}>{S.columnsReset}</Btn>
        <Btn type="button" onClick={onClose} aria-label={S.columnsClose}>✕</Btn>
      </div>
      <div className="text-sm text-muted" style={{ marginTop: 8 }}>{S.columnsShown}</div>
      {value.map((k, i) => (
        <div key={k} className="flex items-center gap-1 text-sm" style={{ padding: '2px 0' }}>
          <span style={{ flex: 1 }}>
            {label(k)}
            {isHistory(k) ? ' ⏱' : ''}
          </span>
          <Btn type="button" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`${S.columnsUp}: ${label(k)}`}>↑</Btn>
          <Btn type="button" disabled={i === value.length - 1} onClick={() => move(i, 1)} aria-label={`${S.columnsDown}: ${label(k)}`}>↓</Btn>
          <Btn type="button" disabled={value.length <= 1} onClick={() => remove(k)} aria-label={`${S.columnsRemove}: ${label(k)}`}>✕</Btn>
        </div>
      ))}
      {group(S.columnsBasic, BASIC_COLUMNS)}
      {group(S.columnsCustom, cfKeys)}
      {group(S.columnsHistory, HISTORY_COLUMNS)}
    </div>
  )
}
