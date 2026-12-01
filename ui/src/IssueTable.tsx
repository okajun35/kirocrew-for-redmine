import { useAppApi } from '@kirocrew/app-sdk'
import { Badge, Btn, EmptyState, ErrorNotice } from '@kirocrew/app-sdk/ui'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type CSSProperties, type ReactNode, type TdHTMLAttributes } from 'react'
import ColumnPicker from './ColumnPicker'
import { DEFAULT_COLUMNS, SORT_OF, customFieldsOf, isCustom, isHistory } from './columns'
import { useStrings } from './strings'
import type { IssueSummary, ResultMeta, SearchResult } from './types'
import { API, box, errMessage, fmtDay, fmtWhen, priorityTone, qs, shortProjectNames } from './util'

const PAGE = 50

export default function IssueTable({
  expr,
  sort,
  onSort,
  selectedId,
  onSelect,
  onVisible,
  onResult,
  showAuthor = false,
  onSetFilter,
  columns,
  onColumns,
}: {
  expr: string
  sort: string
  onSort: (s: string) => void
  selectedId: number | null
  onSelect: (id: number) => void
  onVisible: (ids: number[]) => void
  onResult: (r: ResultMeta) => void
  /** show the author (requester) instead of the assignee, e.g. on "assigned to me" */
  showAuthor?: boolean
  /** click a cell value to filter by it (field, id) */
  onSetFilter?: (field: string, value: string) => void
  /** chosen columns in order; undefined = default set (+ project when results span projects) */
  columns?: string[]
  onColumns: (c: string[] | undefined) => void
}) {
  const api = useAppApi()
  const S = useStrings()
  const [offset, setOffset] = useState(0)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [key, dir] = (sort || 'updated_on:desc').split(':') as [string, 'asc' | 'desc']
  const history = (columns ?? []).some(isHistory)

  useEffect(() => setOffset(0), [expr, sort])

  const q = useQuery({
    queryKey: ['issues', expr, sort, offset, history],
    queryFn: ({ signal }) =>
      api.get<SearchResult>(
        `${API}/issues${qs({ query: expr, sort, offset, limit: PAGE, history: history ? '1' : undefined, current: '1' })}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
  })

  const data = q.data
  useEffect(() => {
    if (data) {
      onResult(data)
      onVisible(data.issues.map((i) => i.id))
      if (data.direct && data.issues.length === 1) onSelect(data.direct)
    }
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps

  const projectNames = useMemo(
    () => shortProjectNames((data?.issues ?? []).map((i) => i.project?.name ?? '').filter(Boolean)),
    [data],
  )
  const filterCell = (field: string, ref: { id: number; name: string } | null | undefined) =>
    ref && onSetFilter ? (
      <span
        role="button"
        title={S.clickToSetFilter}
        onClick={(e) => {
          e.stopPropagation()
          onSetFilter(field, String(ref.id))
        }}
        style={{ cursor: 'pointer', textDecoration: 'underline dotted' }}
      >
        {ref.name}
      </span>
    ) : (ref?.name ?? null)

  const issuesNow = data?.issues ?? []
  const customFields = useMemo(() => customFieldsOf(issuesNow), [data]) // eslint-disable-line react-hooks/exhaustive-deps
  const multiProject = new Set(issuesNow.map((i) => i.project?.id)).size > 1
  const cols: string[] = useMemo(() => {
    if (columns) return columns
    let c = DEFAULT_COLUMNS.map((k) => (k === 'assignee' && showAuthor ? 'author' : k))
    if (multiProject) c = [...c.slice(0, -1), 'project', ...c.slice(-1)]
    return c
  }, [columns, showAuthor, multiProject])

  const labels: Record<string, string> = {
    id: S.colId, subject: S.colSubject, status: S.colStatus, tracker: S.colTracker, priority: S.colPriority,
    assignee: S.colAssignee, author: S.colAuthor, created: S.colCreated, start: S.colStart, due: S.colDue,
    doneRatio: S.colDoneRatio, updated: S.colUpdated, project: S.colProject, version: S.colVersion,
    category: S.colCategory, commentCount: S.colCommentCount, lastCommentOn: S.colLastCommentOn,
    lastCommentBy: S.colLastCommentBy, completedOn: S.colCompletedOn, assigneeChanges: S.colAssigneeChanges,
  }
  const label = (k: string) => {
    if (isCustom(k)) {
      const id = Number(k.slice(3))
      return customFields.find((c) => c.id === id)?.name ?? `#${id}`
    }
    return labels[k] ?? k
  }
  const widths: Record<string, number> = { id: 60, status: 120, priority: 100, assignee: 140, author: 140, due: 100, updated: 150 }

  const header = (k: string) => {
    const sk = SORT_OF[k]
    return (
      <th
        key={k}
        style={{ textAlign: 'left', padding: '6px 8px', width: widths[k], cursor: sk ? 'pointer' : undefined, whiteSpace: 'nowrap' }}
        aria-sort={sk && key === sk ? (dir === 'asc' ? 'ascending' : 'descending') : undefined}
        onClick={() => sk && onSort(`${sk}:${key === sk && dir === 'desc' ? 'asc' : 'desc'}`)}
      >
        {label(k)}
        {sk && key === sk ? (dir === 'asc' ? ' ▲' : ' ▼') : ''}
      </th>
    )
  }

  const cell = (k: string, it: IssueSummary) => {
    const td = (child: ReactNode, style?: CSSProperties, extra?: TdHTMLAttributes<HTMLTableCellElement>) => (
      <td key={k} style={{ padding: '6px 8px', ...style }} {...extra}>{child}</td>
    )
    const muted = { ...box.muted, whiteSpace: 'nowrap' } as const
    const h = it.history
    const hv = (f: (x: NonNullable<typeof h>) => ReactNode) =>
      td(h === undefined ? '…' : h === null ? '—' : f(h) ?? '—', muted)
    switch (k) {
      case 'id': return td(`#${it.id}`, box.muted)
      case 'subject':
        return td(
          <>
            {it.tracker && !cols.includes('tracker') ? <span style={box.muted}>[{it.tracker.name}] </span> : null}
            {it.subject}
          </>,
        )
      case 'status':
        return td(
          <Badge variant={it.status.isClosed ? 'muted' : 'aim'}>
            {it.status.isClosed ? `✓ ${it.status.name}` : it.status.name}
          </Badge>,
          { cursor: onSetFilter ? 'pointer' : undefined },
          {
            title: onSetFilter ? S.clickToSetFilter : undefined,
            onClick: (e) => {
              if (!onSetFilter) return
              e.stopPropagation()
              onSetFilter('status', String(it.status.id))
            },
          },
        )
      case 'tracker': return td(it.tracker?.name ?? '—', muted)
      case 'priority': return td(<Badge variant={priorityTone(it.priority?.name)}>{it.priority?.name ?? '—'}</Badge>)
      case 'assignee':
        return td(filterCell('assignee', it.assignedTo) ?? S.unassigned, it.assignedTo ? {} : box.muted)
      case 'author': return td(filterCell('author', it.author) ?? '—')
      case 'created': return td(fmtDay(it.createdOn), muted)
      case 'start': return td(fmtDay(it.startDate), muted)
      case 'due':
        return td(it.dueDate ? fmtDay(it.dueDate) : '—', {
          whiteSpace: 'nowrap', ...(isOverdue(it) ? { color: 'var(--err, #d33)' } : box.muted),
        })
      case 'doneRatio': return td(it.doneRatio == null ? '—' : `${it.doneRatio}%`, muted)
      case 'updated': return td(fmtWhen(it.updatedOn), muted)
      case 'project':
        return td(
          it.project ? projectNames.get(it.project.name) ?? it.project.name : '',
          { ...muted, maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis' },
          { title: it.project?.name },
        )
      case 'version': return td(it.fixedVersion?.name ?? '—', muted)
      case 'category': return td(it.category?.name ?? '—', muted)
      case 'commentCount': return hv((x) => x.commentCount)
      case 'lastCommentOn': return hv((x) => (x.lastCommentOn ? fmtWhen(x.lastCommentOn) : null))
      case 'lastCommentBy': return hv((x) => x.lastCommentBy?.name ?? null)
      case 'completedOn': return hv((x) => (x.completedOn ? fmtWhen(x.completedOn) : null))
      case 'assigneeChanges': return hv((x) => x.assigneeChanges)
      default:
        if (isCustom(k)) {
          const id = Number(k.slice(3))
          return td(it.customFields?.find((c) => c.id === id)?.value || '—', muted)
        }
        return td('')
    }
  }

  if (q.error) return <ErrorNotice message={errMessage(q.error, S.errorFor, S.errorGeneric)} />
  if (!data) return <p className="text-sm text-muted">{S.loading}</p>
  if (!data.issues.length) return <EmptyState icon="🔍" title={S.noIssues} />

  return (
    <>
    <div className="flex items-center gap-2" style={{ margin: '0 0 6px', position: 'relative' }}>
    <p className="text-sm" style={{ margin: 0, fontWeight: 600, flex: 1 }}>
      {S.totalCount(data.total)}
      {data.total > data.issues.length ? (
        <span className="text-muted" style={{ fontWeight: 400 }}>
          {' '}({S.pageInfo(data.offset + 1, data.offset + data.issues.length, data.total)})
        </span>
      ) : null}
      {q.isFetching && history ? <span className="text-muted" style={{ fontWeight: 400 }}> …</span> : null}
      {key === 'relevance' && data.ranked === false ? (
        <span className="text-muted" style={{ fontWeight: 400 }}> · {S.sortRelevanceNoKeyword}</span>
      ) : null}
    </p>
    <Btn
      type="button"
      primary={key === 'relevance'}
      title={S.sortRelevanceHint}
      aria-pressed={key === 'relevance'}
      onClick={() => onSort(key === 'relevance' ? 'updated_on:desc' : 'relevance:desc')}
    >
      {S.sortRelevance}
    </Btn>
    <Btn type="button" primary={pickerOpen} onClick={() => setPickerOpen((o) => !o)} aria-expanded={pickerOpen}>
      {S.columnsBtn}
    </Btn>
    {pickerOpen ? (
      <ColumnPicker
        value={cols}
        label={label}
        customFields={customFields}
        onChange={onColumns}
        onReset={() => onColumns(undefined)}
        onClose={() => setPickerOpen(false)}
      />
    ) : null}
    </div>
    <div style={{ ...box.card, overflow: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
        <thead style={{ borderBottom: '1px solid var(--border)' }}>
          <tr>{cols.map(header)}</tr>
        </thead>
        <tbody>
          {data.issues.map((it) => (
            <tr
              key={it.id}
              tabIndex={0}
              onClick={() => onSelect(it.id)}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onSelect(it.id))}
              aria-selected={selectedId === it.id}
              style={{
                borderBottom: '1px solid var(--border)',
                cursor: 'pointer',
                background: selectedId === it.id ? 'var(--bg-hover)' : undefined,
              }}
            >
              {cols.map((k) => cell(k, it))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-center gap-2" style={{ padding: 8, justifyContent: 'flex-end' }}>
        <span className="text-sm text-muted">
          {S.pageInfo(data.offset + 1, data.offset + data.issues.length, data.total)}
        </span>
        <Btn disabled={offset === 0 || q.isFetching} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          {S.prev}
        </Btn>
        <Btn
          disabled={offset + PAGE >= data.total || q.isFetching}
          onClick={() => setOffset(offset + PAGE)}
        >
          {S.next}
        </Btn>
      </div>
    </div>
    </>
  )
}

function isOverdue(it: { dueDate: string | null; status: { isClosed: boolean } }): boolean {
  if (!it.dueDate || it.status.isClosed) return false
  const today = new Date()
  const ymd = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
  return it.dueDate < ymd
}
