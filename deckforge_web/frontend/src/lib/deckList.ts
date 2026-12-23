import type { DeckSummary } from '../types.ts'

export type DeckSort = 'recent' | 'name'

export const COLORS = ['W', 'U', 'B', 'R', 'G'] as const

const COMMANDER_DECK_SIZE = 100
const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

export type BracketFilter = 'any' | 'none' | number

export interface DeckFilter {
  query?: string
  colors?: string[]
  bracket?: BracketFilter
  stillBuilding?: boolean
}

export function filterDecks(
  decks: DeckSummary[],
  { query = '', colors = [], bracket = 'any', stillBuilding = false }: DeckFilter,
): DeckSummary[] {
  const q = query.trim().toLowerCase()
  return decks.filter(
    (d) =>
      (!q || [d.name, ...d.commanders].some((text) => text.toLowerCase().includes(q))) &&
      colors.every((c) => d.color_identity.includes(c)) &&
      (bracket === 'any' || d.bracket === (bracket === 'none' ? null : bracket)) &&
      (!stillBuilding || isStillBuilding(d)),
  )
}

/** Short of a full commander deck, or not yet sleeved up in paper. */
export function isStillBuilding(deck: DeckSummary): boolean {
  return isWrongSize(deck) || !deck.assembled
}

function isWrongSize(deck: DeckSummary): boolean {
  return deck.commanders.length > 0 && deck.main_count !== COMMANDER_DECK_SIZE
}

export function bracketsInUse(decks: DeckSummary[]): number[] {
  return [...new Set(decks.flatMap((d) => (d.bracket === null ? [] : [d.bracket])))].sort((a, b) => a - b)
}

export function sortDecks(decks: DeckSummary[], sort: DeckSort): DeckSummary[] {
  const byName = (a: DeckSummary, b: DeckSummary) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
  if (sort === 'name') return [...decks].sort(byName)
  const time = (d: DeckSummary) => (d.updated_at ? Date.parse(d.updated_at) : -Infinity)
  return [...decks].sort((a, b) => time(b) - time(a) || byName(a, b))
}

/** What a deck is waiting on, in the order worth dealing with it. */
export function deckFlags(deck: DeckSummary): string[] {
  const flags: string[] = []
  if (deck.open_swaps) flags.push(`${deck.open_swaps} swap${deck.open_swaps === 1 ? '' : 's'} to review`)
  if (deck.context_issues.length) flags.push('Context needs update')
  if (isWrongSize(deck)) flags.push(`${deck.main_count} / ${COMMANDER_DECK_SIZE} cards`)
  if (!deck.assembled) flags.push('Not built in paper')
  return flags
}

export function editedAgo(iso: string | null, now = new Date()): string | null {
  if (!iso) return null
  const then = new Date(iso)
  const elapsed = now.getTime() - then.getTime()
  if (elapsed < MINUTE) return 'just now'
  if (elapsed < HOUR) return plural(Math.floor(elapsed / MINUTE), 'minute')
  if (elapsed < DAY) return plural(Math.floor(elapsed / HOUR), 'hour')
  if (elapsed < 2 * DAY) return 'yesterday'
  if (elapsed < 30 * DAY) return plural(Math.floor(elapsed / DAY), 'day')
  return then.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
}

function plural(n: number, unit: string): string {
  return `${n} ${unit}${n === 1 ? '' : 's'} ago`
}
