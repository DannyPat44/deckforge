import { useState } from 'react'
import { runClaudeCommand } from '../api/client'

interface Props {
  deckContext?: string
  onDone?: () => void
  placeholder?: string
}

export default function ClaudeCommandBar({ deckContext, onDone, placeholder }: Props) {
  const [prompt, setPrompt] = useState('')
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<string | null>(null)
  const [meta, setMeta] = useState<{ cost: number | null; ms: number | null } | null>(null)
  const [isError, setIsError] = useState(false)
  const [sessionId, setSessionId] = useState<string | undefined>(undefined)

  const run = async () => {
    if (!prompt.trim() || running) return
    setRunning(true)
    setResult(null)
    try {
      const fullPrompt = deckContext
        ? `Regarding the deck named "${deckContext}" in deckforge: ${prompt}`
        : prompt
      const res = await runClaudeCommand(fullPrompt, sessionId)
      setResult(res.result)
      setIsError(res.is_error)
      setMeta({ cost: res.cost_usd ?? null, ms: res.duration_ms ?? null })
      if (res.session_id) setSessionId(res.session_id)
      setPrompt('')
      if (!res.is_error) onDone?.()
    } catch (e) {
      setResult((e as Error).message)
      setIsError(true)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="claude-command-bar">
      <div className="claude-command-input-row">
        <input
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && run()}
          placeholder={placeholder ?? 'Ask Claude — e.g. "add 4 Lightning Bolt to mainboard"'}
          disabled={running}
        />
        <button onClick={run} disabled={running || !prompt.trim()}>
          {running ? 'Running…' : 'Run'}
        </button>
      </div>
      {running && <p className="claude-command-hint">Claude is working on it — this can take several seconds.</p>}
      {result && (
        <div className={`claude-command-result ${isError ? 'error' : ''}`}>
          <p>{result}</p>
          {meta && (meta.cost != null || meta.ms != null) && (
            <p className="claude-command-meta">
              {meta.ms != null && `${(meta.ms / 1000).toFixed(1)}s`}
              {meta.cost != null && ` · $${meta.cost.toFixed(3)}`}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
