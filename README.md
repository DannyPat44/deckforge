# DeckForge

A Magic: the Gathering deck-building toolkit for Claude — an MCP server for
data access (Scryfall, Moxfield, local storage), an agent skill that teaches
Claude how to use it well, and a local web GUI for browsing/editing decks
by hand. Works with Claude Desktop, Claude Code, or claude.ai (once MCP
connectors are configured there).

## What's included

```
deckforge/
├── deckforge_mcp/
│   ├── server.py           # the MCP server (tools Claude calls)
│   └── requirements.txt
├── deckforge_shared/        # storage/parsing logic shared by the MCP
│   │                         # server and the web backend, so both always
│   │                         # agree on file formats
│   ├── storage.py
│   ├── scryfall_common.py
│   └── decklist_text.py
├── deckforge_web/
│   ├── backend/             # FastAPI app: deck CRUD, Scryfall cache, and
│   │   └── app/             # the /api/command bridge to headless Claude
│   └── frontend/            # React (Vite) deck editor UI
├── skills/
│   └── deckforge/
│       └── SKILL.md         # tells Claude how to use the tools together
└── README.md
```

Deck and collection data is stored locally as JSON under `~/.deckforge/` —
nothing leaves your machine except calls to Scryfall's and Moxfield's public
APIs. The web GUI additionally caches card metadata and images in
`~/.deckforge/cache.db` and `~/.deckforge/images/` so repeat views don't
re-hit Scryfall.

## 1. Install the MCP server

```bash
cd deckforge_mcp
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

## 2. Register the MCP server

**Claude Code** — from your project or home directory:

```bash
claude mcp add deckforge -- /absolute/path/to/deckforge_mcp/venv/bin/python3 /absolute/path/to/deckforge_mcp/server.py
```

**Claude Desktop** — add to your config file
(`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS,
`%APPDATA%\Claude\claude_desktop_config.json` on Windows):

```json
{
  "mcpServers": {
    "deckforge": {
      "command": "/absolute/path/to/deckforge_mcp/venv/bin/python3",
      "args": ["/absolute/path/to/deckforge_mcp/server.py"]
    }
  }
}
```

Restart Claude Desktop after editing.

## 3. Install the skill

**Claude Code**: copy the skill folder into your skills directory:

```bash
mkdir -p ~/.claude/skills
cp -r skills/deckforge ~/.claude/skills/deckforge
```

(Or into a specific project's `.claude/skills/` if you only want it there.)

**Claude Desktop / claude.ai**: skill support and install paths vary by
client version — check Anthropic's current docs at
https://docs.claude.com if the above location doesn't apply to your setup.

## 4. Set up the web GUI (optional but recommended)

The GUI gives you a visual deck editor: type-grouped card lists, mana curve
and color charts, drag-free qty/tag editing, decklist paste-import/export,
and a command bar that runs real Claude turns (with the deckforge tools)
against the deck you're viewing.

```bash
# Backend
cd deckforge_web/backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Frontend (builds into backend/static, served by the backend — one process)
cd ../frontend
npm install
npm run build
```

Run it:

```bash
cd deckforge_web/backend
venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8420
```

Then open http://127.0.0.1:8420.

**Or just ask Claude to open it** — once the MCP server is registered, say
"open the deckforge GUI" and Claude will start the backend if it isn't
already running and open your browser to it (uses the `open_web_gui` tool).

For frontend development with hot reload, run `npm run dev` in
`deckforge_web/frontend` alongside the backend (it proxies `/api` to
`127.0.0.1:8420`).

## 5. Try it

Once both are loaded, in a fresh conversation try:

- "Search for cheap green ramp creatures with power 4 or more"
- "Import this decklist: [paste]"
- "Tag my Nelly Borca deck by theme"
- "Import my collection CSV: [paste]" then "What do I still need to buy for Nelly Borca?"
- "My friend Alex sent me his collection CSV, it's his — import it" then
  "Build a purchase plan for Nelly Borca: check mine first, then Alex's,
  then give me a TCGPlayer paste for the rest"
- "Export my Nelly Borca deck for Arena"
- "Open the deckforge GUI"

In the GUI itself, the "Ask Claude" command bar accepts free-text
instructions ("add 4 Lightning Bolt to mainboard", "find cheap red removal")
— it runs a real headless Claude turn scoped to just the deckforge tools, so
it costs a small amount of usage and takes a few seconds per command (shown
under the result). Use the plain search bars for instant, free, literal
name lookups; use the command bar when you want reasoning.

## Buying the rest on TCGPlayer

`purchase_plan` handles the full "check mine, then a friend's, then buy the
remainder" workflow in one call and returns a `tcgplayer_paste` field —
plain text formatted for TCGPlayer's **Mass Entry** tool. Paste it in and
let TCGPlayer's own optimizer pick the lowest-cost, fewest-seller
combination; that's a solved problem on their end and not something this
project re-implements.

DeckForge never places an order or touches your TCGPlayer account — there's
no TCGPlayer connector available (checked as of writing), and even if there
were, purchasing is something you'd do yourself, reviewing the cart before
paying.

## Multiple collections

Collections are stored by name under `~/.deckforge/collections/` — yours is
`default` unless you say otherwise. To build a purchase list for someone
else, just say who it's for when you paste their CSV (e.g. "this is my
friend Alex's collection") and Claude will store it under its own name so
it never overwrites yours. Use `collection_list` to see everything stored,
and `collection_delete` to remove one you no longer need.

## Notes / known limits

- Moxfield has no public *write* API, so there's no direct "push to
  Moxfield" — export produces Arena-format text (via `deck_export_arena` or
  the GUI's Export button, which also opens Moxfield's personal-decks page)
  that pastes into Moxfield's own importer instead, which is Moxfield's
  supported path anyway.
- `moxfield_fetch_deck` only works on decks that are public or unlisted (not
  private). If it fails, paste the deck's text export and use
  `import_decklist` (or the GUI's Import) instead.
- Prices from Scryfall are market snapshots, not live marketplace quotes.
  The GUI caches them per-card and only re-fetches on an explicit "Refresh
  prices" action.
- No automated test suite yet — everything so far has been verified by hand
  (curl + browser click-throughs). Treat this as an actively-developed
  personal tool, not a hardened one.
- The web backend and the MCP server both write the same deck/collection
  JSON files with no file locking between them; fine for one person using
  one client at a time, but simultaneous writes from both at the exact same
  instant could last-write-wins clobber each other.
