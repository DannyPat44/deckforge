import { useEffect, useState } from 'react'

type Result = 'idle' | 'copied' | 'failed'

const TITLES: Record<Result, string> = {
  idle: 'Copy card name',
  copied: 'Copied',
  failed: "Couldn't copy",
}

export default function CopyNameButton({ name }: { name: string }) {
  const [result, setResult] = useState<Result>('idle')

  useEffect(() => {
    if (result === 'idle') return
    const timer = window.setTimeout(() => setResult('idle'), 1500)
    return () => window.clearTimeout(timer)
  }, [result])

  const copy = () => {
    navigator.clipboard.writeText(name).then(
      () => setResult('copied'),
      () => setResult('failed'),
    )
  }

  return (
    <button className={`row-copy ${result}`} onClick={copy} data-tip={TITLES[result]} aria-label={`${TITLES[result]}: ${name}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        {result === 'copied' ? (
          <path d="M3 8.5 6.5 12 13 4.5" />
        ) : (
          <path d="M5.5 3h-2v11h9V3h-2M5.5 2h5v2.5h-5z" />
        )}
      </svg>
    </button>
  )
}
