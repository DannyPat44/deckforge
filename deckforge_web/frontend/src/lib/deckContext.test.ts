import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseContext, summarizeContext } from './deckContext.ts'

test('summary is the first sentence of the first non-empty line', () => {
  const text = '\n\nMono-black Sephiroth aristocrats. Make bodies that die.\n\nWINCONS:\n1. x'
  assert.equal(summarizeContext(text), 'Mono-black Sephiroth aristocrats.')
})

test('summary keeps a line with a decimal point whole', () => {
  assert.equal(summarizeContext('Elves 2.5x faster'), 'Elves 2.5x faster')
})

test('summary clamps long text with an ellipsis', () => {
  const out = summarizeContext('a'.repeat(300), 50)
  assert.equal(out.length, 50)
  assert.ok(out.endsWith('…'))
})

test('summary of empty context is empty', () => {
  assert.equal(summarizeContext(' \n  \n'), '')
})

test('parse splits headings, ordered and bullet lists, and paragraphs', () => {
  const text = [
    'Intro line.',
    'More intro.',
    '',
    'WINCONS (all fed by drawing a lot):',
    '1. Crawler - drains',
    '2. Horde',
    '',
    'ROLE COUNTS:',
    '- Draw: 12',
    '- Counters: 8',
  ].join('\n')
  assert.deepEqual(parseContext(text), [
    { kind: 'paragraph', text: 'Intro line.\nMore intro.' },
    { kind: 'heading', text: 'WINCONS (all fed by drawing a lot):' },
    { kind: 'list', ordered: true, start: 1, items: ['Crawler - drains', 'Horde'] },
    { kind: 'heading', text: 'ROLE COUNTS:' },
    { kind: 'list', ordered: false, start: 1, items: ['Draw: 12', 'Counters: 8'] },
  ])
})

test('a sentence that merely ends in a colon is not a heading', () => {
  assert.deepEqual(parseContext('Plan is simple:'), [{ kind: 'paragraph', text: 'Plan is simple:' }])
})

test('a list directly after a paragraph still splits', () => {
  assert.deepEqual(parseContext('Notes\n- a\n- b'), [
    { kind: 'paragraph', text: 'Notes' },
    { kind: 'list', ordered: false, start: 1, items: ['a', 'b'] },
  ])
})

test('numbering continues when bullets interrupt an ordered list', () => {
  assert.deepEqual(parseContext('1. a\n- note\n2. b'), [
    { kind: 'list', ordered: true, start: 1, items: ['a'] },
    { kind: 'list', ordered: false, start: 1, items: ['note'] },
    { kind: 'list', ordered: true, start: 2, items: ['b'] },
  ])
})
