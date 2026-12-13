import type { Deck, DeckLine, Swap } from '../types'
import { CATEGORY_ORDER, categorize, sortLines, type GroupMode, type SortMode } from './cardStats.ts'
import { isCut, OTHER_TAGS, tagGroups, UNTAGGED, visibleTags } from './tags.ts'

export const LANDS = 'Lands'

export interface SwapPair {
  swap: Swap
  out: DeckLine
  replacement: DeckLine
}

export interface SwapGroup {
  name: string
  cuts: DeckLine[]
  considering: DeckLine[]
  // Copies in the deck in this group, today and once every pair is swapped.
  now: number
  after: number
}

export function jobsOf(line: DeckLine, hiddenTags: readonly string[] = []): string[] {
  const isLand = line.card?.type_line?.split(' // ')[0].includes('Land')
  if (!isLand) return tagGroups(line, hiddenTags)
  return [...visibleTags(line).filter((t) => !hiddenTags.includes(t)), LANDS]
}

/** The cards to cut and the ones being considered, by card type or under each job they do. */
export function planSwaps(
  deck: Pick<Deck, 'main' | 'side' | 'swaps' | 'commander'>,
  groupMode: GroupMode,
  sortMode: SortMode,
  hiddenTags: readonly string[],
) {
  const cuts = deck.main.filter(isCut)
  const pairs: SwapPair[] = []
  for (const swap of deck.swaps) {
    if (swap.status === 'rejected') continue
    const out = cuts.find((l) => l.name === swap.out)
    const replacement = [...deck.side, ...deck.main].find((l) => l.name === swap.in)
    if (out && replacement) pairs.push({ swap, out, replacement })
  }

  const groupsOf = (line: DeckLine): string[] =>
    groupMode === 'type' ? [categorize(line.card)] : jobsOf(line, hiddenTags)
  const inGroup = (name: string) => (line: DeckLine) => groupsOf(line).includes(name)
  const names = new Set([...cuts, ...deck.side].flatMap(groupsOf))
  const groups: SwapGroup[] = [...names].map((name) => {
    const now = deck.main
      .filter((l) => l.name !== deck.commander && inGroup(name)(l))
      .reduce((sum, l) => sum + l.qty, 0)
    const gained = pairs.filter((p) => inGroup(name)(p.replacement)).length
    const lost = pairs.filter((p) => inGroup(name)(p.out)).length
    return {
      name,
      cuts: sortLines(cuts.filter(inGroup(name)), sortMode),
      considering: sortLines(deck.side.filter(inGroup(name)), sortMode),
      now,
      after: now + gained - lost,
    }
  })
  const order: string[] = groupMode === 'type' ? [...CATEGORY_ORDER, 'Other'] : [LANDS, OTHER_TAGS, UNTAGGED]
  groups.sort((a, b) => order.indexOf(a.name) - order.indexOf(b.name) || a.name.localeCompare(b.name))

  return { cuts, pairs, groups, rejected: deck.swaps.filter((s) => s.status === 'rejected') }
}
