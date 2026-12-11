import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import type { BoardName, Card, CurveStats, Deck, DeckAvailability, DeckLine } from '../types'
import { GROUP_MODES, SORT_MODES, type GroupMode, type SortMode } from '../lib/cardStats'
import { usePersistedChoice } from '../lib/usePersistedChoice'
import {
  exportDeckAndOpenMoxfield,
  getAvailability,
  getCurve,
  getDeck,
  importReplaceDeck,
  importReplaceDeckFromMoxfield,
  refreshDeck,
  saveDeck,
} from '../api/client'
import DeckColumn from './DeckColumn'
import ImportModal from './ImportModal'
import ClaudeCommandBar from './ClaudeCommandBar'
import CardPreview from './CardPreview'
import DeckAnalysis from './DeckAnalysis'
import DeckContextPanel from './DeckContextPanel'
import { AvailabilityLegend } from './AvailabilityIcon'
import DeckHeader from './DeckHeader'

export default function DeckEditorView() {
  const { name = '' } = useParams()
  const navigate = useNavigate()
  const [deck, setDeck] = useState<Deck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [savingAssembled, setSavingAssembled] = useState(false)
  const [sortMode, setSortMode] = usePersistedChoice<SortMode>('deckforge.sortMode', SORT_MODES, 'name')
  const [groupMode, setGroupMode] = usePersistedChoice<GroupMode>('deckforge.groupMode', GROUP_MODES, 'type')
  const [previewCard, setPreviewCard] = useState<Card | null>(null)
  const [availability, setAvailability] = useState<DeckAvailability | null>(null)
  const [curve, setCurve] = useState<CurveStats | null>(null)
  const saveTimer = useRef<number | undefined>(undefined)

  // The symbols and curve are extra information: without them the deck still works.
  const loadDeckInfo = useCallback(() => {
    getAvailability(name)
      .then(setAvailability)
      .catch(() => setAvailability(null))
    getCurve(name)
      .then(setCurve)
      .catch(() => setCurve(null))
  }, [name])

  useEffect(loadDeckInfo, [loadDeckInfo])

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
          commander: next.commander,
        })
          .then(({ context_issues }) => {
            setDeck((prev) => (prev ? { ...prev, context_issues } : prev))
            loadDeckInfo()
          })
          .catch((e) => setError(e.message))
      }, 500)
    },
    [name, loadDeckInfo],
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

  const handleMove = (fromBoard: BoardName, cardName: string) => {
    update((d) => {
      const fromLines = boardOf(d, fromBoard)
      const line = fromLines.find((l) => l.name === cardName)
      if (!line) return d

      const toBoard: BoardName = fromBoard === 'main' ? 'side' : 'main'
      const toLines = boardOf(d, toBoard)
      const existing = toLines.find((l) => l.name.toLowerCase() === line.name.toLowerCase())
      const nextToLines = existing
        ? toLines.map((l) => (l === existing ? { ...l, qty: l.qty + line.qty } : l))
        : [...toLines, line]

      const withoutSource = withBoard(d, fromBoard, fromLines.filter((l) => l.name !== cardName))
      const moved = withBoard(withoutSource, toBoard, nextToLines)
      // commander only makes sense while it's in the mainboard
      return toBoard === 'side' && moved.commander === cardName ? { ...moved, commander: null } : moved
    })
  }

  const handleSetCommander = (cardName: string) => {
    update((d) => ({ ...d, commander: d.commander === cardName ? null : cardName }))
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

  const handleContextSave = async (theme: string, allowInvalid: boolean) => {
    if (!deck) return
    window.clearTimeout(saveTimer.current)
    await saveDeck(name, {
      main: deck.main.map(({ name, qty, tags }) => ({ name, qty, tags })),
      side: deck.side.map(({ name, qty, tags }) => ({ name, qty, tags })),
      theme,
      commander: deck.commander,
      allow_invalid_context: allowInvalid,
    })
    update((d) => ({ ...d, theme }))
  }

  // Unlike theme/commander this doesn't ride the debounced autosave: a deck
  // being built in paper is a deliberate statement, so it's written straight
  // away and the checkbox then shows what the server actually stored. Note
  // that `assembled` is the ONE field scheduleSave never sends -- omitted
  // means "keep the saved value", which is what stops an ordinary edit from
  // unbuilding a deck a moment after this call sets it.
  const handleAssembledChange = async (assembled: boolean) => {
    if (!deck) return
    // This save carries everything the pending autosave would have, so drop it
    // rather than let a redundant write land behind us.
    window.clearTimeout(saveTimer.current)
    setSavingAssembled(true)
    try {
      const saved = await saveDeck(name, {
        main: deck.main.map(({ name, qty, tags }) => ({ name, qty, tags })),
        side: deck.side.map(({ name, qty, tags }) => ({ name, qty, tags })),
        theme: deck.theme,
        commander: deck.commander,
        assembled,
      })
      setDeck((prev) => (prev ? { ...prev, assembled: saved.assembled } : prev))
      loadDeckInfo()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSavingAssembled(false)
    }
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

  const commanderCard = deck.main.find((l) => l.name === deck.commander)?.card ?? null

  return (
    <div className="deck-editor">
      <DeckHeader
        deck={deck}
        commander={commanderCard}
        savingAssembled={savingAssembled}
        refreshing={refreshing}
        exporting={exporting}
        onBack={() => navigate('/')}
        onAssembledChange={handleAssembledChange}
        onRefresh={handleRefresh}
        onImport={() => setShowImport(true)}
        onExport={handleExport}
      />

      <DeckContextPanel value={deck.theme} issues={deck.context_issues} onSave={handleContextSave} />

      <ClaudeCommandBar deckContext={deck.name} onDone={() => getDeck(name).then(setDeck).then(loadDeckInfo)} />

      {showImport && (
        <ImportModal
          title={`Refresh ${deck.name}'s cards`}
          showNameField={false}
          onClose={() => setShowImport(false)}
          onSubmit={async ({ text, url }) => {
            const fresh = url
              ? await importReplaceDeckFromMoxfield(name, url)
              : await importReplaceDeck(name, text!)
            setDeck(fresh)
            loadDeckInfo()
          }}
        />
      )}

      <DeckAnalysis mainboard={deck.main} stats={curve} />

      <div className="deck-columns">
        <div className="deck-view-controls">
          <select
            value={groupMode}
            onChange={(e) => setGroupMode(e.target.value as GroupMode)}
            aria-label="Group cards by"
          >
            <option value="type">Group: Type</option>
            <option value="tag">Group: Tag</option>
          </select>
          <select
            value={sortMode}
            onChange={(e) => setSortMode(e.target.value as SortMode)}
            aria-label="Sort cards by"
          >
            <option value="name">Sort: Name</option>
            <option value="cmc">Sort: Mana Value</option>
            <option value="type">Sort: Type</option>
            <option value="price">Sort: Price</option>
          </select>
          <AvailabilityLegend />
        </div>
        <DeckColumn
          title="Mainboard"
          board="main"
          lines={deck.main}
          availability={availability?.main}
          sortMode={sortMode}
          groupMode={groupMode}
          commander={deck.commander}
          onAdd={handleAdd}
          onQtyChange={handleQtyChange}
          onRemove={handleRemove}
          onMove={handleMove}
          onTagsChange={handleTagsChange}
          onSetCommander={handleSetCommander}
          onHoverCard={setPreviewCard}
        />
        <DeckColumn
          title="Sideboard"
          board="side"
          lines={deck.side}
          availability={availability?.side}
          sortMode={sortMode}
          groupMode={groupMode}
          onAdd={handleAdd}
          onQtyChange={handleQtyChange}
          onRemove={handleRemove}
          onMove={handleMove}
          onTagsChange={handleTagsChange}
          onHoverCard={setPreviewCard}
        />
        <CardPreview card={previewCard ?? commanderCard} />
      </div>
    </div>
  )
}
