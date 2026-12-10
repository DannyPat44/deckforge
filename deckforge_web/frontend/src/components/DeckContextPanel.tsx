import { useState } from 'react'
import { parseContext, summarizeContext } from '../lib/deckContext'

interface Props {
  value: string
  onSave: (text: string) => void
}

export default function DeckContextPanel({ value, onSave }: Props) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)
  const editing = draft !== null

  const save = () => {
    onSave(draft ?? value)
    setDraft(null)
  }

  return (
    <section className="deck-context">
      <div className="deck-context-header">
        <button
          className="link-button"
          onClick={() => setOpen(!open)}
          aria-expanded={open || editing}
          disabled={editing}
        >
          {open || editing ? '▾' : '▸'} Deck context
        </button>
        {!open && !editing && <span className="deck-context-summary">{summarizeContext(value)}</span>}
        <span className="deck-context-actions">
          {editing ? (
            <>
              <button onClick={save}>Save</button>
              <button onClick={() => setDraft(null)}>Cancel</button>
            </>
          ) : (
            <button onClick={() => setDraft(value)}>Edit</button>
          )}
        </span>
      </div>
      {editing && (
        <textarea
          className="deck-context-editor"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Plan, wincons, role counts, cuts, bracket..."
          autoFocus
        />
      )}
      {open && !editing && (
        <div className="deck-context-body">
          {value.trim() ? <ContextBody text={value} /> : <p className="empty-hint">No deck context yet.</p>}
        </div>
      )}
    </section>
  )
}

function ContextBody({ text }: { text: string }) {
  return (
    <>
      {parseContext(text).map((b, i) => {
        if (b.kind === 'heading') return <h4 key={i}>{b.text}</h4>
        if (b.kind === 'paragraph') return <p key={i}>{b.text}</p>
        const items = b.items.map((item, j) => <li key={j}>{item}</li>)
        return b.ordered ? (
          <ol key={i} start={b.start}>
            {items}
          </ol>
        ) : (
          <ul key={i}>{items}</ul>
        )
      })}
    </>
  )
}
