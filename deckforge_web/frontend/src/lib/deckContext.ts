export type ContextBlock =
  | { kind: 'heading'; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; ordered: boolean; start: number; items: string[] }

const SUMMARY_MAX = 140
const SENTENCE_END = /[.!?](?=\s)/
const ORDERED_ITEM = /^(\d+)[.)]\s+(.*)$/
const BULLET_ITEM = /^[-*]\s+(.*)$/

// "WINCONS:" or "SEPHIROTH (both faces, checked on Scryfall):" -- all caps
// before any parenthetical, ending in a colon.
function isHeading(line: string): boolean {
  if (!line.endsWith(':')) return false
  const label = line.replace(/\(.*\)/, '').replace(/:$/, '').trim()
  return /[A-Z]{3}/.test(label) && label === label.toUpperCase()
}

/** One-line summary for the deck list: the first sentence of the first non-empty line, clamped. */
export function summarizeContext(text: string, max = SUMMARY_MAX): string {
  const line = text.split('\n').find((l) => l.trim())?.trim() ?? ''
  const end = line.search(SENTENCE_END)
  const sentence = end === -1 ? line : line.slice(0, end + 1)
  return sentence.length > max ? `${sentence.slice(0, max - 1).trimEnd()}…` : sentence
}

/** Splits free-form deck context into headings, lists and paragraphs for display. */
export function parseContext(text: string): ContextBlock[] {
  const blocks: ContextBlock[] = []
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (!line) {
      blocks.push({ kind: 'paragraph', text: '' })
      continue
    }
    const ordered = ORDERED_ITEM.exec(line)
    const bullet = ordered ? null : BULLET_ITEM.exec(line)
    const item = ordered?.[2] ?? bullet?.[1]
    const last = blocks[blocks.length - 1]
    if (item !== undefined) {
      const isOrdered = ordered !== null
      if (last?.kind === 'list' && last.ordered === isOrdered) last.items.push(item)
      else blocks.push({ kind: 'list', ordered: isOrdered, start: Number(ordered?.[1] ?? 1), items: [item] })
    } else if (isHeading(line)) {
      blocks.push({ kind: 'heading', text: line })
    } else if (last?.kind === 'paragraph' && last.text) {
      last.text += `\n${line}`
    } else {
      blocks.push({ kind: 'paragraph', text: line })
    }
  }
  return blocks.filter((b) => b.kind !== 'paragraph' || b.text)
}
