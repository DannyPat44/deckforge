import type { Deck, DeckLine, Swap } from '../types'

export interface SwapRow {
  out: DeckLine
  swap: Swap | null
  replacement: DeckLine | null
}

const tagged = (lines: DeckLine[], tag: string) => lines.filter((l) => l.tags?.includes(tag))

/** The swap-out cards with their replacements, and the swap-in cards that have no match yet. */
export function swapRows(deck: Pick<Deck, 'main' | 'side' | 'swaps'>) {
  const live = deck.swaps.filter((s) => s.status !== 'rejected')
  const rows: SwapRow[] = tagged(deck.main, 'swap-out').map((out) => {
    const swap = live.find((s) => s.out === out.name) ?? null
    const replacement =
      (swap && [...deck.side, ...deck.main].find((l) => l.name === swap.in)) ?? null
    return { out, swap, replacement }
  })
  rows.sort((a, b) => Number(!a.swap) - Number(!b.swap))
  const used = new Set(live.map((s) => s.in))
  return {
    rows,
    unmatched: tagged(deck.side, 'swap-in').filter((l) => !used.has(l.name)),
    rejected: deck.swaps.filter((s) => s.status === 'rejected'),
  }
}
