import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card, DeckLine, Swap } from '../types.ts'
import { groupByTag, type GroupMode, type SortMode } from './cardStats.ts'
import { jobsOf, planSwaps } from './swaps.ts'
import { visibleTags } from './tags.ts'

const line = (name: string, ...tags: string[]): DeckLine => ({ name, qty: 1, tags, card: null })
const land = (name: string, qty: number, ...tags: string[]): DeckLine => ({
  ...line(name, ...tags),
  qty,
  card: { type_line: 'Basic Land' } as Card,
})
const swap = (out: string, into: string | null, status: Swap['status'] = 'proposed'): Swap => ({
  out,
  in: into,
  reason: '',
  status,
})
const plan = (
  main: DeckLine[],
  side: DeckLine[],
  swaps: Swap[] = [],
  groupMode: GroupMode = 'tag',
  sortMode: SortMode = 'name',
  hiddenTags: string[] = [],
) => planSwaps({ main, side, swaps, commander: 'Boss' }, groupMode, sortMode, hiddenTags)
const group = (p: ReturnType<typeof plan>, job: string) => p.groups.find((g) => g.name === job)!

test('a card is listed under every job it does', () => {
  const p = plan([line('A', 'draw', 'outlet', 'swap-out')], [line('X', 'outlet')])
  assert.deepEqual(p.groups.map((g) => g.name), ['draw', 'outlet'])
  assert.equal(group(p, 'draw').cuts[0].name, 'A')
  assert.equal(group(p, 'outlet').cuts[0].name, 'A')
  assert.equal(group(p, 'outlet').considering[0].name, 'X')
  assert.equal(p.cuts.length, 1, 'but counted once')
})

test('swap tags are not jobs, and lands are grouped with lands', () => {
  assert.deepEqual(jobsOf(line('A', 'swap-out', 'swap-in')), ['Untagged'])
  assert.deepEqual(jobsOf(land('High Market', 1, 'outlet')), ['outlet', 'Lands'])
})

test('a card that only has a land on the back is not a land', () => {
  const mdfc = { ...line('M', 'removal'), card: { type_line: 'Instant // Land' } as Card }
  assert.deepEqual(jobsOf(mdfc), ['removal'])
})

test('counts show the effect of the pairs, not of unmatched cuts', () => {
  const p = plan(
    [line('A', 'removal', 'swap-out'), line('B', 'removal', 'swap-out'), line('C', 'removal')],
    [line('X', 'outlet'), line('Y', 'removal')],
    [swap('A', 'X')],
  )
  assert.deepEqual([group(p, 'removal').now, group(p, 'removal').after], [3, 2])
  assert.deepEqual([group(p, 'outlet').now, group(p, 'outlet').after], [0, 1])
})

test('a basic land already in the mainboard can be the replacement', () => {
  const p = plan([line('A', 'ramp', 'swap-out'), land('Swamp', 10)], [land('High Market', 1)], [
    swap('A', 'Swamp'),
  ])
  assert.equal(p.pairs[0].replacement.name, 'Swamp')
  assert.deepEqual([group(p, 'Lands').now, group(p, 'Lands').after], [10, 11])
})

test('jobs are alphabetical, with lands and untagged cards last', () => {
  const p = plan(
    [line('A', 'tutor', 'swap-out')],
    [line('U'), land('L', 1), line('D', 'draw'), line('X', 'amplifier')],
  )
  assert.deepEqual(p.groups.map((g) => g.name), ['amplifier', 'draw', 'tutor', 'Lands', 'Untagged'])
})

test('rejected swaps do not pair', () => {
  const p = plan([line('A', 'swap-out')], [line('X')], [swap('A', 'X', 'rejected')])
  assert.equal(p.pairs.length, 0)
  assert.equal(p.rejected.length, 1)
})

test('swap status is hidden from the visible tags', () => {
  assert.deepEqual(visibleTags(line('A', 'ramp', 'swap-out')), ['ramp'])
})

const typed = (name: string, type_line: string, cmc: number, ...tags: string[]): DeckLine => ({
  ...line(name, ...tags),
  card: { type_line, cmc } as Card,
})

test('grouping by type uses the deck order and leaves out the commander', () => {
  const p = plan(
    [typed('Boss', 'Creature', 3), typed('A', 'Instant', 1, 'removal', 'swap-out'), typed('B', 'Creature', 2)],
    [typed('X', 'Creature', 1, 'outlet', 'payoff'), land('L', 1)],
    [swap('A', 'X')],
    'type',
  )
  assert.deepEqual(p.groups.map((g) => [g.name, g.now, g.after]), [
    ['Creature', 1, 2],
    ['Instant', 1, 0],
    ['Land', 0, 0],
  ])
})

test('cards follow the chosen sort', () => {
  const side = [typed('A', 'Creature', 5), typed('B', 'Creature', 1)]
  const names = (sort: SortMode) => plan([], side, [], 'type', sort).groups[0].considering.map((l) => l.name)
  assert.deepEqual(names('name'), ['A', 'B'])
  assert.deepEqual(names('cmc'), ['B', 'A'])
})

test('hidden tags lose their group, but no card is lost', () => {
  const main = [line('A', 'ramp'), line('B', 'draw', 'ramp', 'swap-out'), line('C')]
  const groups = groupByTag(main, 'name', ['ramp']).map(([tag, lines]) => [tag, lines.map((l) => l.name)])
  assert.deepEqual(groups, [['draw', ['B']], ['Other tags', ['A']], ['Untagged', ['C']]])

  const p = plan(main, [line('X', 'ramp'), land('L', 1, 'ramp')], [], 'tag', 'name', ['ramp'])
  assert.deepEqual(p.groups.map((g) => g.name), ['draw', 'Lands', 'Other tags'])
})
