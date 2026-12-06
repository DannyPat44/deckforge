import { useState } from 'react'
import type { DeckLine, Card } from '../types'
import CardDetailPanel from './CardDetailPanel'
import ManaCost from './ManaCost'

interface Props {
  line: DeckLine
  moveLabel: string
  isCommander?: boolean
  onSetCommander?: () => void
  onQtyChange: (qty: number) => void
  onRemove: () => void
  onMove: () => void
  onTagsChange: (tags: string[]) => void
  onHover: (card: Card | null) => void
}

export default function CardRowEditable({
  line,
  moveLabel,
  isCommander,
  onSetCommander,
  onQtyChange,
  onRemove,
  onMove,
  onTagsChange,
  onHover,
}: Props) {
  const [showDetail, setShowDetail] = useState(false)
  const [editingTags, setEditingTags] = useState(false)
  const [tagInput, setTagInput] = useState((line.tags ?? []).join(', '))

  const commitTags = () => {
    const tags = tagInput
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean)
    onTagsChange(tags)
    setEditingTags(false)
  }

  const tags = line.tags ?? []

  const startEditingTags = () => {
    setTagInput(tags.join(', '))
    setEditingTags(true)
  }

  const removeTag = (tag: string) => {
    onTagsChange(tags.filter((t) => t !== tag))
  }

  const price = line.card?.price_usd ? `$${line.card.price_usd}` : ''

  return (
    <div
      className="card-row-compact"
      onMouseEnter={() => onHover(line.card)}
      onMouseLeave={() => onHover(null)}
    >
      <div className="row-qty">
        <button onClick={() => onQtyChange(Math.max(0, line.qty - 1))} aria-label="Decrease">
          −
        </button>
        <span>{line.qty}</span>
        <button onClick={() => onQtyChange(line.qty + 1)} aria-label="Increase">
          +
        </button>
      </div>

      <button className="row-name" onClick={() => setShowDetail(true)} title={line.name}>
        {line.name}
      </button>

      <ManaCost cost={line.card?.mana_cost} className="row-mana" />

      <span className="row-price">{price}</span>

      {editingTags ? (
        <input
          className="row-tags-input"
          autoFocus
          value={tagInput}
          onChange={(e) => setTagInput(e.target.value)}
          onBlur={commitTags}
          onKeyDown={(e) => e.key === 'Enter' && commitTags()}
          placeholder="tags, comma, separated"
        />
      ) : (
        <div className="row-tags">
          {tags.map((tag) => (
            <span className="row-tag" key={tag}>
              {tag}
              <button
                className="row-tag-remove"
                onClick={() => removeTag(tag)}
                title={`Remove tag "${tag}"`}
                aria-label={`Remove tag ${tag}`}
              >
                ×
              </button>
            </span>
          ))}
          <button
            className="row-tags-edit"
            onClick={startEditingTags}
            title="Edit tags"
            aria-label="Edit tags"
          >
            {tags.length > 0 ? '+' : '+ tag'}
          </button>
        </div>
      )}

      {onSetCommander && (
        <button
          className={`card-commander-toggle ${isCommander ? 'active' : ''}`}
          onClick={onSetCommander}
          title={isCommander ? 'Unset as commander' : 'Set as commander'}
          aria-label={isCommander ? 'Unset as commander' : 'Set as commander'}
        >
          ♛
        </button>
      )}

      <button className="card-move" onClick={onMove} title={moveLabel} aria-label={moveLabel}>
        ⇄
      </button>

      <button className="card-remove" onClick={onRemove} title="Remove card" aria-label="Remove card">
        🗑
      </button>

      {showDetail && line.card && (
        <CardDetailPanel card={line.card} onClose={() => setShowDetail(false)} />
      )}
    </div>
  )
}
