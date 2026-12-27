import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card, DeckLine } from '../types.ts'
import { categorize, costByTagGroup, isRoom, sectionByTagGroup } from './cardStats.ts'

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

const line = (name: string, qty = 1): DeckLine => ({ name, qty })

test('tags are filed under their groups in the order the groups list them', () => {
  const [angel, tithe, ring] = [line('Restoration Angel'), line('Smothering Tithe'), line('Sol Ring', 2)]
  const byTag: [string, DeckLine[]][] = [
    ['blink', [angel]],
    ['card-draw', [angel]],
    ['ramp', [tithe, ring]],
    ['removal', [angel]],
    ['Untagged', [line('Plains')]],
  ]
  const sections = sectionByTagGroup(byTag, { payoff: ['removal', 'card-draw'], amplifier: ['blink'] })
  assert.deepEqual(
    sections.map((s) => [s.group, s.count, s.tags.map(([tag]) => tag)]),
    [
      ['payoff', 1, ['removal', 'card-draw']],
      ['amplifier', 1, ['blink']],
      [null, 4, ['ramp', 'Untagged']],
    ],
  )
})

test('a deck without tag groups keeps one flat list of tags', () => {
  const byTag: [string, DeckLine[]][] = [['ramp', [line('Sol Ring')]]]
  assert.deepEqual(sectionByTagGroup(byTag, {}), [{ group: null, count: 1, tags: byTag }])
})

test('average cost by tag follows the tag groups, with ungrouped tags cheapest first', () => {
  const byTag = { blink: 3.4, ramp: 2.1, removal: 2.9, protection: 1.8, tutor: 1 }
  const sections = costByTagGroup(byTag, { amplifier: 3.4, generator: 2.1 }, {
    generator: ['ramp', 'tokens'],
    amplifier: ['blink'],
  })
  assert.deepEqual(sections, [
    { group: 'generator', average: 2.1, tags: [['ramp', 2.1]] },
    { group: 'amplifier', average: 3.4, tags: [['blink', 3.4]] },
    { group: null, average: null, tags: [['tutor', 1], ['protection', 1.8], ['removal', 2.9]] },
  ])
})
