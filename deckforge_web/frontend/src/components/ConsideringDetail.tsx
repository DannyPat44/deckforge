import { useState } from 'react'
import type { Deck, DeckAvailability, SwapAction } from '../types'
import { SWAP_OUT, type SwapPair } from '../lib/swaps'
import type { Selection } from './ConsideringPanel'
import CardDetailPanel from './CardDetailPanel'
import ReplacementPicker from './ReplacementPicker'

interface Props {
  deck: Deck
  selected: Selection
  pair: SwapPair | null
  picking: boolean
  availability: DeckAvailability | null
  onAction: (action: SwapAction) => Promise<boolean>
  onDiscuss: (draft: string) => void
  onPropose: (out: string, into: string) => void
  onChangePair: (out: string) => void
  onMoveToDeck: (name: string) => void
  onRemove: (name: string) => void
  onTagsChange: (name: string, tags: string[]) => void
  onClose: () => void
}

/** What you can do with the selected card, or with the pair it belongs to. */
export default function ConsideringDetail({
  deck,
  selected,
  pair,
  picking,
  availability,
  onAction,
  onDiscuss,
  onPropose,
  onChangePair,
  onMoveToDeck,
  onRemove,
  onTagsChange,
  onClose,
}: Props) {
  const [asking, setAsking] = useState<'reject' | 'make' | 'tags' | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [viewing, setViewing] = useState(false)
  const line = deck[selected.board].find((l) => l.name === selected.name)
  if (!line) return null

  const cutting = selected.board === 'main'
  const tags = line.tags ?? []

  const act = async (action: SwapAction) => {
    setBusy(true)
    const worked = await onAction(action)
    setBusy(false)
    if (!worked) return
    setAsking(null)
    if (action.action === 'reject' || action.action === 'make') onClose()
  }

  const ask = (what: 'reject' | 'make' | 'tags') => {
    setText(what === 'tags' ? tags.join(', ') : '')
    setAsking(what)
  }

  const card = pair ? pair.replacement : cutting ? null : line
  const source = card && (availability?.side[card.name] ?? availability?.main[card.name])
  const facts = [source?.detail, card?.card?.price_usd && `$${card.card.price_usd}`].filter(Boolean)

  const title = pair && !picking ? `${pair.out.name} → ${pair.replacement.name}` : line.name

  return (
    <footer className="considering-detail">
      <div className="considering-detail-title">
        <button className="link-button" onClick={() => setViewing(true)} disabled={!line.card}>
          {title}
        </button>
        {pair?.swap.status === 'kept' && <span className="swap-kept">✓ Kept</span>}
        <button className="considering-close" onClick={onClose} aria-label="Close">
          ×
        </button>
      </div>
      {facts.length > 0 && !picking && <p className="swap-source">{facts.join(' · ')}</p>}
      {pair?.swap.reason && !picking && <p>{pair.swap.reason}</p>}

      {picking && (
        <>
          <p>Click a card you're considering to replace it, or search.</p>
          <ReplacementPicker
            deckName={deck.name}
            label={`Replacement for ${line.name}`}
            onPick={(name) => onPropose(line.name, name)}
          />
        </>
      )}
      {!cutting && !pair && <p>Click a cut to pair it with this card.</p>}

      {asking === null && (
        <div className="swap-actions">
          {pair && !picking && (
            <>
              {pair.swap.status === 'proposed' && (
                <button
                  disabled={busy}
                  onClick={() => act({ action: 'keep', out: pair.out.name, in: pair.swap.in })}
                >
                  Keep
                </button>
              )}
              <button onClick={() => ask('reject')}>Reject</button>
              <button onClick={() => onChangePair(pair.out.name)}>Change</button>
              <button onClick={() => ask('make')}>Make swap…</button>
            </>
          )}
          {cutting && (!pair || picking) && <button onClick={() => ask('reject')}>Don't cut</button>}
          {!cutting && !pair && (
            <>
              <button onClick={() => onMoveToDeck(line.name)}>Add to deck</button>
              <button onClick={() => ask('tags')}>Edit tags</button>
              <button onClick={() => onRemove(line.name)}>Remove</button>
            </>
          )}
          <button
            onClick={() =>
              onDiscuss(
                pair
                  ? `About swapping ${pair.out.name} for ${pair.replacement.name}: `
                  : `About ${cutting ? 'cutting' : 'adding'} ${line.name}: `,
              )
            }
          >
            Discuss
          </button>
        </div>
      )}
      {asking === 'reject' && (
        <form
          className="swap-actions"
          onSubmit={(e) => {
            e.preventDefault()
            const into = pair && !picking ? pair.swap.in : null
            act({ action: 'reject', out: pair?.out.name ?? line.name, in: into, reason: text })
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Why? (optional)"
            aria-label="Reason"
            autoFocus
          />
          <button type="submit" disabled={busy}>
            {pair && !picking ? 'Reject' : 'Keep in deck'}
          </button>
          <button type="button" onClick={() => setAsking(null)}>
            Cancel
          </button>
        </form>
      )}
      {asking === 'tags' && (
        <form
          className="swap-actions"
          onSubmit={(e) => {
            e.preventDefault()
            const next = text.split(',').map((t) => t.trim()).filter((t) => t && t !== SWAP_OUT)
            onTagsChange(line.name, next)
            setAsking(null)
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="tags, comma, separated"
            aria-label="Tags"
            autoFocus
          />
          <button type="submit">Save</button>
          <button type="button" onClick={() => setAsking(null)}>
            Cancel
          </button>
        </form>
      )}
      {asking === 'make' && pair && (
        <div className="swap-actions">
          <span>This changes your deck: {pair.out.name} moves to Considering.</span>
          <button
            disabled={busy}
            onClick={() => act({ action: 'make', out: pair.out.name, in: pair.swap.in })}
          >
            Make swap
          </button>
          <button onClick={() => setAsking(null)}>Cancel</button>
        </div>
      )}
      {viewing && line.card && <CardDetailPanel card={line.card} onClose={() => setViewing(false)} />}
    </footer>
  )
}
