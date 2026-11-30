// Sync status above the list and board: last sync, progress, failures and
// "sync now" (SPEC-local-index §5.5). Polls fast while a sync runs.
import { useAppApi } from '@kirocrew/app-sdk'
import { Btn } from '@kirocrew/app-sdk/ui'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useStrings } from './strings'
import type { SyncStatus } from './types'
import { API, errMessage } from './util'

export function useSyncStatus(enabled: boolean) {
  const api = useAppApi()
  return useQuery({
    queryKey: ['sync'],
    queryFn: () => api.get<SyncStatus>(`${API}/sync/status`),
    enabled,
    refetchInterval: (q) => (q.state.data?.progress.running ? 3000 : 60000),
  })
}

export function useAgo() {
  const S = useStrings()
  return (iso: string | null | undefined) => {
    if (!iso) return S.syncNever
    const mins = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
    if (mins < 1) return S.agoNow
    if (mins < 60) return S.agoMinutes(mins)
    if (mins < 60 * 24) return S.agoHours(Math.floor(mins / 60))
    return S.agoDays(Math.floor(mins / 1440))
  }
}

export default function SyncBar() {
  const api = useAppApi()
  const qc = useQueryClient()
  const S = useStrings()
  const ago = useAgo()
  const q = useSyncStatus(true)
  const st = q.data
  const running = !!st?.progress.running
  const wasRunning = useRef(false)

  // a sync just finished: the copy changed, so re-read list, board and counts
  useEffect(() => {
    if (wasRunning.current && !running) {
      for (const k of ['issues', 'board', 'tabCount']) qc.invalidateQueries({ queryKey: [k] })
    }
    wasRunning.current = running
  }, [running, qc])

  const run = useMutation({
    mutationFn: () => api.post<SyncStatus>(`${API}/sync/run`, {}),
    onSuccess: (d) => qc.setQueryData(['sync'], d),
  })

  if (!st) return null
  const failures = Math.max(0, ...st.roots.map((r) => r.consecutiveFailures || 0))
  const lastError = st.roots.find((r) => r.lastError)?.lastError ?? st.progress.error
  const warn = failures >= 3
  const p = st.progress
  const text = running
    ? p.phase === 'journals' ? S.syncRunningJournals(p.done, p.total) : S.syncRunningIssues(p.done)
    : S.syncLast(ago(st.syncedAt), st.issues)

  return (
    <div
      className="text-sm"
      role="status"
      style={{
        display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8,
        padding: '4px 8px', borderRadius: 6,
        border: `1px solid ${warn ? 'var(--warn, #c80)' : 'var(--border)'}`,
        color: warn ? 'var(--warn, #c80)' : undefined,
      }}
    >
      <span>{running ? '⟳ ' : ''}{text}</span>
      {!running && st.journalsPending ? <span className="text-muted">{S.syncJournalsPending(st.journalsPending)}</span> : null}
      {lastError && !running ? <span>⚠ {S.syncFailed(S.errorFor(lastError) ?? lastError)}</span> : null}
      {run.error ? <span>⚠ {errMessage(run.error, S.errorFor, S.errorGeneric)}</span> : null}
      <span style={{ flex: 1 }} />
      <Btn type="button" disabled={running || run.isPending} onClick={() => run.mutate()}>{S.syncNow}</Btn>
    </div>
  )
}
