import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import type { BoardName, Card, CurveStats, Deck, DeckAvailability, DeckLine, SwapAction } from '../types'
import { GROUP_MODES, SORT_MODES, type GroupMode, type SortMode } from '../lib/cardStats'
import { isCut, SWAP_OUT } from '../lib/tags'
import { useHiddenTags } from '../lib/useHiddenTags'
import { useDeck } from '../lib/useDeck'
import { usePersistedChoice } from '../lib/usePersistedChoice'
import {
  changeSwap,
  exportDeckAndOpenMoxfield,
  getAvailability,
  getCurve,
  getDeck,
  importReplaceDeck,
  importReplaceDeckFromMoxfield,
  refreshDeck,
  restoreDeckVersion,
} from '../api/client'
import DeckColumn from './DeckColumn'
import TagFilter from './TagFilter'
import ImportModal from './ImportModal'
import HistoryModal from './HistoryModal'
import ClaudeCommandBar from './ClaudeCommandBar'
import DeckAnalysis from './DeckAnalysis'
import DeckContextPanel from './DeckContextPanel'
import { AvailabilityLegend } from './AvailabilityIcon'
import DeckHeader from './DeckHeader'
import ConsideringPanel from './ConsideringPanel'
import HoverPreview, { type Preview } from './HoverPreview'

export default function DeckEditorView() {
  const { name = '' } = useParams()
  const navigate = useNavigate()
  const { deck, error, notice, setNotice, update, save, replaceWith } = useDeck(name)
  const revision = deck?.revision
  const [refreshing, setRefreshing] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [showHistory, setShowHistory] = useState(false)
  const [savingAssembled, setSavingAssembled] = useState(false)
  const [sortMode, setSortMode] = usePersistedChoice<SortMode>('deckforge.sortMode', SORT_MODES, 'name')
  const [groupMode, setGroupMode] = usePersistedChoice<GroupMode>('deckforge.groupMode', GROUP_MODES, 'type')
  const [hiddenTags, setHiddenTags] = useHiddenTags(name)
  const [panel, setPanel] = usePersistedChoice('deckforge.considering', ['open', 'closed'] as const, 'closed')
  // Only a click animates the panel; arriving on the page with it open doesn't.
  const [panelMoved, setPanelMoved] = useState(false)
  const showPanel = (open: boolean) => {
    setPanelMoved(true)
    setPanel(open ? 'open' : 'closed')
  }
  const [preview, setPreview] = useState<Preview | null>(null)
  const handleHover = (card: Card | null, replacement?: Card | null) =>
    setPreview(card && { card, replacement })
  const [availability, setAvailability] = useState<DeckAvailability | null>(null)
  const [curve, setCurve] = useState<CurveStats | null>(null)
  // The symbols and curve are extra information: without them the deck still works.
  const loadDeckInfo = useCallback(() => {
    getAvailability(name)
      .then(setAvailability)
      .catch(() => setAvailability(null))
    getCurve(name)
      .then(setCurve)
      .catch(() => setCurve(null))
  }, [name])

  useEffect(loadDeckInfo, [loadDeckInfo, revision])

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

  const handleContextSave = (theme: string, allowInvalid: boolean) =>
    save({ theme, allow_invalid_context: allowInvalid })

  // Written straight away rather than autosaved: marking a deck built is a
  // deliberate statement. Autosaves never send `assembled`, which the server
  // takes as "keep the saved value".
  const handleAssembledChange = async (assembled: boolean) => {
    setSavingAssembled(true)
    try {
      await save({ assembled })
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setSavingAssembled(false)
    }
  }

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      await replaceWith(() => refreshDeck(name))
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setRefreshing(false)
    }
  }

  const handleSwap = async (action: SwapAction): Promise<boolean> => {
    try {
      await replaceWith(() => changeSwap(name, action))
      setNotice(null)
      return true
    } catch (e) {
      setNotice((e as Error).message)
      return false
    }
  }

  const reload = () => replaceWith(() => getDeck(name)).catch((e: Error) => setNotice(e.message))

  const handleExport = async () => {
    setExporting(true)
    try {
      await exportDeckAndOpenMoxfield(name)
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setExporting(false)
    }
  }

  if (error) return <p className="error">{error}</p>
  if (!deck) return <p>Loading…</p>

  const cutCount = deck.main.filter(isCut).length
  const commanderCard = deck.main.find((l) => l.name === deck.commander)?.card ?? null

  return (
    <div className={`deck-editor ${panel === 'open' ? 'considering-open' : ''} ${panelMoved ? 'considering-moved' : ''}`}>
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
        onHistory={() => setShowHistory(true)}
      />

      {notice && (
        <div className="deck-notice" role="alert">
          <span>{notice}</span>
          <button className="link-button" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      )}

      <DeckContextPanel value={deck.theme} issues={deck.context_issues} onSave={handleContextSave} />

      <ClaudeCommandBar deckContext={deck.name} onDone={reload} />

      {showImport && (
        <ImportModal
          title={`Refresh ${deck.name}'s cards`}
          showNameField={false}
          onClose={() => setShowImport(false)}
          onSubmit={({ text, url }) =>
            replaceWith(() =>
              url ? importReplaceDeckFromMoxfield(name, url) : importReplaceDeck(name, text!),
            )
          }
        />
      )}

      {showHistory && (
        <HistoryModal
          name={name}
          onBeforeOpen={() => replaceWith(() => getDeck(name))}
          onRestore={(version) => replaceWith(() => restoreDeckVersion(name, version))}
          onClose={() => setShowHistory(false)}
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
          <TagFilter deck={deck} shown={groupMode === 'tag'} hidden={hiddenTags} onChange={setHiddenTags} />
          <AvailabilityLegend />
        </div>
        <DeckColumn
          title="Mainboard"
          board="main"
          lines={deck.main}
          availability={availability?.main}
          sortMode={sortMode}
          groupMode={groupMode}
          hiddenTags={hiddenTags}
          commander={deck.commander}
          onAdd={handleAdd}
          onQtyChange={handleQtyChange}
          onRemove={handleRemove}
          onMove={handleMove}
          onTagsChange={handleTagsChange}
          onSetCommander={handleSetCommander}
          onHoverCard={handleHover}
        />
        <ConsideringPanel
          deck={deck}
          groupMode={groupMode}
          sortMode={sortMode}
          hiddenTags={hiddenTags}
          open={panel === 'open'}
          scrollOnOpen={panelMoved}
          onHide={() => showPanel(false)}
          availability={availability}
          onAction={handleSwap}
          onAdd={(card) => handleAdd('side', card)}
          onMoveToDeck={(cardName) => handleMove('side', cardName)}
          onRemove={(cardName) => handleRemove('side', cardName)}
          onUncut={(cardName) => {
            const tags = deck.main.find((l) => l.name === cardName)?.tags ?? []
            handleTagsChange('main', cardName, tags.filter((t) => t !== SWAP_OUT))
          }}
          onTagsChange={(cardName, tags) => handleTagsChange('side', cardName, tags)}
          onHoverCard={handleHover}
        />
      </div>
      {panel === 'closed' && (
        <button
          className="considering-tab"
          aria-expanded={false}
          onClick={() => showPanel(true)}
        >
          Considering ({deck.side.reduce((sum, l) => sum + l.qty, 0)})
          {cutCount > 0 && ` · ${cutCount} ${cutCount === 1 ? 'cut' : 'cuts'}`}
        </button>
      )}
      <HoverPreview preview={preview} />
    </div>
  )
}
