import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card, DeckLine } from '../types.ts'
import { categorize, groupByTag, isRoom } from './cardStats.ts'

test('rooms are told apart by their type', () => {
  const card = (type_line: string | null) => ({ type_line }) as Card
  assert.ok(isRoom(card('Enchantment — Room // Enchantment — Room')))
  assert.ok(!isRoom(card('Instant // Instant')))
  assert.ok(!isRoom(card(null)))
})

test('a card goes under its main type, whatever its other half is', () => {
  const category = (type_line: string) => categorize({ type_line } as Card)
  assert.equal(category('Legendary Artifact — Equipment // Instant — Adventure'), 'Artifact')
  assert.equal(category('Creature — Vampire Warlock // Instant'), 'Creature')
  assert.equal(category('Land — Town // Instant — Adventure'), 'Land')
  assert.equal(category('Instant // Land'), 'Instant')
  assert.equal(category('Artifact Creature — Golem'), 'Creature')
})

test('artifact and enchantment lands go under Land', () => {
  const category = (type_line: string) => categorize({ type_line } as Card)
  assert.equal(category('Artifact Land'), 'Land')
  assert.equal(category('Enchantment Land — Urza’s Saga'), 'Land')
  assert.equal(category('Land Creature — Forest Dryad'), 'Creature')
})

test('grouping by tag leaves the commander out', () => {
  const line = (name: string, tags: string[]) => ({ name, qty: 1, tags, card: { type_line: 'Creature' } }) as DeckLine
  const lines = [line('Elesh Norn', []), line('Ephemerate', ['amplifier']), line('Plains', [])]
  const groups = groupByTag(lines, 'name', [], 'Elesh Norn')
  assert.deepEqual(
    groups.map(([tag, ls]) => [tag, ls.map((l) => l.name)]),
    [
      ['amplifier', ['Ephemerate']],
      ['Untagged', ['Plains']],
    ],
  )
})
