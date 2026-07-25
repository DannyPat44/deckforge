import { useState } from 'react'

interface Props {
  title: string
  showNameField: boolean
  onSubmit: (args: { name?: string; text: string }) => Promise<void>
  onClose: () => void
}

export default function ImportModal({ title, showNameField, onSubmit, onClose }: Props) {
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const handleSubmit = async () => {
    if (showNameField && !name.trim()) {
      setError('Deck name is required.')
      return
    }
    if (!text.trim()) {
      setError('Paste a decklist first.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSubmit({ name: name.trim() || undefined, text })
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
        <textarea
          className="import-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={'Paste an Arena, Moxfield, or MTGO decklist export here…\n\n4 Lightning Bolt\n1 Sol Ring\n\nSideboard\n2 Rest in Peace'}
          rows={12}
        />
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
