import { useState } from 'react'
import type { Availability, Deck, DeckAvailability, DeckLine, Swap, SwapAction } from '../types'
import { swapRows, type SwapRow } from '../lib/swaps'
import { usePersistedChoice } from '../lib/usePersistedChoice'
import AvailabilityIcon from './AvailabilityIcon'
import ReplacementPicker from './ReplacementPicker'

type OnAction = (action: SwapAction) => Promise<boolean>

interface Props {
  deck: Deck
  availability: DeckAvailability | null
  onAction: OnAction
  onDiscuss: (draft: string) => void
}

export default function SwapsPanel({ deck, availability, onAction, onDiscuss }: Props) {
  const [view, setView] = usePersistedChoice('deckforge.swaps', ['open', 'closed'] as const, 'open')
  const { rows, unmatched, rejected } = swapRows(deck)
  const open = view === 'open'
  const matched = rows.filter((r) => r.swap).length

  return (
    <section className="swaps">
      <div className="swaps-header">
        <button className="link-button" onClick={() => setView(open ? 'closed' : 'open')} aria-expanded={open}>
          {open ? '▾' : '▸'} Swaps
        </button>
        <span className="swaps-summary">
          {rows.length === 0
            ? 'No cards marked to swap out'
            : `${rows.length} to cut · ${rows.length - matched} without a replacement`}
        </span>
      </div>
      {open && (
        <>
          {rows.length === 0 && (
            <p className="empty-hint">Tag a mainboard card “swap-out” to plan a replacement here.</p>
          )}
          <ul className="swap-list">
            {rows.map((row) => (
              <SwapItem
                key={`${row.out.name}|${row.swap?.in}`}
                row={row}
                deckName={deck.name}
                candidates={unmatched}
                availability={availability}
                onAction={onAction}
                onDiscuss={onDiscuss}
              />
            ))}
          </ul>
          {rejected.length > 0 && <RejectedList swaps={rejected} onAction={onAction} />}
        </>
      )}
    </section>
  )
}

interface ItemProps {
  row: SwapRow
  deckName: string
  candidates: DeckLine[]
  availability: DeckAvailability | null
  onAction: OnAction
  onDiscuss: (draft: string) => void
}

function SwapItem({ row, deckName, candidates, availability, onAction, onDiscuss }: ItemProps) {
  const { out, swap, replacement } = row
  const [asking, setAsking] = useState<'reject' | 'make' | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const pair = { out: out.name, in: swap?.in ?? null }

  const act = async (action: SwapAction) => {
    setBusy(true)
    if (await onAction(action)) setAsking(null)
    setBusy(false)
  }

  const source: Availability | undefined =
    (swap?.in && (availability?.side[swap.in] ?? availability?.main[swap.in])) || undefined
  const price = replacement?.card?.price_usd

  return (
    <li className="swap-row">
      <div className="swap-cards">
        <CardName name={out.name} line={out} />
        <span className="swap-arrow" aria-label="replaced by">
          →
        </span>
        {swap?.in ? (
          <span className="swap-in">
            <AvailabilityIcon availability={source} />
            <CardName name={swap.in} line={replacement} />
            <span className="swap-source">
              {[source?.detail, price && `$${price}`].filter(Boolean).join(' · ')}
            </span>
          </span>
        ) : (
          <ReplacementPicker
            deckName={deckName}
            label={`Replacement for ${out.name}`}
            candidates={candidates}
            availability={availability?.side}
            onPick={(name) => act({ action: 'propose', out: out.name, in: name })}
          />
        )}
      </div>
      {swap?.reason && <p className="swap-reason">{swap.reason}</p>}

      {asking === null && (
        <div className="swap-actions">
          {swap?.status === 'kept' && <span className="swap-kept">✓ Kept</span>}
          {swap?.status === 'proposed' && (
            <button disabled={busy} onClick={() => act({ action: 'keep', ...pair })}>
              Keep
            </button>
          )}
          <button disabled={busy} onClick={() => setAsking('reject')}>
            {swap ? 'Reject' : "Don't cut"}
          </button>
          <button
            onClick={() =>
              onDiscuss(swap ? `About swapping ${out.name} for ${swap.in}: ` : `About cutting ${out.name}: `)
            }
          >
            Discuss
          </button>
          {swap && (
            <button disabled={busy} onClick={() => setAsking('make')}>
              Make swap…
            </button>
          )}
        </div>
      )}
      {asking === 'reject' && (
        <form
          className="swap-actions"
          onSubmit={(e) => {
            e.preventDefault()
            act({ action: 'reject', ...pair, reason })
          }}
        >
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Why? (optional)"
            aria-label="Reason"
            autoFocus
          />
          <button type="submit" disabled={busy}>
            {swap ? 'Reject' : 'Keep in deck'}
          </button>
          <button type="button" onClick={() => setAsking(null)}>
            Cancel
          </button>
        </form>
      )}
      {asking === 'make' && (
        <div className="swap-actions">
          <span>This changes your deck: {out.name} moves to the sideboard.</span>
          <button disabled={busy} onClick={() => act({ action: 'make', ...pair })}>
            Make swap
          </button>
          <button onClick={() => setAsking(null)}>Cancel</button>
        </div>
      )}
    </li>
  )
}

function CardName({ name, line }: { name: string; line: DeckLine | null }) {
  const image = line?.card?.image_url
  return (
    <span className="swap-card" tabIndex={image ? 0 : undefined}>
      {name}
      {image && <img src={image} alt="" loading="lazy" />}
    </span>
  )
}

function RejectedList({ swaps, onAction }: { swaps: Swap[]; onAction: OnAction }) {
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
              data-tip="Let this be suggested again"
            >
              Undo
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}
