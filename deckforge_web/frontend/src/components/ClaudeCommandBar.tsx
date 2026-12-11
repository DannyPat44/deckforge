import { useEffect, useRef, useState } from 'react'
import { cancelClaudeCommand, getClaudeCommandStatus, startClaudeCommand } from '../api/client'
import CardGallery from './CardGallery'
import ClaudeReply from './ClaudeReply'

interface Props {
  deckContext?: string
  onDone?: () => void
  placeholder?: string
  initialPrompt?: string
  autoRun?: boolean
  // Text to start a message with; a new object each time it's requested.
  draft?: { text: string } | null
}

interface Exchange {
  prompt: string
  result: string
  isError: boolean
  cost: number | null
  ms: number | null
  cardsMentioned: string[]
}

const POLL_INTERVAL_MS = 1500

export default function ClaudeCommandBar({
  deckContext,
  onDone,
  placeholder,
  initialPrompt,
  autoRun,
  draft,
}: Props) {
  const [prompt, setPrompt] = useState(initialPrompt ?? '')
  const [history, setHistory] = useState<Exchange[]>([])
  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [sessionId, setSessionId] = useState<string | undefined>(undefined)
  const jobIdRef = useRef<string | null>(null)
  const pollTimer = useRef<number | undefined>(undefined)
  const inputRef = useRef<HTMLInputElement>(null)
  const historyEndRef = useRef<HTMLDivElement>(null)
  const autoRanRef = useRef(false)

  useEffect(() => () => window.clearTimeout(pollTimer.current), [])

  // Fires once on mount only: the bar is remounted (via `key`) for each new
  // seeded prompt, so re-running on dependency changes would double-submit.
  useEffect(() => {
    if (autoRun && initialPrompt?.trim() && !autoRanRef.current) {
      autoRanRef.current = true
      run()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!draft) return
    setPrompt(draft.text)
    inputRef.current?.scrollIntoView({ block: 'center' })
    inputRef.current?.focus()
  }, [draft])

  useEffect(() => {
    historyEndRef.current?.scrollIntoView({ block: 'nearest' })
  }, [history, pendingPrompt])

  const poll = (jobId: string, displayPrompt: string) => {
    pollTimer.current = window.setTimeout(async () => {
      if (jobIdRef.current !== jobId) return // superseded/cancelled
      try {
        const status = await getClaudeCommandStatus(jobId)
        if (status.status === 'running') {
          setElapsed(status.elapsed_seconds ?? 0)
          poll(jobId, displayPrompt)
          return
        }
        setHistory((h) => [
          ...h,
          {
            prompt: displayPrompt,
            result: status.result ?? '',
            isError: status.is_error,
            cost: status.cost_usd ?? null,
            ms: status.duration_ms ?? null,
            cardsMentioned: status.cards_mentioned ?? [],
          },
        ])
        if (status.session_id) setSessionId(status.session_id)
        jobIdRef.current = null
        setPendingPrompt(null)
        if (!status.is_error) onDone?.()
      } catch (e) {
        setHistory((h) => [
          ...h,
          {
            prompt: displayPrompt,
            result: (e as Error).message,
            isError: true,
            cost: null,
            ms: null,
            cardsMentioned: [],
          },
        ])
        jobIdRef.current = null
        setPendingPrompt(null)
      }
    }, POLL_INTERVAL_MS)
  }

  const run = async () => {
    if (!prompt.trim() || pendingPrompt) return
    const displayPrompt = prompt.trim()
    setPendingPrompt(displayPrompt)
    setElapsed(0)
    setPrompt('')
    try {
      const fullPrompt = deckContext
        ? `Regarding the deck named "${deckContext}" in deckforge: ${displayPrompt}`
        : displayPrompt
      const { job_id } = await startClaudeCommand(fullPrompt, sessionId)
      jobIdRef.current = job_id
      poll(job_id, displayPrompt)
    } catch (e) {
      setHistory((h) => [
        ...h,
        {
          prompt: displayPrompt,
          result: (e as Error).message,
          isError: true,
          cost: null,
          ms: null,
          cardsMentioned: [],
        },
      ])
      setPendingPrompt(null)
    }
  }

  const cancel = async () => {
    const jobId = jobIdRef.current
    if (!jobId || !pendingPrompt) return
    window.clearTimeout(pollTimer.current)
    jobIdRef.current = null
    setHistory((h) => [
      ...h,
      { prompt: pendingPrompt, result: 'Cancelled.', isError: true, cost: null, ms: null, cardsMentioned: [] },
    ])
    setPendingPrompt(null)
    try {
      await cancelClaudeCommand(jobId)
    } catch {
      // best-effort — the backend job may already have finished
    }
  }

  const clearConversation = () => {
    setHistory([])
    setSessionId(undefined)
  }

  return (
    <div className="claude-command-bar">
      {(history.length > 0 || pendingPrompt) && (
        <div className="claude-command-history">
          {history.map((ex, i) => (
            <div className="claude-exchange" key={i}>
              <p className="claude-exchange-prompt">{ex.prompt}</p>
              <div className={`claude-command-result ${ex.isError ? 'error' : ''}`}>
                {ex.isError ? <p>{ex.result}</p> : <ClaudeReply text={ex.result} />}
                {(ex.cost != null || ex.ms != null) && (
                  <p className="claude-command-meta">
                    {ex.ms != null && `${(ex.ms / 1000).toFixed(1)}s`}
                    {ex.cost != null && ` · $${ex.cost.toFixed(3)}`}
                  </p>
                )}
              </div>
              <CardGallery names={ex.cardsMentioned} />
            </div>
          ))}
          {pendingPrompt && (
            <div className="claude-exchange">
              <p className="claude-exchange-prompt">{pendingPrompt}</p>
              <p className="claude-command-hint">
                Claude is working on it — {Math.floor(elapsed)}s elapsed. Large requests (building
                or importing a whole deck) can take a few minutes.
              </p>
            </div>
          )}
          <div ref={historyEndRef} />
        </div>
      )}

      <div className="claude-command-input-row">
        <input
          ref={inputRef}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && run()}
          placeholder={placeholder ?? 'Ask Claude — e.g. "add 4 Lightning Bolt to mainboard"'}
          disabled={!!pendingPrompt}
        />
        {pendingPrompt ? (
          <button onClick={cancel}>Cancel</button>
        ) : (
          <button onClick={run} disabled={!prompt.trim()}>
            Run
          </button>
        )}
        {history.length > 0 && !pendingPrompt && (
          <button className="claude-command-clear" onClick={clearConversation} title="Start a new conversation">
            Clear
          </button>
        )}
      </div>
    </div>
  )
}
