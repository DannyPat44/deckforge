import type { DeckLine } from '../types'

export const SWAP_OUT = 'swap-out'
export const UNTAGGED = 'Untagged'
export const OTHER_TAGS = 'Other tags'

/** A card's tags apart from its swap status, which the ✂ button shows instead. */
export function visibleTags(line: DeckLine): string[] {
  return (line.tags ?? []).filter((t) => t !== SWAP_OUT && t !== 'swap-in')
}

/** The tag groups a card is listed under. One whose tags are all hidden still has a place. */
export function tagGroups(line: DeckLine, hidden: readonly string[]): string[] {
  const tags = visibleTags(line)
  const shown = tags.filter((t) => !hidden.includes(t))
  if (shown.length > 0) return shown
  return [tags.length > 0 ? OTHER_TAGS : UNTAGGED]
}

export function isCut(line: DeckLine): boolean {
  return line.tags?.includes(SWAP_OUT) ?? false
}
