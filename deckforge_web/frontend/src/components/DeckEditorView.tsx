import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import type { BoardName, Card, Deck, DeckLine } from '../types'
import { exportDeckAndOpenMoxfield, getDeck, importReplaceDeck, refreshDeck, saveDeck } from '../api/client'
import DeckColumn from './DeckColumn'
import ImportModal from './ImportModal'
import ClaudeCommandBar from './ClaudeCommandBar'
import DeckStatsSidebar from './DeckStatsSidebar'

export default function DeckEditorView() {
  const { name = '' } = useParams()
  const navigate = useNavigate()
  const [deck, setDeck] = useState<Deck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const saveTimer = useRef<number | undefined>(undefined)

  useEffect(() => {
    let cancelled = false
    getDeck(name)
      .then((d) => !cancelled && setDeck(d))
      .catch((e) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [name])

  const scheduleSave = useCallback(
    (next: Deck) => {
      window.clearTimeout(saveTimer.current)
      saveTimer.current = window.setTimeout(() => {
        saveDeck(name, {
          main: next.main.map(({ name, qty, tags }) => ({ name, qty, tags })),
          side: next.side.map(({ name, qty, tags }) => ({ name, qty, tags })),
          theme: next.theme,
        }).catch((e) => setError(e.message))
      }, 500)
    },
    [name],
  )

  const update = (mutate: (d: Deck) => Deck) => {
    setDeck((prev) => {
      if (!prev) return prev
      const next = mutate(prev)
      scheduleSave(next)
      return next
    })
  }

  const boardOf = (d: Deck, board: BoardName): DeckLine[] => (board === 'main' ? d.main : d.side)
  const withBoard = (d: Deck, board: BoardName, lines: DeckLine[]): Deck =>
    board === 'main' ? { ...d, main: lines } : { ...d, side: lines }

  const handleAdd = (board: BoardName, card: Card) => {
    update((d) => {
      const lines = boardOf(d, board)
      const existing = lines.find((l) => l.name.toLowerCase() === card.name.toLowerCase())
      const nextLines = existing
        ? lines.map((l) => (l === existing ? { ...l, qty: l.qty + 1 } : l))
        : [...lines, { name: card.name, qty: 1, tags: [], card }]
      return withBoard(d, board, nextLines)
    })
  }

  const handleQtyChange = (board: BoardName, cardName: string, qty: number) => {
    update((d) => {
      const lines = boardOf(d, board)
      const nextLines =
        qty <= 0
          ? lines.filter((l) => l.name !== cardName)
          : lines.map((l) => (l.name === cardName ? { ...l, qty } : l))
      return withBoard(d, board, nextLines)
    })
  }

  const handleRemove = (board: BoardName, cardName: string) => {
    update((d) => withBoard(d, board, boardOf(d, board).filter((l) => l.name !== cardName)))
  }

  const handleTagsChange = (board: BoardName, cardName: string, tags: string[]) => {
    update((d) =>
      withBoard(
        d,
        board,
        boardOf(d, board).map((l) => (l.name === cardName ? { ...l, tags } : l)),
      ),
    )
  }

  const handleThemeChange = (theme: string) => {
    update((d) => ({ ...d, theme }))
  }

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      const fresh = await refreshDeck(name)
      setDeck(fresh)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setRefreshing(false)
    }
  }

  const handleExport = async () => {
    setExporting(true)
    try {
      await exportDeckAndOpenMoxfield(name)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setExporting(false)
    }
  }

  if (error) return <p className="error">{error}</p>
  if (!deck) return <p>Loading…</p>

  return (
    <div className="deck-editor">
      <div className="deck-editor-header">
        <button className="link-button" onClick={() => navigate('/')}>
          ← Decks
        </button>
        <h2>{deck.name}</h2>
        <input
          className="theme-input"
          value={deck.theme}
          onChange={(e) => handleThemeChange(e.target.value)}
          placeholder="Theme / archetype"
        />
        <button onClick={handleRefresh} disabled={refreshing}>
          {refreshing ? 'Refreshing…' : 'Refresh prices'}
        </button>
        <button onClick={() => setShowImport(true)}>Import</button>
        <button onClick={handleExport} disabled={exporting}>
          {exporting ? 'Exporting…' : 'Export'}
        </button>
      </div>

      <ClaudeCommandBar deckContext={deck.name} onDone={() => getDeck(name).then(setDeck)} />

      {showImport && (
        <ImportModal
          title={`Replace ${deck.name}'s cards from a pasted decklist`}
          showNameField={false}
          onClose={() => setShowImport(false)}
          onSubmit={async ({ text }) => {
            const fresh = await importReplaceDeck(name, text)
            setDeck(fresh)
          }}
        />
      )}

      <div className="deck-columns">
        <DeckColumn
          title="Mainboard"
          board="main"
          lines={deck.main}
          onAdd={handleAdd}
          onQtyChange={handleQtyChange}
          onRemove={handleRemove}
          onTagsChange={handleTagsChange}
        />
        <DeckColumn
          title="Sideboard"
          board="side"
          lines={deck.side}
          onAdd={handleAdd}
          onQtyChange={handleQtyChange}
          onRemove={handleRemove}
          onTagsChange={handleTagsChange}
        />
        <DeckStatsSidebar mainboard={deck.main} />
      </div>
    </div>
  )
}
