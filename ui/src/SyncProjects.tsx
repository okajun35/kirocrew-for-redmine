// Settings card: which projects the local copy holds (SPEC-local-index §4).
// A checked parent includes every subproject, so its children show
// "included by parent" and cannot be toggled on their own.
import { useAppApi } from '@kirocrew/app-sdk'
import { Btn, Card, CardTitle, Input } from '@kirocrew/app-sdk/ui'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useStrings } from './strings'
import type { ClosedPolicy, Meta, SettingsView } from './types'
import { API } from './util'

type Project = Meta['projects'][number]
type Counts = Record<string, { all?: number; open?: number; error?: string }>
type CountsResult = { counts: Counts; secsPerIssue: { page: number; journal: number } }

export default function SyncProjects({
  settings,
  meta,
  saving,
  onSave,
}: {
  settings: SettingsView | undefined
  meta: Meta
  saving: boolean
  onSave: (body: { syncRoots: number[]; closedPolicy: ClosedPolicy }) => void
}) {
  const api = useAppApi()
  const S = useStrings()
  const [roots, setRoots] = useState<number[]>([])
  const [policy, setPolicy] = useState<ClosedPolicy>('all')
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [filter, setFilter] = useState('')

  useEffect(() => {
    setRoots(settings?.syncRoots ?? [])
    setPolicy(settings?.closedPolicy ?? 'all')
  }, [JSON.stringify(settings?.syncRoots ?? []), settings?.closedPolicy]) // eslint-disable-line react-hooks/exhaustive-deps

  const { byId, kids, tops } = useMemo(() => {
    const byId = new Map(meta.projects.map((p) => [p.id, p]))
    const kids = new Map<number | null, Project[]>()
    for (const p of meta.projects) {
      const parent = p.parentId != null && byId.has(p.parentId) ? p.parentId : null
      kids.set(parent, [...(kids.get(parent) ?? []), p])
    }
    return { byId, kids, tops: kids.get(null) ?? [] }
  }, [meta.projects])

  const ancestorChecked = (p: Project): boolean => {
    let cur = p.parentId != null ? byId.get(p.parentId) : undefined
    while (cur) {
      if (roots.includes(cur.id)) return true
      cur = cur.parentId != null ? byId.get(cur.parentId) : undefined
    }
    return false
  }

  const descendants = (id: number): number[] =>
    (kids.get(id) ?? []).flatMap((c) => [c.id, ...descendants(c.id)])

  const toggle = (p: Project, on: boolean) =>
    setRoots((r) => {
      // a parent replaces any subproject chosen before it
      const drop = new Set(on ? descendants(p.id) : [])
      const next = r.filter((x) => x !== p.id && !drop.has(x))
      return on ? [...next, p.id] : next
    })

  // rows on screen: filtered, or the tree with opened nodes
  const f = filter.trim().toLowerCase()
  const rows: { p: Project; depth: number }[] = []
  if (f) {
    for (const p of meta.projects) {
      if (p.name.toLowerCase().includes(f) || p.identifier.toLowerCase().includes(f)) rows.push({ p, depth: 0 })
    }
  } else {
    const walk = (list: Project[], depth: number) => {
      for (const p of list) {
        rows.push({ p, depth })
        if (open.has(p.id)) walk(kids.get(p.id) ?? [], depth + 1)
      }
    }
    walk(tops, 0)
  }
  const visibleIds = rows.slice(0, 60).map((r) => r.p.id)
  const countIds = Array.from(new Set([...visibleIds, ...roots])).sort((a, b) => a - b)

  // counted only while this card is open (two limit=1 requests per project)
  const counts = useQuery({
    queryKey: ['syncCounts', countIds.join(',')],
    queryFn: () => api.get<CountsResult>(`${API}/sync/counts?ids=${countIds.join(',')}`),
    enabled: countIds.length > 0,
    staleTime: 5 * 60_000,
  })
  const c = counts.data?.counts ?? {}

  const total = roots.reduce((n, id) => {
    const x = c[String(id)]
    return n + (policy === 'none' ? x?.open ?? 0 : x?.all ?? 0)
  }, 0)
  const per = counts.data?.secsPerIssue
  const minutes = per ? Math.max(1, Math.ceil((total * (per.page + per.journal)) / 60)) : null

  return (
    <Card>
      <CardTitle>{S.syncTitle}</CardTitle>
      <p className="text-sm text-muted" style={{ marginBottom: 8 }}>{S.syncHint}</p>
      <Input
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        placeholder={S.syncFilter}
        style={{ width: '100%', marginBottom: 6 }}
      />
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, maxHeight: 360, overflowY: 'auto', fontSize: 13 }}>
        {rows.map(({ p, depth }) => {
          const inherited = ancestorChecked(p)
          const hasKids = (kids.get(p.id) ?? []).length > 0
          const n = c[String(p.id)]
          return (
            <li key={p.id} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '2px 0', paddingLeft: depth * 18 }}>
              {!f && hasKids ? (
                <button
                  type="button"
                  aria-label={open.has(p.id) ? S.projectCollapse : S.projectExpand}
                  onClick={() => setOpen((o) => {
                    const x = new Set(o)
                    if (x.has(p.id)) x.delete(p.id)
                    else x.add(p.id)
                    return x
                  })}
                  style={{ width: 18, border: 'none', background: 'none', cursor: 'pointer', padding: 0 }}
                >
                  {open.has(p.id) ? '▾' : '▸'}
                </button>
              ) : <span style={{ width: 18 }} />}
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, flex: 1, minWidth: 0 }}>
                <input
                  type="checkbox"
                  checked={inherited || roots.includes(p.id)}
                  disabled={inherited}
                  onChange={(e) => toggle(p, e.target.checked)}
                />
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}</span>
                {inherited ? <span className="text-muted">{S.inParens(S.syncIncluded)}</span> : null}
              </label>
              <span className="text-muted" style={{ whiteSpace: 'nowrap' }}>
                {n && n.all != null ? S.syncCount(n.all, n.open ?? 0) : ''}
              </span>
            </li>
          )
        })}
      </ul>
      <fieldset style={{ border: 'none', padding: 0, margin: '10px 0' }}>
        <legend className="text-sm" style={{ marginBottom: 4 }}>{S.syncClosedPolicy}</legend>
        {([['all', S.syncClosedAll], ['recent_year', S.syncClosedRecent], ['none', S.syncClosedNone]] as const).map(([k, label]) => (
          <label key={k} className="text-sm" style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '1px 0' }}>
            <input type="radio" name="rb-closed-policy" checked={policy === k} onChange={() => setPolicy(k)} />
            {label}
          </label>
        ))}
      </fieldset>
      {roots.length && minutes != null ? (
        <p className="text-sm" style={{ marginBottom: 8 }}>{S.syncEstimate(total, minutes)}</p>
      ) : null}
      <Btn disabled={saving} onClick={() => onSave({ syncRoots: roots, closedPolicy: policy })}>{S.syncSave}</Btn>
    </Card>
  )
}
