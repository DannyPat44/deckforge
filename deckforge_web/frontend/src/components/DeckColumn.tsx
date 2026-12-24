import type { Availability, BoardName, Card, DeckLine } from '../types'
import { groupByCategory, groupByTag, type GroupMode, type SortMode } from '../lib/cardStats'
import CardRowEditable from './CardRowEditable'
import CardSearchBar from './CardSearchBar'

interface Props {
  title: string
  board: BoardName
  lines: DeckLine[]
  availability?: Record<string, Availability>
  sortMode: SortMode
  groupMode: GroupMode
  hiddenTags: readonly string[]
  commander?: string | null
  onAdd: (board: BoardName, card: Card) => void
  onQtyChange: (board: BoardName, name: string, qty: number) => void
  onRemove: (board: BoardName, name: string) => void
  onMove: (board: BoardName, name: string) => void
  onTagsChange: (board: BoardName, name: string, tags: string[]) => void
  onSetCommander?: (name: string) => void
  onHoverCard: (card: Card | null) => void
}

export default function DeckColumn({
  title,
  board,
  lines,
  availability,
  sortMode,
  groupMode,
  hiddenTags,
  commander,
  onAdd,
  onQtyChange,
  onRemove,
  onMove,
  onTagsChange,
  onSetCommander,
  onHoverCard,
}: Props) {
  const total = lines.reduce((sum, l) => sum + l.qty, 0)
  const groups =
    groupMode === 'tag' ? groupByTag(lines, sortMode, hiddenTags, commander) : groupByCategory(lines, sortMode, commander)
  const moveLabel = board === 'main' ? 'Move to Considering' : 'Move to Mainboard'

  return (
    <div className={`deck-column deck-column-${board}`}>
      <div className="deck-column-header">
        <h3>
          {title} <span className="deck-column-count">({total})</span>
        </h3>
      </div>
      <CardSearchBar onAdd={(card) => onAdd(board, card)} />
      <div className="deck-column-rows">
        {lines.length === 0 && <p className="empty-hint">No cards yet — search above to add some.</p>}
        {groups.map(([group, groupLines]) => (
          <div className="card-group" key={group}>
            <div className="card-group-header">
              {group} <span className="card-group-count">({groupLines.reduce((s, l) => s + l.qty, 0)})</span>
            </div>
            {groupLines.map((line) => (
              <CardRowEditable
                key={line.name}
                line={line}
                availability={availability?.[line.name]}
                moveLabel={moveLabel}
                isCommander={board === 'main' && line.name === commander}
                onSetCommander={
                  board === 'main' && onSetCommander ? () => onSetCommander(line.name) : undefined
                }
                onQtyChange={(qty) => onQtyChange(board, line.name, qty)}
                onRemove={() => onRemove(board, line.name)}
                onMove={() => onMove(board, line.name)}
                onTagsChange={(tags) => onTagsChange(board, line.name, tags)}
                onHover={onHoverCard}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
