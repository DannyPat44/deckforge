import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { DeckLine, Swap } from '../types.ts'
import { swapRows } from './swaps.ts'

const line = (name: string, ...tags: string[]): DeckLine => ({ name, qty: 1, tags, card: null })
const swap = (out: string, into: string | null, status: Swap['status'] = 'proposed'): Swap => ({
  out,
  in: into,
  reason: '',
  status,
})

test('pairs cuts with replacements, matched ones first', () => {
  const { rows, unmatched } = swapRows({
    main: [line('Stay', 'ramp'), line('A', 'swap-out'), line('B', 'swap-out')],
    side: [line('X', 'swap-in'), line('Y', 'swap-in'), line('Z')],
    swaps: [swap('B', 'X')],
  })
  assert.deepEqual(
    rows.map((r) => [r.out.name, r.replacement?.name]),
    [['B', 'X'], ['A', undefined]],
  )
  assert.deepEqual(unmatched.map((l) => l.name), ['Y'])
})

test('a basic land already in the mainboard can be the replacement', () => {
  const { rows } = swapRows({
    main: [line('A', 'swap-out'), line('Swamp')],
    side: [],
    swaps: [swap('A', 'Swamp')],
  })
  assert.equal(rows[0].replacement?.name, 'Swamp')
})

test('a rejected swap leaves the cut unmatched', () => {
  const { rows, rejected } = swapRows({
    main: [line('A', 'swap-out')],
    side: [line('X')],
    swaps: [swap('A', 'X', 'rejected')],
  })
  assert.equal(rows[0].swap, null)
  assert.equal(rejected.length, 1)
})
