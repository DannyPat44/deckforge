import type { DeckLine } from '../types'

export const SWAP_OUT = 'swap-out'
export const UNTAGGED = 'Untagged'

/** A card's tags apart from its swap status, which the ✂ button shows instead. */
export function visibleTags(line: DeckLine): string[] {
  return (line.tags ?? []).filter((t) => t !== SWAP_OUT && t !== 'swap-in')
}

export function isCut(line: DeckLine): boolean {
  return line.tags?.includes(SWAP_OUT) ?? false
}
