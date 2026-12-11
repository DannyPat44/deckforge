import type { Deck, DeckLine, Swap } from '../types'

export const SWAP_OUT = 'swap-out'
export const LANDS = 'Lands'
export const NO_JOB = 'No job tag'
const NOT_JOBS = [SWAP_OUT, 'swap-in']

export interface SwapPair {
  swap: Swap
  out: DeckLine
  replacement: DeckLine
}

export interface JobGroup {
  job: string
  cuts: DeckLine[]
  considering: DeckLine[]
  // Copies in the deck with this job, today and once every pair is swapped.
  now: number
  after: number
}

/** A card's tags apart from its swap status, which the ✂ button shows instead. */
export function visibleTags(line: DeckLine): string[] {
  return (line.tags ?? []).filter((t) => !NOT_JOBS.includes(t))
}

export function jobsOf(line: DeckLine): string[] {
  const jobs = visibleTags(line)
  if (line.card?.type_line?.split(' // ')[0].includes('Land')) jobs.push(LANDS)
  return jobs.length > 0 ? jobs : [NO_JOB]
}

export function isCut(line: DeckLine): boolean {
  return line.tags?.includes(SWAP_OUT) ?? false
}

/** The cards to cut and the ones being considered, under each job they do. */
export function planSwaps(deck: Pick<Deck, 'main' | 'side' | 'swaps'>) {
  const cuts = deck.main.filter(isCut)
  const pairs: SwapPair[] = []
  for (const swap of deck.swaps) {
    if (swap.status === 'rejected') continue
    const out = cuts.find((l) => l.name === swap.out)
    const replacement = [...deck.side, ...deck.main].find((l) => l.name === swap.in)
    if (out && replacement) pairs.push({ swap, out, replacement })
  }

  const has = (job: string) => (line: DeckLine) => jobsOf(line).includes(job)
  const byName = (a: DeckLine, b: DeckLine) => a.name.localeCompare(b.name)
  const jobs = new Set([...cuts, ...deck.side].flatMap(jobsOf))
  const groups: JobGroup[] = [...jobs].map((job) => {
    const now = deck.main.filter(has(job)).reduce((sum, l) => sum + l.qty, 0)
    const gained = pairs.filter((p) => has(job)(p.replacement)).length
    const lost = pairs.filter((p) => has(job)(p.out)).length
    return {
      job,
      cuts: cuts.filter(has(job)).sort(byName),
      considering: deck.side.filter(has(job)).sort(byName),
      now,
      after: now + gained - lost,
    }
  })
  const rank = (g: JobGroup) =>
    g.job === NO_JOB ? 3 : g.job === LANDS ? 2 : g.cuts.length > 0 ? 0 : 1
  groups.sort((a, b) => rank(a) - rank(b) || a.job.localeCompare(b.job))

  return { cuts, pairs, groups, rejected: deck.swaps.filter((s) => s.status === 'rejected') }
}
