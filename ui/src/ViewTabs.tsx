import { useStrings } from './strings'

export type ViewTab = 'board' | 'list' | 'wbs'

/** 見え方の切り替え。初めての人にも分かるよう、名前と「何が見えるか」を並べたタブにする。 */
export default function ViewTabs({ value, onChange }: { value: ViewTab | null; onChange: (t: ViewTab) => void }) {
  const S = useStrings()
  const tabs: { key: ViewTab; icon: string; label: string; desc: string }[] = [
    { key: 'board', icon: '▦', label: S.tabBoard, desc: S.tabBoardDesc },
    { key: 'list', icon: '☰', label: S.tabList, desc: S.tabListDesc },
    { key: 'wbs', icon: '▤', label: S.tabWbs, desc: S.tabWbsDesc },
  ]
  return (
    <div
      role="tablist"
      aria-label={S.viewTabsLabel}
      style={{ display: 'flex', gap: 4, borderBottom: '1px solid var(--border)', margin: '0 0 12px', flexWrap: 'wrap' }}
    >
      {tabs.map((t) => {
        const on = value === t.key
        return (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={on}
            onClick={() => onChange(t.key)}
            style={{
              display: 'flex', alignItems: 'flex-start', gap: 8, textAlign: 'left',
              padding: '8px 14px 7px', marginBottom: -1, cursor: 'pointer',
              background: on ? 'var(--card)' : 'transparent',
              border: '1px solid', borderColor: on ? 'var(--border)' : 'transparent',
              borderBottom: on ? '3px solid var(--accent, #3b82f6)' : '3px solid transparent',
              borderRadius: '6px 6px 0 0', color: 'inherit', maxWidth: 300,
            }}
          >
            <span aria-hidden style={{ fontSize: 18, lineHeight: '20px', opacity: on ? 1 : 0.6 }}>{t.icon}</span>
            <span>
              <span style={{ display: 'block', fontSize: 14, fontWeight: on ? 700 : 500 }}>{t.label}</span>
              <span className="text-muted" style={{ display: 'block', fontSize: 11, lineHeight: 1.35 }}>{t.desc}</span>
            </span>
          </button>
        )
      })}
    </div>
  )
}
