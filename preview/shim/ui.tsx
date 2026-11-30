// Preview replacements for the small part of @kirocrew/app-sdk/ui that
// redmine-board uses. They intentionally use plain CSS instead of Tailwind or
// host theme hooks, while keeping the same runtime props the app passes.
import React, { forwardRef, type ReactNode } from 'react'

type AnyProps = Record<string, unknown> & { children?: ReactNode; className?: string; style?: React.CSSProperties }

function cls(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

export function Btn({ primary, children, className, type, ...rest }: AnyProps & { primary?: boolean; type?: 'button' | 'submit' | 'reset' }) {
  return (
    <button type={type ?? 'button'} className={cls('rb-btn', primary && 'rb-btn-primary', className)} {...rest}>
      {children}
    </button>
  )
}

export function SendBtn(props: AnyProps) {
  return <Btn primary {...props} />
}

const BADGE_VARIANTS: Record<string, string> = {
  muted: 'rb-badge-muted',
  aim: 'rb-badge-aim',
  ok: 'rb-badge-ok',
  err: 'rb-badge-err',
  warn: 'rb-badge-warn',
}

export function Badge({ variant, children, className, ...rest }: AnyProps & { variant?: string }) {
  return (
    <span className={cls('rb-badge', BADGE_VARIANTS[variant ?? 'muted'] ?? BADGE_VARIANTS.muted, className)} {...rest}>
      {children}
    </span>
  )
}

export function SourceBadge(props: AnyProps) {
  return <Badge variant="muted" {...props} />
}

export function Card({ children, className, ...rest }: AnyProps) {
  return (
    <section className={cls('rb-card', className)} {...rest}>
      {children}
    </section>
  )
}

export function CardTitle({ children, className, ...rest }: AnyProps) {
  return (
    <h2 className={cls('rb-card-title', className)} {...rest}>
      {children}
    </h2>
  )
}

export function StatCard({ label, value, children }: AnyProps & { label?: ReactNode; value?: ReactNode }) {
  return (
    <Card>
      <div className="text-muted text-sm">{label}</div>
      <strong>{value}</strong>
      {children}
    </Card>
  )
}

export function Skeleton({ style }: AnyProps) {
  return <div className="rb-skeleton" style={style} />
}

export function ContentSkeleton() {
  return (
    <div>
      <Skeleton style={{ height: 18, width: '45%', marginBottom: 8 }} />
      <Skeleton style={{ height: 14, width: '90%', marginBottom: 6 }} />
      <Skeleton style={{ height: 14, width: '75%' }} />
    </div>
  )
}

export function EmptyState({ icon, title, subtitle, action }: AnyProps & { icon?: ReactNode; title?: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rb-empty">
      {icon ? <div className="rb-empty-icon" aria-hidden>{icon}</div> : null}
      <h2>{title}</h2>
      {subtitle ? <p>{subtitle}</p> : null}
      {action ? <div>{action}</div> : null}
    </div>
  )
}

export function ErrorNotice({ message, onDismiss }: { message?: ReactNode; onDismiss?: () => void }) {
  return (
    <div className="rb-error" role="alert">
      <span>{message}</span>
      {onDismiss ? (
        <button type="button" aria-label="dismiss" onClick={onDismiss}>✕</button>
      ) : null}
    </div>
  )
}

export const Input = forwardRef<HTMLInputElement, AnyProps>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={cls('rb-input', className)} {...rest} />
})

export const SearchInput = Input

export function PageHeader({ title, subtitle, actions }: { title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="rb-page-header">
      <div className="rb-page-titlebox">
        <h1>{title}</h1>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
      {actions ? <div className="rb-page-actions">{actions}</div> : null}
    </header>
  )
}

export function Toggle({ checked, onChange, label }: { checked?: boolean; onChange?: (v: boolean) => void; label?: ReactNode }) {
  return (
    <label className="rb-toggle">
      <input type="checkbox" checked={!!checked} onChange={(e) => onChange?.(e.target.checked)} />
      <span>{label}</span>
    </label>
  )
}

export function InfoTip({ text }: { text?: ReactNode }) {
  return <span className="rb-infotip" title={typeof text === 'string' ? text : undefined}>ⓘ</span>
}

export function SegmentedControl<T extends string>({
  segments,
  value,
  onChange,
  ariaLabel,
}: {
  segments: { key: T; label: ReactNode }[]
  value: T
  onChange: (v: T) => void
  ariaLabel?: string
}) {
  return (
    <div className="rb-segmented" role="radiogroup" aria-label={ariaLabel}>
      {segments.map((s) => (
        <button
          key={s.key}
          type="button"
          role="radio"
          aria-checked={value === s.key}
          className={value === s.key ? 'on' : ''}
          onClick={() => onChange(s.key)}
        >
          {s.label}
        </button>
      ))}
    </div>
  )
}
export type Segment = { key: string; label: ReactNode }

