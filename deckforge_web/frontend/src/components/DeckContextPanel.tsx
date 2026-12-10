import { useState } from 'react'
import { ApiError } from '../api/client'
import { parseContext, summarizeContext } from '../lib/deckContext'

interface Props {
  value: string
  issues: string[]
  onSave: (text: string, allowInvalid: boolean) => Promise<void>
}

const FORMAT = `One sentence: colors, archetype and how the deck wins.

WINCONS:
1. Card (role): why it wins.

COMBOS:
- Card + Card: result. Needs: anything else required.

RULES:
- When adding cards, do X because Y.

SYNERGIES:
- Card + Card: what to do or avoid.

CURVE:
- Area: what the curve needs and why.

IMPROVEMENTS:
- Area: what is weak and how to fix it.

LIMITS:
- Bracket, Game Changers and combo policy.`

export default function DeckContextPanel({ value, issues, onSave }: Props) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)
  const editing = draft !== null

  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<{ text: string; canOverride: boolean } | null>(null)

  const save = async (allowInvalid: boolean) => {
    setSaving(true)
    try {
      await onSave(draft ?? value, allowInvalid)
      setDraft(null)
      setProblem(null)
    } catch (e) {
      setProblem({
        text: (e as Error).message,
        canOverride: e instanceof ApiError && e.status === 422,
      })
    } finally {
      setSaving(false)
    }
  }

  const cancel = () => {
    setDraft(null)
    setProblem(null)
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
        {issues.length > 0 && (
          <span className="deck-context-flag" data-tip={issues.join(' ')}>
            Needs update
          </span>
        )}
        <span className="deck-context-actions">
          {editing ? (
            <>
              <button onClick={() => save(false)} disabled={saving}>
                {saving ? 'Saving…' : 'Save'}
              </button>
              <button onClick={cancel} disabled={saving}>
                Cancel
              </button>
            </>
          ) : (
            <button onClick={() => setDraft(value)}>Edit</button>
          )}
        </span>
      </div>
      {problem && (
        <div className="deck-context-problem" role="alert">
          <div>
            <strong>Not saved</strong>
            <p>{problem.text}</p>
          </div>
          {problem.canOverride && (
            <button onClick={() => save(true)} disabled={saving}>
              Save anyway
            </button>
          )}
        </div>
      )}
      {editing && (
        <textarea
          className="deck-context-editor"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          disabled={saving}
          placeholder={FORMAT}
          autoFocus
        />
      )}
      {open && !editing && (
        <div className="deck-context-body">
          {issues.length > 0 && (
            <div className="deck-context-problem">
              <div>
                <strong>Needs update</strong>
                <p>{issues.join('\n')}</p>
              </div>
            </div>
          )}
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
