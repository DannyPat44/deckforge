import { useEffect, useState } from 'react'
import { getManaSymbols } from '../api/client'

let cachedSymbols: Record<string, string> | null = null
let inflight: Promise<Record<string, string>> | null = null

function loadSymbols(): Promise<Record<string, string>> {
  if (cachedSymbols) return Promise.resolve(cachedSymbols)
  if (!inflight) {
    inflight = getManaSymbols().then((s) => {
      cachedSymbols = s
      return s
    })
  }
  return inflight
}

function tokenize(cost: string): string[] {
  return cost.match(/\{[^}]+\}/g) ?? []
}

interface Props {
  cost?: string | null
  className?: string
}

export default function ManaCost({ cost, className }: Props) {
  const [symbols, setSymbols] = useState<Record<string, string> | null>(cachedSymbols)

  useEffect(() => {
    if (!symbols) loadSymbols().then(setSymbols)
  }, [symbols])

  if (!cost) return null

  const tokens = tokenize(cost)
  if (tokens.length === 0) {
    return <span className={className}>{cost}</span>
  }

  return (
    <span className={`mana-cost ${className ?? ''}`}>
      {tokens.map((tok, i) =>
        symbols?.[tok] ? (
          <img key={i} src={symbols[tok]} alt={tok} title={tok} className="mana-symbol" />
        ) : (
          <span key={i} className="mana-symbol-fallback">
            {tok}
          </span>
        ),
      )}
    </span>
  )
}