function safeLink(href: string): string | null {
  if (href.startsWith('#')) return href
  try {
    const u = new URL(href, window.location.href)
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : null
  } catch {
    return null
  }
}

const INLINE = /\[([^\]]+)\]\(([^)\s]+)\)|`([^`]+)`|\*\*([^*]+)\*\*|@([^@]+)@|\*([^*\s][^*]*)\*/g

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  let n = 0
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0
    if (at > last) out.push(text.slice(last, at))
    const key = `${keyBase}-${n++}`
    if (m[1] !== undefined) {
      const href = safeLink(m[2] ?? '')
      out.push(href ? (
        <a key={key} href={href} target={href.startsWith('#') ? undefined : '_blank'} rel="noopener noreferrer">{m[1]}</a>
      ) : m[1])
    } else if (m[3] !== undefined || m[5] !== undefined) {
      out.push(<code key={key}>{m[3] ?? m[5]}</code>)
    } else {
      out.push(<strong key={key}>{m[4] ?? m[6]}</strong>)
    }
    last = at + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function paragraph(lines: string[], key: string) {
  return (
    <p key={key}>
      {lines.flatMap((line, i) => [
        ...inline(line, `${key}-${i}`),
        ...(i < lines.length - 1 ? [<br key={`${key}-br-${i}`} />] : []),
      ])}
    </p>
  )
}

function markdownBlocks(src: string): ReactNode[] {
  const lines = src.replace(/\r\n/g, '\n').split('\n')
  const out: ReactNode[] = []
  let i = 0
  let n = 0
  const special = (line: string) =>
    !line.trim() || line.startsWith('```') || /^(#{1,4})\s+/.test(line) || /^h[1-4]\.\s+/.test(line) ||
    /^\s*[-*]\s+/.test(line) || /^\s*\d+\.\s+/.test(line)
  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) {
      i++
      continue
    }
    const key = `b${n++}`
    if (line.startsWith('```')) {
      const body: string[] = []
      i++
      while (i < lines.length && !lines[i].startsWith('```')) body.push(lines[i++])
      i++
      out.push(<pre key={key}><code>{body.join('\n')}</code></pre>)
      continue
    }
    const hm = line.match(/^(#{1,4})\s+(.*)$/) || line.match(/^h([1-4])\.\s+(.*)$/)
    if (hm) {
      const level = hm[1].startsWith('#') ? hm[1].length : Number(hm[1])
      const Tag = (`h${Math.min(4, level)}`) as 'h1' | 'h2' | 'h3' | 'h4'
      out.push(<Tag key={key}>{inline(hm[2], key)}</Tag>)
      i++
      continue
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, ''))
      out.push(<ul key={key}>{items.map((x, j) => <li key={j}>{inline(x, `${key}-${j}`)}</li>)}</ul>)
      continue
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*\d+\.\s+/, ''))
      out.push(<ol key={key}>{items.map((x, j) => <li key={j}>{inline(x, `${key}-${j}`)}</li>)}</ol>)
      continue
    }
    const body: string[] = []
    while (i < lines.length && !special(lines[i])) body.push(lines[i++])
    out.push(paragraph(body, key))
  }
  return out
}

export function MarkdownRenderer({ content }: { content?: string }) {
  return <div className="rb-markdown">{markdownBlocks(content ?? '')}</div>
}

export function Clickable({ children, onClick, className, style }: AnyProps & { onClick?: () => void }) {
  return (
    <span role="button" tabIndex={0} className={className} style={style} onClick={onClick}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onClick?.()}>
      {children}
    </span>
  )
}

export function Modal({ children, title, onClose }: AnyProps & { title?: ReactNode; onClose?: () => void }) {
  return (
    <div className="rb-modal-backdrop" role="dialog" onClick={onClose}>
      <div className="rb-modal" onClick={(e) => e.stopPropagation()}>
        <div className="rb-modal-head"><strong>{title}</strong><Btn onClick={onClose}>✕</Btn></div>
        {children}
      </div>
    </div>
  )
}

export function Select(props: AnyProps) {
  const { className, children, ...rest } = props
  return <select className={cls('rb-input', className)} {...rest}>{children}</select>
}

export function SettingsSection({ children, title }: AnyProps & { title?: ReactNode }) {
  return <section className="rb-settings-section">{title ? <h2>{title}</h2> : null}{children}</section>
}
export const SettingsCard = Card
export const SettingsInput = Input
export const SettingsToggle = Toggle
export const SettingsSelect = Select

export const guideCaution = ''
export default MarkdownRenderer
