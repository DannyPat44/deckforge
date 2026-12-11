import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card, DeckLine, Swap } from '../types.ts'
import { jobsOf, planSwaps, visibleTags } from './swaps.ts'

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
const plan = (main: DeckLine[], side: DeckLine[], swaps: Swap[] = []) => planSwaps({ main, side, swaps })
const group = (p: ReturnType<typeof plan>, job: string) => p.groups.find((g) => g.job === job)!

test('a card is listed under every job it does', () => {
  const p = plan([line('A', 'draw', 'outlet', 'swap-out')], [line('X', 'outlet')])
  assert.deepEqual(p.groups.map((g) => g.job), ['draw', 'outlet'])
  assert.equal(group(p, 'draw').cuts[0].name, 'A')
  assert.equal(group(p, 'outlet').cuts[0].name, 'A')
  assert.equal(group(p, 'outlet').considering[0].name, 'X')
  assert.equal(p.cuts.length, 1, 'but counted once')
})

test('swap tags are not jobs, and lands are grouped with lands', () => {
  assert.deepEqual(jobsOf(line('A', 'swap-out', 'swap-in')), ['No job tag'])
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

test('jobs with cuts come first; lands and untagged cards last', () => {
  const p = plan(
    [line('A', 'tutor', 'swap-out')],
    [line('U'), land('L', 1), line('D', 'draw'), line('X', 'amplifier')],
  )
  assert.deepEqual(p.groups.map((g) => g.job), ['tutor', 'amplifier', 'draw', 'Lands', 'No job tag'])
})

test('rejected swaps do not pair', () => {
  const p = plan([line('A', 'swap-out')], [line('X')], [swap('A', 'X', 'rejected')])
  assert.equal(p.pairs.length, 0)
  assert.equal(p.rejected.length, 1)
})

test('swap status is hidden from the visible tags', () => {
  assert.deepEqual(visibleTags(line('A', 'ramp', 'swap-out')), ['ramp'])
})
