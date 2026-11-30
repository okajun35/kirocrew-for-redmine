// Column catalog for the list view. Basic columns come from the list fetch;
// history columns need each issue's journals (an extra request per issue).
import type { IssueSummary } from './types'

export const BASIC_COLUMNS = [
  'id', 'subject', 'status', 'tracker', 'priority', 'assignee', 'author', 'created',
  'start', 'due', 'doneRatio', 'updated', 'project', 'version', 'category',
] as const
export const HISTORY_COLUMNS = [
  'commentCount', 'lastCommentOn', 'lastCommentBy', 'completedOn', 'assigneeChanges',
] as const

export const DEFAULT_COLUMNS = ['id', 'subject', 'status', 'assignee', 'due', 'updated']

const KNOWN = new Set<string>([...BASIC_COLUMNS, ...HISTORY_COLUMNS])

export const isHistory = (k: string) => (HISTORY_COLUMNS as readonly string[]).includes(k)
export const isCustom = (k: string) => /^cf:\d+$/.test(k)

/** Backend sort key per column; custom fields and history columns are not sortable. */
export const SORT_OF: Record<string, string> = {
  id: 'id', subject: 'subject', status: 'status', tracker: 'tracker', priority: 'priority',
  assignee: 'assigned_to', author: 'author', created: 'created_on', start: 'start_date',
  due: 'due_date', doneRatio: 'done_ratio', updated: 'updated_on', project: 'project',
  version: 'fixed_version', category: 'category',
}

/** Keep only known keys, no duplicates, at most 40; undefined when nothing valid is left. */
export function sanitizeColumns(v: unknown): string[] | undefined {
  if (!Array.isArray(v)) return undefined
  const out = [...new Set(v.filter((k): k is string => typeof k === 'string' && (KNOWN.has(k) || isCustom(k))))]
  return out.length ? out.slice(0, 40) : undefined
}

/** Custom fields present in the current results (id + name). */
export function customFieldsOf(issues: IssueSummary[]): { id: number; name: string }[] {
  const m = new Map<number, string>()
  for (const it of issues) for (const c of it.customFields ?? []) if (!m.has(c.id)) m.set(c.id, c.name)
  return [...m].map(([id, name]) => ({ id, name }))
}
