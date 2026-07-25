import { useState } from 'react'
import type { DeckLine } from '../types'
import CardDetailPanel from './CardDetailPanel'

interface Props {
  line: DeckLine
  onQtyChange: (qty: number) => void
  onRemove: () => void
  onTagsChange: (tags: string[]) => void
}

export default function CardRowEditable({ line, onQtyChange, onRemove, onTagsChange }: Props) {
  const [showDetail, setShowDetail] = useState(false)
  const [tagInput, setTagInput] = useState((line.tags ?? []).join(', '))

  const commitTags = () => {
    const tags = tagInput
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean)
    onTagsChange(tags)
  }

  return (
    <div className="card-row">
      <button
        className="card-thumb"
        onClick={() => setShowDetail(true)}
        title={line.card?.name ?? line.name}
      >
        {line.card?.image_url ? (
          <img src={line.card.image_url} alt={line.name} />
        ) : (
          <div className="card-thumb-placeholder">{line.name[0]}</div>
        )}
      </button>

      <div className="card-info">
        <div className="card-name-line">
          <span className="card-name">{line.name}</span>
          <span className="card-mana">{line.card?.mana_cost}</span>
        </div>
        <div className="card-type">{line.card?.type_line ?? 'Unknown card'}</div>
        <input
          className="card-tags-input"
          value={tagInput}
          onChange={(e) => setTagInput(e.target.value)}
          onBlur={commitTags}
          placeholder="tags, comma, separated"
        />
      </div>

      <div className="card-qty">
        <button onClick={() => onQtyChange(Math.max(0, line.qty - 1))}>−</button>
        <span>{line.qty}</span>
        <button onClick={() => onQtyChange(line.qty + 1)}>+</button>
      </div>

      <button className="card-remove" onClick={onRemove} aria-label="Remove">
        ×
      </button>

      {showDetail && line.card && (
        <CardDetailPanel card={line.card} onClose={() => setShowDetail(false)} />
      )}
    </div>
  )
}
