import { useEffect, useRef, useState } from 'react'
import type { Availability, BoardName, Card, Deck, DeckAvailability, DeckLine, Swap, SwapAction } from '../types'
import type { GroupMode, SortMode } from '../lib/cardStats'
import { planSwaps, type SwapGroup } from '../lib/swaps'
import { OTHER_TAGS, UNTAGGED } from '../lib/tags'
import AvailabilityIcon from './AvailabilityIcon'
import CardSearchBar from './CardSearchBar'
import ConsideringDetail from './ConsideringDetail'
import CopyNameButton from './CopyNameButton'
import ManaCost from './ManaCost'

export interface Selection {
  board: BoardName
  name: string
}

interface Props {
  deck: Deck
  groupMode: GroupMode
  sortMode: SortMode
  hiddenTags: readonly string[]
  open: boolean
  scrollOnOpen: boolean
  onHide: () => void
  availability: DeckAvailability | null
  onAction: (action: SwapAction) => Promise<boolean>
  onAdd: (card: Card) => void
  onMoveToDeck: (name: string) => void
  onRemove: (name: string) => void
  onUncut: (name: string) => void
  onTagsChange: (name: string, tags: string[]) => void
  onHoverCard: (card: Card | null, replacement?: Card | null) => void
}

export default function ConsideringPanel({
  deck,
  groupMode,
  sortMode,
  hiddenTags,
  open,
  scrollOnOpen,
  onHide,
  availability,
  onAction,
  onAdd,
  onMoveToDeck,
  onRemove,
  onUncut,
  onTagsChange,
  onHoverCard,
}: Props) {
  const [selected, setSelected] = useState<Selection | null>(null)
  // The cut whose current replacement is being changed.
  const [repairing, setRepairing] = useState<string | null>(null)
  const header = useRef<HTMLElement>(null)

  useEffect(() => {
    if (open && scrollOnOpen) header.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [open, scrollOnOpen])

  const { cuts, pairs, groups, rejected } = planSwaps(deck, groupMode, sortMode, hiddenTags)

  const pairOf = ({ board, name }: Selection) =>
    pairs.find((p) => (board === 'main' ? p.out.name : p.replacement.name) === name)
  const pair = selected && pairOf(selected)
  const picking =
    selected?.board === 'main' && (!pair || repairing === selected.name) ? selected.name : null

  const select = (next: Selection | null) => {
    setSelected(next)
    setRepairing(null)
  }

  const propose = async (out: string, into: string) => {
    if (await onAction({ action: 'propose', out, in: into })) select({ board: 'main', name: out })
  }

  const handleClick = (clicked: Selection) => {
    onHoverCard(null)
    if (selected?.board === clicked.board && selected.name === clicked.name) return select(null)
    const free = !pairOf(clicked)
    if (clicked.board === 'side' && picking && free) return propose(picking, clicked.name)
    if (clicked.board === 'main' && selected?.board === 'side' && !pair && free) {
      return propose(clicked.name, selected.name)
    }
    select(clicked)
  }

  const rowClass = (row: Selection) => {
    if (selected?.board === row.board && selected.name === row.name) return 'selected'
    const partner = row.board === 'main' ? pair?.out.name : pair?.replacement.name
    return partner === row.name ? 'partner' : ''
  }

  const total = deck.side.reduce((sum, l) => sum + l.qty, 0)
  const list = (board: BoardName, lines: DeckLine[]) =>
    lines.map((line) => {
      const row = { board, name: line.name }
      const match = board === 'main' ? pairOf(row) : undefined
      const partner = match && `→ ${shortName(match.replacement)}`
      return (
        <CardChoice
          key={line.name}
          line={line}
          className={rowClass(row)}
          partner={partner}
          replacement={match?.replacement.card}
          onUnpair={
            match &&
            (() => {
              select(null)
              onAction({ action: 'forget', out: match.out.name, in: match.swap.in })
            })
          }
          sortMode={sortMode}
          source={board === 'side' ? availability?.side[line.name] : undefined}
          onClick={() => handleClick(row)}
          removeLabel={board === 'main' ? "Don't cut" : 'Stop considering'}
          onRemove={() => {
            select(null)
            if (board === 'main') onUncut(line.name)
            else onRemove(line.name)
          }}
          onHover={onHoverCard}
        />
      )
    })

  return (
    <div className="considering-slot" inert={!open}>
      <section className={`considering ${picking ? 'picking' : ''}`}>
        <header className="considering-header" ref={header}>
          <h3>
            Considering <span className="deck-column-count">({total})</span>
          </h3>
          <span className="considering-summary">
            {cuts.length} {cuts.length === 1 ? 'cut' : 'cuts'}
            {cuts.length > pairs.length && ` · ${cuts.length - pairs.length} without a replacement`}
          </span>
          <button className="link-button considering-hide" onClick={onHide} aria-expanded>
            ‹ Hide
          </button>
          <CardSearchBar onAdd={onAdd} placeholder="Add a card to consider…" />
        </header>

        <div className="considering-list">
          {groups.length === 0 && (
            <p className="empty-hint">Search for cards to consider, or use ✂ on a card in your deck to cut it.</p>
          )}
          {groups.map((group) => (
            <section className="job-group" key={group.name}>
              <div className="job-header">
                <h4>{group.name}</h4>
                <GroupCount group={group} />
              </div>
              <div className="job-column">
                <span className="job-column-title">Cutting</span>
                {list('main', group.cuts)}
              </div>
              <div className="job-column">
                <span className="job-column-title">Considering</span>
                {list('side', group.considering)}
              </div>
            </section>
          ))}
          {rejected.length > 0 && <RejectedList swaps={rejected} onAction={onAction} />}
        </div>

        {selected && (
          <ConsideringDetail
            key={`${selected.board}|${selected.name}|${pair?.swap.in}`}
            deck={deck}
            selected={selected}
            pair={pair ?? null}
            picking={picking !== null}
            availability={availability}
            onAction={onAction}
            onPropose={propose}
            onChangePair={(out) => {
              setSelected({ board: 'main', name: out })
              setRepairing(out)
            }}
            onMoveToDeck={onMoveToDeck}
            onTagsChange={onTagsChange}
            onClose={() => select(null)}
          />
        )}
      </section>
    </div>
  )
}

const shortName = (line: DeckLine) => line.name.split(' // ')[0]

function GroupCount({ group }: { group: SwapGroup }) {
  if (group.name === UNTAGGED || group.name === OTHER_TAGS) return null
  return (
    <span className="job-count">
      {group.now} in deck
      {group.after !== group.now && (
        <>
          {' '}
          → <strong>{group.after}</strong> after swaps
        </>
      )}
    </span>
  )
}

interface ChoiceProps {
  line: DeckLine
  className: string
  partner?: string
  replacement?: Card | null
  sortMode: SortMode
  source?: Availability
  removeLabel: string
  onClick: () => void
  onUnpair?: () => void
  onRemove: () => void
  onHover: Props['onHoverCard']
}

function CardChoice({
  line,
  className,
  partner,
  replacement,
  sortMode,
  source,
  removeLabel,
  onClick,
  onUnpair,
  onRemove,
  onHover,
}: ChoiceProps) {
  return (
    <div className={`card-choice ${className}`}>
      {source && <AvailabilityIcon availability={source} />}
      <button
        className="card-choice-pick"
        aria-pressed={className === 'selected'}
        onClick={onClick}
        onMouseEnter={() => onHover(line.card, replacement)}
        onMouseLeave={() => onHover(null)}
      >
        <span className="card-choice-name">
          {line.qty > 1 && `${line.qty}× `}
          {shortName(line)}
        </span>
      </button>
      <CopyNameButton name={line.name} />
      {partner && <span className="card-choice-partner">{partner}</span>}
      {onUnpair && (
        <button
          className="card-choice-unpair"
          onClick={onUnpair}
          data-tip="Unpair"
          aria-label={`Unpair: ${line.name} ${partner}`}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M7 4.5 8.5 3a2.8 2.8 0 0 1 4 4L11 8.5M9 11.5 7.5 13a2.8 2.8 0 0 1-4-4L5 7.5M2.5 2.5l11 11" />
          </svg>
        </button>
      )}
      {sortMode === 'cmc' && <ManaCost cost={line.card?.mana_cost} className="card-choice-value" />}
      {sortMode === 'price' && line.card?.price_usd && (
        <span className="card-choice-value">${line.card.price_usd}</span>
      )}
      <button
        className="card-choice-remove"
        onClick={onRemove}
        data-tip={removeLabel}
        aria-label={`${removeLabel}: ${line.name}`}
      >
        ×
      </button>
    </div>
  )
}

function RejectedList({ swaps, onAction }: { swaps: Swap[]; onAction: Props['onAction'] }) {
  return (
    <details className="swap-rejected">
      <summary>Rejected ({swaps.length})</summary>
      <ul>
        {swaps.map((s) => (
          <li key={`${s.out}|${s.in}`}>
            <span>
              {s.in ? `${s.out} → ${s.in}` : `Keeping ${s.out}`}
              {s.reason && `: ${s.reason}`}
            </span>
            <button
              className="link-button"
              onClick={() => onAction({ action: 'forget', out: s.out, in: s.in })}
              aria-label="Undo: let this be suggested again"
            >
              Undo
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}
