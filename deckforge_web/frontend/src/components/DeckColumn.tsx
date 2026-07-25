import type { BoardName, Card, DeckLine } from '../types'
import { groupByCategory } from '../lib/cardStats'
import CardRowEditable from './CardRowEditable'
import CardSearchBar from './CardSearchBar'

interface Props {
  title: string
  board: BoardName
  lines: DeckLine[]
  onAdd: (board: BoardName, card: Card) => void
  onQtyChange: (board: BoardName, name: string, qty: number) => void
  onRemove: (board: BoardName, name: string) => void
  onTagsChange: (board: BoardName, name: string, tags: string[]) => void
}

export default function DeckColumn({
  title,
  board,
  lines,
  onAdd,
  onQtyChange,
  onRemove,
  onTagsChange,
}: Props) {
  const total = lines.reduce((sum, l) => sum + l.qty, 0)
  const groups = groupByCategory(lines)

  return (
    <div className="deck-column">
      <div className="deck-column-header">
        <h3>
          {title} <span className="deck-column-count">({total})</span>
        </h3>
      </div>
      <CardSearchBar onAdd={(card) => onAdd(board, card)} />
      <div className="deck-column-rows">
        {lines.length === 0 && <p className="empty-hint">No cards yet — search above to add some.</p>}
        {groups.map(([category, groupLines]) => (
          <div className="card-group" key={category}>
            <div className="card-group-header">
              {category} <span className="card-group-count">({groupLines.reduce((s, l) => s + l.qty, 0)})</span>
            </div>
            {groupLines.map((line) => (
              <CardRowEditable
                key={line.name}
                line={line}
                onQtyChange={(qty) => onQtyChange(board, line.name, qty)}
                onRemove={() => onRemove(board, line.name)}
                onTagsChange={(tags) => onTagsChange(board, line.name, tags)}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
