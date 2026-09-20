import { useState } from 'react'

type Mode = 'url' | 'text'

interface Props {
  title: string
  showNameField: boolean
  onSubmit: (args: { name?: string; text?: string; url?: string }) => Promise<void>
  onClose: () => void
}

export default function ImportModal({ title, showNameField, onSubmit, onClose }: Props) {
  // URL first: pasting a link is the shorter path, and it is the one that
  // brings a commander across. A pasted list has no commander board, so the
  // deck arrives needing one set by hand.
  const [mode, setMode] = useState<Mode>('url')
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const handleSubmit = async () => {
    if (showNameField && !name.trim()) {
      setError('Deck name is required.')
      return
    }
    if (mode === 'url' && !url.trim()) {
      setError('Paste a Moxfield deck link first.')
      return
    }
    if (mode === 'text' && !text.trim()) {
      setError('Paste a decklist first.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSubmit(
        mode === 'url'
          ? { name: name.trim() || undefined, url: url.trim() }
          : { name: name.trim() || undefined, text },
      )
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel import-modal" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <h2>{title}</h2>

        <div className="import-mode-tabs" role="tablist">
          <button
            role="tab"
            aria-selected={mode === 'url'}
            className={mode === 'url' ? 'active' : ''}
            onClick={() => { setMode('url'); setError(null) }}
            disabled={busy}
          >
            From Moxfield link
          </button>
          <button
            role="tab"
            aria-selected={mode === 'text'}
            className={mode === 'text' ? 'active' : ''}
            onClick={() => { setMode('text'); setError(null) }}
            disabled={busy}
          >
            Paste a decklist
          </button>
        </div>

        {error && <p className="error">{error}</p>}

        {showNameField && (
          <input
            className="theme-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Deck name…"
            autoFocus
          />
        )}

        {mode === 'url' ? (
          <>
            <input
              className="theme-input"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && !busy && handleSubmit()}
              placeholder="https://moxfield.com/decks/…"
              autoFocus={!showNameField}
            />
            <p className="import-hint">
              Public and unlisted decks work; private ones don’t. The commander comes
              across too. Refreshing an existing deck keeps its theme, tags and
              “Built in paper” flag.
            </p>
          </>
        ) : (
          <textarea
            className="import-textarea"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={'Paste an Arena, Moxfield, or MTGO decklist export here…\n\n4 Lightning Bolt\n1 Sol Ring\n\nSideboard\n2 Rest in Peace'}
            rows={12}
          />
        )}

        <div className="import-actions">
          <button onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button onClick={handleSubmit} disabled={busy}>
            {busy ? 'Importing…' : 'Import'}
          </button>
        </div>
      </div>
    </div>
  )
}
