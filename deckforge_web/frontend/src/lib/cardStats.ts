import type { Card, DeckLine } from '../types'
import { OTHER_TAGS, tagGroups, UNTAGGED } from './tags.ts'

// The order the type groups are shown in.
export const CATEGORY_ORDER = [
  'Planeswalker',
  'Battle',
  'Creature',
  'Instant',
  'Sorcery',
  'Artifact',
  'Enchantment',
  'Land',
] as const

export type Category = 'Commander' | (typeof CATEGORY_ORDER)[number] | 'Other'

// Artifact and enchantment lands are played as lands, so Land is checked before
// those two; CATEGORY_ORDER still lists the Lands group last.
const MATCH_ORDER = [
  'Planeswalker',
  'Battle',
  'Creature',
  'Instant',
  'Sorcery',
  'Land',
  'Artifact',
  'Enchantment',
] as const satisfies readonly Category[]

export function categorize(card: Card | null | undefined): Category {
  // The front or main half, not an Adventure, a prepared spell or the back.
  const mainType = card?.type_line?.split(' // ')[0] ?? ''
  for (const cat of MATCH_ORDER) {
    if (mainType.includes(cat)) return cat
  }
  return 'Other'
}

export const SORT_MODES = ['name', 'cmc', 'type', 'price'] as const
export type SortMode = (typeof SORT_MODES)[number]

export function sortLines(lines: DeckLine[], mode: SortMode): DeckLine[] {
  const sorted = [...lines]
  sorted.sort((a, b) => {
    const byName = a.name.localeCompare(b.name)
    if (mode === 'cmc') return (a.card?.cmc ?? 0) - (b.card?.cmc ?? 0) || byName
    if (mode === 'price') {
      const pa = parseFloat(a.card?.price_usd ?? '') || 0
      const pb = parseFloat(b.card?.price_usd ?? '') || 0
      return pa - pb || byName
    }
    if (mode === 'type') {
      return (a.card?.type_line ?? '').localeCompare(b.card?.type_line ?? '') || byName
    }
    return byName
  })
  return sorted
}

export function groupByCategory(
  lines: DeckLine[],
  sortMode: SortMode = 'name',
  commanderName?: string | null,
): [Category, DeckLine[]][] {
  const commanderLines: DeckLine[] = []
  const rest: DeckLine[] = []
  for (const line of lines) {
    if (commanderName && line.name === commanderName) commanderLines.push(line)
    else rest.push(line)
  }

  const groups = new Map<Category, DeckLine[]>()
  for (const line of rest) {
    const cat = categorize(line.card)
    if (!groups.has(cat)) groups.set(cat, [])
    groups.get(cat)!.push(line)
  }

  const result: [Category, DeckLine[]][] = []
  if (commanderLines.length > 0) result.push(['Commander', sortLines(commanderLines, sortMode)])
  const order: Category[] = [...CATEGORY_ORDER, 'Other']
  for (const cat of order) {
    if (groups.has(cat)) result.push([cat, sortLines(groups.get(cat)!, sortMode)])
  }
  return result
}

export const GROUP_MODES = ['type', 'tag'] as const
export type GroupMode = (typeof GROUP_MODES)[number]

/**
 * Groups by tag rather than card type. A card with multiple tags appears in
 * each of its tag groups (so e.g. a card tagged "removal, wincon" shows up
 * whether you're reviewing removal or wincons) — untagged cards land in a
 * single "Untagged" bucket.
 */
export function groupByTag(
  lines: DeckLine[],
  sortMode: SortMode,
  hiddenTags: readonly string[],
): [string, DeckLine[]][] {
  const groups = new Map<string, DeckLine[]>()
  for (const line of lines) {
    for (const tag of tagGroups(line, hiddenTags)) {
      if (!groups.has(tag)) groups.set(tag, [])
      groups.get(tag)!.push(line)
    }
  }
  const last = [OTHER_TAGS, UNTAGGED]
  const tagNames = [...groups.keys()].sort(
    (a, b) => last.indexOf(a) - last.indexOf(b) || a.localeCompare(b),
  )
  return tagNames.map((tag) => [tag, sortLines(groups.get(tag)!, sortMode)])
}

