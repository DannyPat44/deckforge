import type { Card, DeckLine } from '../types'

// Priority order: first matching type in the type_line wins the group.
const CATEGORY_ORDER = [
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

export function categorize(card: Card | null | undefined): Category {
  const typeLine = card?.type_line ?? ''
  for (const cat of CATEGORY_ORDER) {
    if (typeLine.includes(cat)) return cat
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

const UNTAGGED = 'Untagged'

/**
 * Groups by tag rather than card type. A card with multiple tags appears in
 * each of its tag groups (so e.g. a card tagged "removal, wincon" shows up
 * whether you're reviewing removal or wincons) — untagged cards land in a
 * single "Untagged" bucket.
 */
export function groupByTag(lines: DeckLine[], sortMode: SortMode = 'name'): [string, DeckLine[]][] {
  const groups = new Map<string, DeckLine[]>()
  for (const line of lines) {
    const tags = line.tags && line.tags.length > 0 ? line.tags : [UNTAGGED]
    for (const tag of tags) {
      if (!groups.has(tag)) groups.set(tag, [])
      groups.get(tag)!.push(line)
    }
  }
  const tagNames = [...groups.keys()].filter((t) => t !== UNTAGGED).sort((a, b) => a.localeCompare(b))
  if (groups.has(UNTAGGED)) tagNames.push(UNTAGGED)
  return tagNames.map((tag) => [tag, sortLines(groups.get(tag)!, sortMode)])
}

export interface CurveBucket {
  label: string
  count: number
}

export function manaCurve(lines: DeckLine[]): CurveBucket[] {
  const buckets = [0, 1, 2, 3, 4, 5, 6, 7].map((n) => ({ label: n === 7 ? '7+' : String(n), count: 0 }))
  for (const line of lines) {
    if (!line.card || categorize(line.card) === 'Land') continue
    const cmc = line.card.cmc ?? 0
    const idx = Math.min(Math.max(Math.round(cmc), 0), 7)
    buckets[idx].count += line.qty
  }
  return buckets
}

export interface ColorBucket {
  label: string
  color: string
  count: number
}

const COLOR_META: Record<string, { label: string; color: string }> = {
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
