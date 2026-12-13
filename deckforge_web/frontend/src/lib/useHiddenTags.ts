import { useState } from 'react'

function load(key: string): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? '[]')
    return Array.isArray(saved) ? saved.filter((t) => typeof t === 'string') : []
  } catch {
    return []
  }
}

/** The tags a deck's lists leave out when grouped by tag, remembered in localStorage. */
export function useHiddenTags(deckName: string): [string[], (tags: string[]) => void] {
  const key = `deckforge.hiddenTags.${deckName}`
  const [hidden, setHidden] = useState(() => load(key))
  const save = (tags: string[]) => {
    localStorage.setItem(key, JSON.stringify(tags))
    setHidden(tags)
  }
  return [hidden, save]
}
