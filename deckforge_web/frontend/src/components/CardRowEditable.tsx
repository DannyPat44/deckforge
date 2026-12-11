import { useState } from 'react'
import type { Availability, DeckLine, Card } from '../types'
import AvailabilityIcon from './AvailabilityIcon'
import CopyNameButton from './CopyNameButton'
import CardDetailPanel from './CardDetailPanel'
import { isCut, SWAP_OUT, visibleTags } from '../lib/swaps'
import ManaCost from './ManaCost'

interface Props {
  line: DeckLine
  availability?: Availability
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
  availability,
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
  const [tagInput, setTagInput] = useState('')

  const tags = visibleTags(line)
  const cut = isCut(line)
  const save = (next: string[], cutting = cut) => onTagsChange(cutting ? [...next, SWAP_OUT] : next)

  const commitTags = () => {
    const typed = tagInput
      .split(',')
      .map((t) => t.trim())
      .filter((t) => t && t !== SWAP_OUT)
    save(typed)
    setEditingTags(false)
  }

  const startEditingTags = () => {
    setTagInput(tags.join(', '))
    setEditingTags(true)
  }

  const removeTag = (tag: string) => {
    save(tags.filter((t) => t !== tag))
  }

  const toggleCut = () => save(tags, !cut)

  const price = line.card?.price_usd ? `$${line.card.price_usd}` : ''

  return (
    <div className={`card-row-compact ${cut ? 'cut' : ''}`}>
      <div className="row-qty">
        <button onClick={() => onQtyChange(Math.max(0, line.qty - 1))} aria-label="Decrease">
          −
        </button>
        <span>{line.qty}</span>
        <button onClick={() => onQtyChange(line.qty + 1)} aria-label="Increase">
          +
        </button>
      </div>

      <AvailabilityIcon availability={availability} />

      <div className="row-name-cell">
        <button
          className="row-name"
          onClick={() => {
            onHover(null)
            setShowDetail(true)
          }}
          onMouseEnter={() => onHover(line.card)}
          onMouseLeave={() => onHover(null)}
        >
          {line.name}
        </button>
        <CopyNameButton name={line.name} />
      </div>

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
            data-tip="Edit tags"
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
          data-tip={isCommander ? 'Unset as commander' : 'Set as commander'}
          aria-label={isCommander ? 'Unset as commander' : 'Set as commander'}
        >
          ♛
        </button>
      )}

      {!isCommander && (
        <button
          className={`card-cut ${cut ? 'active' : ''}`}
          onClick={toggleCut}
          aria-pressed={cut}
          data-tip={cut ? "Don't cut" : 'Mark to cut'}
          aria-label={cut ? "Don't cut" : 'Mark to cut'}
        >
          ✂
        </button>
      )}

      <button className="card-move" onClick={onMove} data-tip={moveLabel} aria-label={moveLabel}>
        ⇄
      </button>

      <button className="card-remove" onClick={onRemove} data-tip="Remove card" aria-label="Remove card">
        🗑
      </button>

      {showDetail && line.card && (
        <CardDetailPanel card={line.card} onClose={() => setShowDetail(false)} />
      )}
    </div>
  )
}
