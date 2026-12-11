import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card } from '../types.ts'
import { isRoom } from './cardStats.ts'

test('rooms are told apart by their type', () => {
  const card = (type_line: string | null) => ({ type_line }) as Card
  assert.ok(isRoom(card('Enchantment — Room // Enchantment — Room')))
  assert.ok(!isRoom(card('Instant // Instant')))
  assert.ok(!isRoom(card(null)))
})
