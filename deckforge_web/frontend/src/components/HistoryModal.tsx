import { useCallback, useEffect, useRef, useState } from 'react'
import { createCheckpoint, getDeckDiff, getDeckHistory } from '../api/client'
import type { BoardDiff, DeckDiff, DeckHistory, DeckVersion } from '../types'

interface Props {
  name: string
  // Saves any pending edit first, so the history includes it.
  onBeforeOpen: () => Promise<void>
  onRestore: (version: number) => Promise<void>
  onClose: () => void
}

const SOURCES: Record<string, string> = {
  web: 'Edited here',
  claude: 'Edited by Claude',
  import: 'Imported',
  'moxfield-sync': 'Synced from Moxfield',
  restore: 'Restored',
  rename: 'Renamed',
  checkpoint: 'Checkpoint',
  'before-history': 'Before history was kept',
  'before-delete': 'Before it was deleted',
}

function when(iso: string | null): string {
  if (!iso) return ''
  const then = new Date(iso)
  const minutes = Math.round((Date.now() - then.getTime()) / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`
  return then.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function describe(v: DeckVersion): string {
  const source = SOURCES[v.source ?? ''] ?? v.source ?? ''
  const restored = v.restored_from ? ` v${v.restored_from}` : ''
  const edits = v.edits > 1 ? ` (${v.edits} edits)` : ''
  return `${source}${restored}${edits}`
}

function BoardChanges({ title, diff }: { title: string; diff: BoardDiff }) {
  if (!diff.added.length && !diff.removed.length && !diff.qty_changed.length) return null
  return (
    <div className="history-board">
      <h4>{title}</h4>
      <ul>
        {diff.added.map((c) => (
          <li key={`+${c.name}`} className="history-add">+{c.qty} {c.name}</li>
        ))}
        {diff.removed.map((c) => (
          <li key={`-${c.name}`} className="history-cut">−{c.qty} {c.name}</li>
        ))}
        {diff.qty_changed.map((c) => (
          <li key={`=${c.name}`}>{c.name}: {c.from} → {c.to}</li>
        ))}
      </ul>
    </div>
  )
}

export default function HistoryModal({ name, onBeforeOpen, onRestore, onClose }: Props) {
  const [history, setHistory] = useState<DeckHistory | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [diff, setDiff] = useState<DeckDiff | null>(null)
  const [label, setLabel] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setHistory(await getDeckHistory(name))
  }, [name])

  // Run once on open; the parent passes a new function on every render.
  const beforeOpen = useRef(onBeforeOpen)
  useEffect(() => {
    beforeOpen.current()
      .then(load)
      .catch((e: Error) => setError(e.message))
  }, [load])

  const current = history?.current_version ?? null

  // What restoring the selected version would do to the deck as it is now.
  useEffect(() => {
    setDiff(null)
    if (selected === null || current === null || selected === current) return
    let cancelled = false
    getDeckDiff(name, current, selected)
      .then((d) => !cancelled && setDiff(d))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [name, selected, current])

  const handleCheckpoint = async () => {
    if (!label.trim()) return
    setBusy(true)
    setError(null)
    try {
      await createCheckpoint(name, label.trim())
      setLabel('')
      await load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const handleRestore = async (version: number) => {
    setBusy(true)
    setError(null)
    try {
      await onRestore(version)
      onClose()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel history-modal" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <h2>Version history</h2>
        <p className="import-hint">
          Every change is kept. Edits made close together count as one version. Restoring adds a
          new version, so it can be undone too.
        </p>

        {error && <p className="error">{error}</p>}

        <div className="history-checkpoint">
          <input
            className="theme-input"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && !busy && handleCheckpoint()}
            placeholder="Name this version, e.g. before the rebuild"
            aria-label="Checkpoint name"
          />
          <button onClick={handleCheckpoint} disabled={busy || !label.trim()}>
            Save checkpoint
          </button>
        </div>

        {!history ? (
          <p>Loading…</p>
        ) : (
          <ol className="history-list">
            {history.versions.map((v) => {
              const isCurrent = v.version === current
              const open = v.version === selected
              return (
                <li key={v.version} className={`history-row ${open ? 'open' : ''}`}>
                  <button
                    className="history-row-head"
                    onClick={() => setSelected(open ? null : v.version)}
                    aria-expanded={open}
                  >
                    <span className="history-version">v{v.version}</span>
                    <span className="history-what">
                      {v.label && <strong>{v.label} · </strong>}
                      {describe(v)}
                    </span>
                    <span className="history-meta">
                      {v.main_count} cards · {when(v.saved_at)}
                      {isCurrent && <em> · current</em>}
                    </span>
                  </button>
                  {open && !isCurrent && (
                    <div className="history-detail">
                      {!diff ? (
                        <p>Comparing…</p>
                      ) : (
                        <>
                          <p>
                            Restoring this would change: <strong>{diff.summary}</strong>
                          </p>
                          <BoardChanges title="Mainboard" diff={diff.main} />
                          <BoardChanges title="Considering" diff={diff.side} />
                          <button
                            className="history-restore"
                            onClick={() => handleRestore(v.version)}
                            disabled={busy || diff.summary === 'no changes'}
                          >
                            {busy ? 'Restoring…' : `Restore v${v.version}`}
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ol>
        )}
      </div>
    </div>
  )
}
