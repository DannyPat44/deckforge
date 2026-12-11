import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, getDeck, saveDeck } from '../api/client'
import type { Deck, DeckLine } from '../types'

const AUTOSAVE_MS = 500

interface SaveChanges {
  theme?: string
  assembled?: boolean
  allow_invalid_context?: boolean
}

const cards = (lines: DeckLine[]) => lines.map(({ name, qty, tags }) => ({ name, qty, tags }))

/**
 * A deck being edited: shows edits at once, autosaves them, and never
 * overwrites a newer copy saved by another tab or by Claude.
 *
 * Server calls run one at a time, so each save starts from the revision the
 * one before it produced.
 */
export function useDeck(name: string) {
  const [deck, setDeck] = useState<Deck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const latest = useRef<Deck | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const queue = useRef<Promise<unknown>>(Promise.resolve())

  const show = useCallback((next: Deck) => {
    latest.current = next
    setDeck(next)
  }, [])

  const enqueue = useCallback(<T>(task: () => Promise<T>): Promise<T> => {
    const result = queue.current.then(task)
    queue.current = result.catch(() => {})
    return result
  }, [])

  const cancelAutosave = useCallback(() => {
    window.clearTimeout(timer.current)
    timer.current = undefined
  }, [])

  const save = useCallback(
    (changes: SaveChanges = {}): Promise<void> => {
      cancelAutosave()
      return enqueue(async () => {
        const sent = latest.current
        if (!sent) return
        try {
          const saved = await saveDeck(name, {
            main: cards(sent.main),
            side: cards(sent.side),
            theme: sent.theme,
            commander: sent.commander,
            revision: sent.revision,
            ...changes,
          })
          const { theme, assembled, context_issues, revision } = saved
          show({ ...(latest.current ?? sent), theme, assembled, context_issues, revision })
        } catch (e) {
          if (e instanceof ApiError && e.status === 409) {
            const newer = await getDeck(name)
            cancelAutosave()
            show(newer)
            throw new ApiError(
              409,
              "This deck was changed somewhere else, so your last edit wasn't saved. You're now seeing the newest version.",
            )
          }
          throw e
        }
      })
    },
    [name, cancelAutosave, enqueue, show],
  )

  const autosave = useCallback(() => {
    save().catch((e: Error) => setNotice(e.message))
  }, [save])

  const update = (mutate: (d: Deck) => Deck) => {
    if (!latest.current) return
    show(mutate(latest.current))
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(autosave, AUTOSAVE_MS)
  }

  /** Saves any pending edit, then shows the deck the request returns. */
  const replaceWith = useCallback(
    async (request: () => Promise<Deck>): Promise<void> => {
      if (timer.current !== undefined) await save()
      await enqueue(async () => {
        const next = await request()
        cancelAutosave()
        show(next)
      })
    },
    [save, enqueue, cancelAutosave, show],
  )

  useEffect(() => {
    let cancelled = false
    getDeck(name)
      .then((d) => !cancelled && show(d))
      .catch((e) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [name, show])

  useEffect(() => {
    const catchUp = () => {
      if (timer.current !== undefined || !latest.current) return
      enqueue(async () => {
        const newer = await getDeck(name)
        if (timer.current === undefined && newer.revision !== latest.current?.revision) show(newer)
      }).catch(() => {})
    }
    window.addEventListener('focus', catchUp)
    return () => window.removeEventListener('focus', catchUp)
  }, [name, enqueue, show])

  useEffect(
    () => () => {
      if (timer.current !== undefined) save().catch(() => {})
    },
    [save],
  )

  return { deck, error, notice, setNotice, update, save, replaceWith }
}
