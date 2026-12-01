export interface Ref {
  id: number
  name: string
}

export interface StatusRef extends Ref {
  isClosed: boolean
}

export interface IssueSummary {
  id: number
  subject: string
  project: Ref | null
  tracker: Ref | null
  status: StatusRef
  priority: Ref | null
  assignedTo: Ref | null
  author: Ref | null
  parentId: number | null
  doneRatio: number | null
  startDate?: string | null
  dueDate: string | null
  fixedVersion?: Ref | null
  category?: Ref | null
  customFields?: { id: number; name: string; value: string }[]
  createdOn: string | null
  updatedOn: string | null
  url: string
  /** only when a history column is shown */
  history?: IssueHistory | null
}

export interface IssueHistory {
  commentCount: number
  lastCommentOn: string | null
  lastCommentBy: Ref | null
  completedOn: string | null
  assigneeChanges: number
}

export interface Journal {
  id: number
  user: Ref | null
  createdOn: string | null
  notes: string
  private: boolean
  details: { property: string; name: string; oldValue: string | null; newValue: string | null }[]
}

export interface IssueDetail extends IssueSummary {
  description: string
  startDate: string | null
  journals: Journal[]
  attachments: { id: number; filename: string; filesize: number; contentType: string; url: string }[]
  relations: { id: number; type: string; issueId: number; issueToId: number }[]
  children: { id: number; subject: string; tracker: Ref | null }[]
  allowedStatuses: StatusRef[] | null
}

export interface Chip {
  kind: 'filter' | 'text'
  field?: string
  op?: string
  values?: string[]
  text?: string
  negated?: boolean
  raw: string
}

export interface QueryError {
  token: string
  code: string
  value?: string
  suggestion?: string
}

export interface ResultMeta {
  chips: Chip[]
  errors: QueryError[]
  note?: string
}

export interface SearchResult extends ResultMeta {
  issues: IssueSummary[]
  total: number
  offset: number
  limit: number
  direct?: number
  /** sort=relevance のとき: キーワードで並べたら true、キーワードが無く更新日順なら false */
  ranked?: boolean | null
}

export type WbsGroup = 'none' | 'project' | 'category' | 'version' | 'assignee'

/** 進み具合の 5 段階（rb_core/wbs.py の HEALTH と同じ） */
export type WbsHealth = 'done' | 'planned' | 'ontrack' | 'behind' | 'overdue'

export interface WbsRollup {
  start: string | null
  due: string | null
  expectedRatio: number | null
  health: WbsHealth
  healthCounts: Record<WbsHealth, number>
  doneRatio: number
  leaves: number
  closed: number
  estimatedHours: number | null
  overdue: boolean
}

export interface WbsNode extends IssueSummary {
  estimatedHours: number | null
  /** 開始日〜期日のうち今日までに過ぎた割合（%） */
  expectedRatio: number | null
  health: WbsHealth
  /** 検索式に合ったチケットなら true。祖先・子孫として足したものは false */
  matched: boolean
  /** 子を持つ行だけ。子からの積み上げ */
  rollup: WbsRollup | null
  children: WbsNode[]
}

export interface WbsGroupRow {
  key: string
  id: number | null
  name: string | null
  projectName: string | null
  rollup: WbsRollup
  children: WbsNode[]
}

export interface WbsResult extends ResultMeta {
  group: WbsGroup
  groups: WbsGroupRow[]
  total: number
  nodes: number
  truncated: boolean
  range: { start: string | null; end: string | null }
  today: string
}

export interface SimilarIssue extends IssueSummary {
  score: number
  common: string[]
  snippet: string | null
}

export interface SimilarResult {
  id: number
  issues: SimilarIssue[]
}

export type BoardAxis = 'stage' | 'assignee'
export type StageKey = 'todo' | 'doing' | 'review' | 'done'

export interface BoardColumn {
  /** stage key, 'user:<id>', 'none' or 'status:<id>' */
  key: string
  issues: IssueSummary[]
  total: number
  /** stage / status axis */
  statusIds?: number[]
  status?: StatusRef
  /** assignee axis (null = unassigned) */
  assigneeId?: number | null
  name?: string | null
}

export interface BoardResult extends ResultMeta {
  axis?: 'status' | BoardAxis
  columns: BoardColumn[]
  perColumn: number
  /** assignee axis: grouped from the first N issues only */
  truncated?: boolean
  totalIssues?: number
}

export interface VersionProgress {
  id: number
  name: string
  status: string
  dueDate: string | null
  projectId: number | null
  total: number
  closed: number
}

export interface FieldMeta {
  key: string
  aliases: string[]
  kind: string
}

export interface Meta {
  baseUrl: string
  user: { id: number; login: string; name: string; admin: boolean }
  projects: { id: number; identifier: string; name: string; parentId: number | null }[]
  /** projects the current user belongs to (absent on older backends) */
  myProjectIds?: number[]
  statuses: StatusRef[]
  trackers: Ref[]
  priorities: Ref[]
  queries: { id: number; name: string; isPublic: boolean; projectId: number | null }[]
  fields: FieldMeta[]
}

export interface ProjectOptions {
  members: { id: number; name: string; group: boolean }[]
  versions: { id: number; name: string; status: string; dueDate?: string | null }[]
  categories: Ref[]
  customFields: Ref[]
}

export interface SavedView {
  name: string
  expr?: string
  tab?: 'board' | 'list' | 'wbs'
  sort?: string
  columns?: string[]
}

export interface SettingsView {
  baseUrl: string
  apiKeySet: boolean
  insecure: boolean
  kanbanStatusIds: number[]
  /** status id -> stage key */
  kanbanStages?: Record<string, StageKey>
  completedStatusIds?: number[]
  /** projects copied into the local index (each includes its subprojects) */
  syncRoots?: number[]
  closedPolicy?: ClosedPolicy
}

export type ClosedPolicy = 'all' | 'recent_year' | 'none'

export interface SyncStatus {
  syncRoots: number[]
  closedPolicy: ClosedPolicy
  issues: number
  journalsPending?: number
  syncedAt: string | null
  roots: {
    rootId: number
    issues: number
    lastSyncedAt: string | null
    lastError: string | null
    consecutiveFailures: number
  }[]
  progress: {
    running: boolean
    phase: 'issues' | 'journals' | null
    done: number
    total: number
    finishedAt: string | null
    error: string | null
  }
}
