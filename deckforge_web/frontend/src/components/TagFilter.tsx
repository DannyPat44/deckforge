import { useEffect, useRef } from 'react'
import type { Deck } from '../types'
import { visibleTags } from '../lib/tags'

interface Props {
  deck: Deck
  shown: boolean
  hidden: string[]
  onChange: (hidden: string[]) => void
}

/** Chooses which tags get their own group. */
export default function TagFilter({ deck, shown, hidden, onChange }: Props) {
  const menu = useRef<HTMLDetailsElement>(null)

  useEffect(() => {
    const close = (e: Event) => {
      const dismissed = e instanceof KeyboardEvent ? e.key === 'Escape' : !menu.current?.contains(e.target as Node)
      if (dismissed) menu.current?.removeAttribute('open')
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', close)
    }
  }, [])

  const counts = new Map<string, number>()
  for (const line of deck.side) for (const tag of visibleTags(line)) counts.set(tag, 0)
  for (const line of deck.main) {
    for (const tag of visibleTags(line)) counts.set(tag, (counts.get(tag) ?? 0) + line.qty)
  }
  const tags = [...counts.keys()].sort((a, b) => a.localeCompare(b))
  if (tags.length === 0) return null
  const picked = tags.filter((t) => !hidden.includes(t))

  return (
    <details className={`tag-filter ${shown ? '' : 'away'}`} ref={menu}>
      <summary>Tags: {picked.length === tags.length ? 'All' : `${picked.length} of ${tags.length}`}</summary>
      <div className="tag-filter-menu">
        <div className="tag-filter-actions">
          <button className="link-button" onClick={() => onChange([])}>
            Show all
          </button>
          <button className="link-button" onClick={() => onChange(tags)}>
            Hide all
          </button>
        </div>
        {tags.map((tag) => (
          <label key={tag}>
            <input
              type="checkbox"
              checked={!hidden.includes(tag)}
              onChange={(e) =>
                onChange(e.target.checked ? hidden.filter((t) => t !== tag) : [...hidden, tag])
              }
            />
            {tag} <span className="tag-filter-count">{counts.get(tag)}</span>
          </label>
        ))}
      </div>
    </details>
  )
}
