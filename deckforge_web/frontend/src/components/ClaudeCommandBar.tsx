import { useEffect, useRef, useState } from 'react'
import { cancelClaudeCommand, getClaudeCommandStatus, startClaudeCommand } from '../api/client'

interface Props {
  deckContext?: string
  onDone?: () => void
  placeholder?: string
}

const POLL_INTERVAL_MS = 1500

export default function ClaudeCommandBar({ deckContext, onDone, placeholder }: Props) {
  const [prompt, setPrompt] = useState('')
  const [running, setRunning] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [result, setResult] = useState<string | null>(null)
  const [meta, setMeta] = useState<{ cost: number | null; ms: number | null } | null>(null)
  const [isError, setIsError] = useState(false)
  const [sessionId, setSessionId] = useState<string | undefined>(undefined)
  const jobIdRef = useRef<string | null>(null)
  const pollTimer = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(pollTimer.current), [])

  const poll = (jobId: string) => {
    pollTimer.current = window.setTimeout(async () => {
      if (jobIdRef.current !== jobId) return // superseded/cancelled
      try {
        const status = await getClaudeCommandStatus(jobId)
        if (status.status === 'running') {
          setElapsed(status.elapsed_seconds ?? 0)
          poll(jobId)
          return
        }
        setResult(status.result ?? '')
        setIsError(status.is_error)
        setMeta({ cost: status.cost_usd ?? null, ms: status.duration_ms ?? null })
        if (status.session_id) setSessionId(status.session_id)
        setRunning(false)
        jobIdRef.current = null
        if (!status.is_error) onDone?.()
      } catch (e) {
        setResult((e as Error).message)
        setIsError(true)
        setRunning(false)
        jobIdRef.current = null
      }
    }, POLL_INTERVAL_MS)
  }

  const run = async () => {
    if (!prompt.trim() || running) return
    setRunning(true)
    setResult(null)
    setElapsed(0)
    try {
      const fullPrompt = deckContext
        ? `Regarding the deck named "${deckContext}" in deckforge: ${prompt}`
        : prompt
      const { job_id } = await startClaudeCommand(fullPrompt, sessionId)
      jobIdRef.current = job_id
      setPrompt('')
      poll(job_id)
    } catch (e) {
      setResult((e as Error).message)
      setIsError(true)
      setRunning(false)
    }
  }

  const cancel = async () => {
    const jobId = jobIdRef.current
    if (!jobId) return
    window.clearTimeout(pollTimer.current)
    jobIdRef.current = null
    setRunning(false)
    setResult('Cancelled.')
    setIsError(true)
    try {
      await cancelClaudeCommand(jobId)
    } catch {
      // best-effort — the backend job may already have finished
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
        {running ? (
          <button onClick={cancel}>Cancel</button>
        ) : (
          <button onClick={run} disabled={!prompt.trim()}>
            Run
          </button>
        )}
      </div>
      {running && (
        <p className="claude-command-hint">
          Claude is working on it — {Math.floor(elapsed)}s elapsed. Large requests (building or
          importing a whole deck) can take a few minutes.
        </p>
      )}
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