/** A heading in the tag view: a deck's tag group, or null for tags in no group. */
export interface TagSection {
  group: string | null
  count: number
  tags: [string, DeckLine[]][]
}

/**
 * Files groupByTag's output under the deck's tag groups, in the order the
 * groups and their tags are listed. Tags in no group come last, unheaded.
 * A card under several tags of one group counts once toward its total.
 */
export function sectionByTagGroup(
  byTag: [string, DeckLine[]][],
  tagGroups: Readonly<Record<string, readonly string[]>>,
): TagSection[] {
  const lookup = new Map(byTag)
  const filed = new Set<string>()
  const section = (group: string | null, tags: [string, DeckLine[]][]): TagSection => {
    const cards = new Map(tags.flatMap(([, lines]) => lines.map((l) => [l.name, l.qty] as const)))
    return { group, count: [...cards.values()].reduce((a, b) => a + b, 0), tags }
  }
  const sections: TagSection[] = []
  for (const [group, tags] of Object.entries(tagGroups)) {
    const present = tags.filter((t) => lookup.has(t)).map((t): [string, DeckLine[]] => [t, lookup.get(t)!])
    present.forEach(([t]) => filed.add(t))
    if (present.length > 0) sections.push(section(group, present))
  }
  const rest = byTag.filter(([t]) => !filed.has(t))
  if (rest.length > 0) sections.push(section(null, rest))
  return sections
}

export interface TagCostSection {
  group: string | null
  average: number | null
  tags: [string, number][]
}

/** Average cost by tag, filed under the deck's tag groups like the tag view; ungrouped tags come last, cheapest first. */
export function costByTagGroup(
  byTag: Readonly<Record<string, number>>,
  byGroup: Readonly<Record<string, number>>,
  tagGroups: Readonly<Record<string, readonly string[]>>,
): TagCostSection[] {
  const filed = new Set<string>()
  const sections: TagCostSection[] = []
  for (const [group, tags] of Object.entries(tagGroups)) {
    const present = tags.filter((t) => t in byTag).map((t): [string, number] => [t, byTag[t]])
    present.forEach(([t]) => filed.add(t))
    if (present.length > 0) sections.push({ group, average: byGroup[group] ?? null, tags: present })
  }
  const rest = Object.entries(byTag)
    .filter(([t]) => !filed.has(t))
    .sort((a, b) => a[1] - b[1])
  if (rest.length > 0) sections.push({ group: null, average: null, tags: rest })
  return sections
}

export interface ColorBucket {
  label: string
  color: string
  count: number
}

export const COLOR_META: Record<string, { label: string; color: string }> = {
  W: { label: 'White', color: '#f8f6d8' },
  U: { label: 'Blue', color: '#0e68ab' },
  B: { label: 'Black', color: '#3a3a3a' },
  R: { label: 'Red', color: '#d3202a' },
  G: { label: 'Green', color: '#00733e' },
}

export function colorBreakdown(lines: DeckLine[]): ColorBucket[] {
  const counts: Record<string, number> = { W: 0, U: 0, B: 0, R: 0, G: 0, Colorless: 0, Multicolor: 0 }
  for (const line of lines) {
    if (!line.card) continue
    const identity = line.card.color_identity ?? []
    if (identity.length === 0) counts.Colorless += line.qty
    else if (identity.length > 1) counts.Multicolor += line.qty
    else counts[identity[0]] = (counts[identity[0]] ?? 0) + line.qty
  }
  const buckets: ColorBucket[] = Object.entries(COLOR_META).map(([key, meta]) => ({
    label: meta.label,
    color: meta.color,
    count: counts[key] ?? 0,
  }))
  buckets.push({ label: 'Colorless', color: '#a6a6a6', count: counts.Colorless })
  buckets.push({ label: 'Multicolor', color: '#d4af37', count: counts.Multicolor })
  return buckets.filter((b) => b.count > 0)
}

/** Rooms are printed as two halves that are read with the card on its side. */
export function isRoom(card: Card): boolean {
  return /\bRoom\b/.test(card.type_line ?? '')
}
