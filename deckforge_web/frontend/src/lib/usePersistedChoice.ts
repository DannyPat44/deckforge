import { useState } from 'react'

/** A useState for one of a fixed set of string options, remembered in localStorage across reloads. */
export function usePersistedChoice<T extends string>(
  storageKey: string,
  options: readonly T[],
  fallback: T,
): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    const stored = localStorage.getItem(storageKey)
    return options.includes(stored as T) ? (stored as T) : fallback
  })

  const setAndStore = (next: T) => {
    localStorage.setItem(storageKey, next)
    setValue(next)
  }

  return [value, setAndStore]
}
