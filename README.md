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
│   │   └── app/             # (the GUI's REST API)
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

### Keeping your decks safe and on several machines

Set `DECKFORGE_HOME` to keep the deck data in a folder that a sync service
backs up — iCloud Drive, Dropbox, OneDrive — and point every machine at it:

```bash
export DECKFORGE_HOME="$HOME/Library/Mobile Documents/com~apple~CloudDocs/DeckForge"
```

Both halves have to see it: put it in the `env` of the MCP server's Claude
config (below) and in the shell that starts the GUI. Decks, collections,
orders, wishlists and version history move there; the Scryfall cache, the
Game Changers list and card images stay in `~/.deckforge` on each machine,
because sync services can corrupt a SQLite file and the images rebuild
themselves.

To move existing data, quit Claude and the GUI, then copy everything in
`~/.deckforge` except `cache.db`, `images/` and `game_changers.json` into
the new folder.

Edit from one machine at a time: two machines saving the same deck within
seconds of each other means one save wins (the other is still in the deck's
version history), and a sync service may leave a "conflicted copy" file
that shows up as an extra deck.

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

If you use `DECKFORGE_HOME`, add `"env": {"DECKFORGE_HOME": "/path/to/folder"}`
next to `"args"` (or pass `-e DECKFORGE_HOME=/path/to/folder` to
`claude mcp add`). The GUI that Claude opens with `open_web_gui` inherits it.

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
a "Built in paper" toggle per deck (see *Decks you have already built*
below), and a version history per deck. Use it side by side with Claude:
edits either of you makes show up for the other, since both read and write
the same data.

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
- "Help me build a Commander deck around Baral, Chief of Compliance"
- "Import this deck: https://moxfield.com/decks/<id>"
- "Tag my Nelly Borca deck by theme"
- "My collection export is in ~/Downloads — import it" then
  "What do I still need to buy for Nelly Borca?"
- "My friend Alex shared his collection: https://moxfield.com/collection/<id>
  — import it as his" then "Build a purchase plan for Nelly Borca: check
  mine first, then Alex's, then buy the rest"
- "Mark Nelly Borca as built in paper"
- "Export my Nelly Borca deck so I can paste it into Moxfield"
- "Open the deckforge GUI"

## Buying the rest on TCGPlayer

`purchase_plan` handles the full "check mine, then a friend's, then buy the
remainder" workflow in one call, and hands each half back in the shape it
actually gets used in:

- **The friend's list becomes a CSV** (default `~/Downloads`, override with
  `out_dir`), path returned as `friend_csv_path`. A friend needs a file they
  can open, sort and tick off, not a paste blob. Both halves are priced.
- **The buy list goes to your clipboard**, ready to paste into TCGPlayer's
  **Mass Entry** tool at `tcgplayer_url`. `clipboard_copied` reports whether
  that worked (it's best-effort and fails quietly on a headless box), and
  `tcgplayer_paste` is returned either way.

Let TCGPlayer's own optimizer pick the lowest-cost, fewest-seller
combination; that's a solved problem on their end and not something this
project re-implements.

Mass Entry matches on the typed card name, which can miss for a set too new
for its index or a name with an accent in it. Two fields cover that:
`non_ascii_names` flags lines to watch **before** you paste, and
`tcgplayer_share_url` is a link that prefills the cart by TCGPlayer product
id, skipping name matching entirely. Use the link as a fallback, not the
default — a product id names one specific printing, so it pins the cart to
whatever printing Scryfall resolved and gives up the cheapest-seller
optimization. `tcgplayer_share_omitted` names any card with no product id.

Planning covers the **mainboard only**. A Commander deck has no sideboard,
so what Moxfield stores there is a maybeboard — cards you're considering,
not cards you mean to buy. Pass `include_sideboard=True` for a 60-card
format.

DeckForge never places an order or touches your TCGPlayer account — there's
no TCGPlayer connector available (checked as of writing), and even if there
were, purchasing is something you'd do yourself, reviewing the cart before
paying.

## A token box for all your decks

`deck_tokens` lists every distinct token and emblem your saved decks can
make, one row each, for building a single shared token box. The list comes
from Scryfall, which links each card to the tokens it makes. Printings of
the same token collapse into one row. Tokens that share a name but differ
in size, color or text (a 1/1 flying Spirit and a 3/1 one) get separate
rows, because they're different cards in the box. Each row says which cards
in which decks make it.

To find out what you already have, scan your tokens into your Moxfield
collection, pull it, and run `deck_tokens` again. Owned tokens are matched
by exact printing, never by name, since "Starscape Cleric" is both a card and
a token. Each row comes back `have`, `missing`, or `check` (you own
something with that name but DeckForge can't tell which printing, which
happens with a CSV that has no collector numbers).

For what's missing, it finds the cheapest paper printing on TCGplayer and
returns a link that fills a cart with one of each (`tcgplayer_share_url`).
Some tokens only came in Commander decks and have no TCGplayer product id.
Those are listed under `no_product_id` for searching by hand. The full
checklist is written to `~/Downloads/token_box_<date>.csv`.

Scryfall limits how fast it can be queried, so the tool waits between
requests and a full run takes about a minute. If Scryfall still pushes back,
the tool stops and says the list is incomplete instead of retrying.

## Tracking what you ordered

TCGplayer splits one cart into an order per seller, so one buy can mean 25+
packages, most with no tracking number. The reliable signal that one arrived
is its cards turning up in your collection, so that is what DeckForge checks.

1. **Right after ordering**, give Claude your order history page
   (`store.tcgplayer.com/myaccount/orderhistory`, every page of it) and
   ask it to record the orders. `order_import_tcgplayer` stores them as a
   batch, together with a snapshot of your collection as it is right then.
2. **As mail comes in**, log the cards in your Moxfield collection.
3. **Ask "what's arrived?"** `order_status` re-pulls your collection and
   matches every copy gained since the snapshot to an order. Each order is
   arrived, partial or outstanding, and the report leads with what arrived
   since the last check.

The snapshot is why a card you already owned a copy of doesn't show up
as arrived. It's also why the orders should be recorded before you log
any of them.

It also reports cards you gained that weren't in any order (a friend's,
a local buy, a typo), and cards you now have fewer of than at the snapshot
(usually a row deleted by accident while logging).

While orders are outstanding, `purchase_plan` lists their cards under
`on_order`, naming the seller, and leaves them off both the friend's list
and the TCGplayer paste.

Batches live in `~/.deckforge/orders/<batch>.json`. `order_list` shows them
and `order_delete` removes one once it's done. DeckForge only ever reads
text you give it and never contacts TCGplayer.

## Version history

Every change to a deck is kept. Each save, from the GUI, from Claude, from an
import or a Moxfield sync, becomes a version under
`~/.deckforge/history/<deck>/`, so a bad retag or an import that went wrong
can always be undone.

- **In the GUI**, the deck page's **History** button lists the versions,
  shows what restoring one would change (cards added, cut and re-counted),
  and restores it. You can also name the current version as a checkpoint.
- **Through Claude**: "what changed in Nelly Borca since yesterday?",
  "undo what you just did", "save a checkpoint before we rebuild".
  The tools are `deck_history`, `deck_diff`, `deck_restore` and
  `deck_checkpoint`.

Edits from one writer close together (autosaves a few seconds apart, or
several Claude saves in one task) fold into one version until there's a
10-minute pause, capped at an hour, so the list stays readable. Imports,
syncs and restores always get a version of their own. A restore is saved as
a new version, so it can be undone too. It doesn't roll back suggested
swaps or the Moxfield link.

The newest 100 versions of each deck are kept, plus every named checkpoint.
Deleting a deck keeps its history aside, so it can be restored by name; a
new deck reusing the name starts a fresh history. A deck saved before this
feature existed gets its old state recorded on its first edit.

## Multiple collections

Collections are stored by name under `~/.deckforge/collections/` — yours is
`default` unless you say otherwise. Two ways in:

- **A Moxfield CSV export** → `collection_import_csv`. Give it `csv_path`
  (the file on disk), not the file's contents — a few thousand rows pasted
  through a tool call is how rows get silently dropped. It returns
  `rows_parsed` so you can check it against the file's line count.
- **A shared Moxfield collection link** (`moxfield.com/collection/<id>`) →
  `moxfield_fetch_collection`, no CSV needed. Works only for collections the
  owner has shared publicly; a private one errors, and the answer then is to
  ask them for a CSV. It walks every page (Moxfield serves 100 rows at a
  time) and returns `rows_fetched` next to Moxfield's own `rows_reported`.

To build a purchase list for someone else, say who it's for and Claude
stores it under its own name (`friend_alex`) so it never overwrites yours.
Use `collection_list` to see everything stored, and `collection_delete` to
remove one.

## Decks you have already built

A card sleeved in a deck sitting on your shelf isn't available for the next
one. Mark a deck `assembled` — via the GUI's "Built in paper" toggle, or by
asking Claude — and purchase planning stops counting its cards as free.
They come back under `committed_elsewhere`, naming the decks holding them,
because "your Rogue's Passage is in Nelly Borca" is something you can act on
by unbuilding a deck instead of buying a card.

The deck being planned never counts against itself, basic lands are never
treated as committed, and only *your* collection shrinks this way — a
friend's copies are unaffected by what you've built. Pass
`account_for_assembled=False` for the plain collection-only comparison.

Without this, planning a second deck silently under-buys: on one real deck
the gap was 10 cards and $104, including a Rhystic Study that was already
sleeved in another deck.

## Tests

```bash
tests/run.sh
```

That is the whole command. It runs the suite twice, once under each venv,
and is green only if both passes are.

Why twice: `deckforge_mcp/venv` has `mcp` but not `fastapi`, and
`deckforge_web/backend/venv` has `fastapi` but not `mcp`. Tests skip what
their interpreter cannot import, so either venv alone silently runs about
two-thirds of the suite. Anything else you pass is handed to pytest:

```bash
tests/run.sh -m "not prefix_proof"   # skip the slow git-export proofs (~30s)
tests/run.sh -k purchase             # one area
tests/run.sh -x -vv                  # stop at the first failure, verbosely
```

Install the test dependency into whichever venv you created — it is in both
requirements files:

```bash
deckforge_mcp/venv/bin/python3 -m pip install -r deckforge_mcp/requirements.txt
deckforge_web/backend/venv/bin/python3 -m pip install -r deckforge_web/backend/requirements.txt
```

### What it covers

247 tests over the Python side: CSV collection import, decklist text parsing,
deck save/tag round-trips, the Moxfield deck and collection importers,
Scryfall lookups, purchase lists and purchase planning, order tracking, token lists, deck
version history, and the web backend's deck routes. Each of the nine bugs fixed so far has a regression
test named after the commit that fixed it.

Two things are guaranteed by `tests/conftest.py` rather than left to each
test to remember:

- **Your real deck box is never touched.** `HOME` is redirected to a
  throwaway directory *before* any project module is imported, because
  `deckforge_shared.storage` resolves `~/.deckforge` at import time. The
  conftest then hard-asserts `DECKS_DIR` landed inside that temp directory,
  and re-asserts it before every single test. If the redirect ever fails,
  collection dies and no test runs.
- **Nothing reaches the network.** Scryfall and Moxfield are stubbed at
  `requests.sessions.Session.request`, the one choke point every `requests`
  call funnels through. An unstubbed call raises `ConnectionError` exactly
  as it would with the cable unplugged, so the suite passes offline and the
  code's own graceful-degradation paths are genuinely exercised.

### Proving the tests can fail

A regression test that would also pass against the bug it names is a green
tick that means nothing. `tests/test_prefix_proof.py` closes that hole: for
each of the nine fixes it exports the tree as it stood at `<fix>^` with
`git archive`, replays an equivalent scenario against it in a subprocess
(`tests/prefix_probe.py`), and asserts the old code really does exhibit the
bug — no `Commander` section, 0 of 102 tags surviving a re-import, a card
sleeved in a built deck counted as free, and so on. It then asserts the
current tree does not. It also checks every fix commit is named by some
other test file, so no regression is covered by the proof alone.

This needs git history, so it skips (loudly, naming what is missing) on a
shallow clone.

## Notes / known limits

- Moxfield has no public *write* API, so there's no direct "push to
  Moxfield" — export (via `deck_export_arena` or the GUI's Export button,
  which also opens Moxfield's personal-decks page) produces text you paste
  into Moxfield's own importer, which is their supported path anyway. It
  defaults to Moxfield format: a commander deck gets its own `Commander`
  section, so the importer assigns the commander instead of dumping all 100
  cards into the maindeck. Pass `fmt="arena"` for plain `Deck`/`Sideboard`
  blocks.
- `moxfield_fetch_deck` only works on decks that are public or unlisted (not
  private). If it fails, paste the deck's text export and use
  `import_decklist` (or the GUI's Import) instead. Note the URL shape:
  `/decks/` is a deck, `/collection/` is a collection and needs
  `moxfield_fetch_collection` instead.
- Re-importing over a deck you already have **keeps** its theme, its
  `assembled` flag, and its per-card tags (matched by card name, not list
  order, so a reshuffled import can't scramble them). The import reports
  what it preserved, what it dropped, and what arrived untagged.
- Cards are matched by name only, never by printing — any Sol Ring covers a
  Sol Ring. Prices come from Scryfall's default printing for a name, so a
  card with several printings may be quoted higher than the cheapest one you
  could actually buy.
- Prices from Scryfall are market snapshots, not live marketplace quotes.
  The GUI caches them per-card and only re-fetches on an explicit "Refresh
  prices" action.
- The test suite (see **Tests** above) covers the Python side only. The
  frontend has no tests at all — no vitest, no component or end-to-end
  coverage — so everything the browser does is still verified by hand.
  Treat this as an actively-developed personal tool, not a hardened one.
- Three tests in `tests/test_web_backend.py` need `fastapi` **and** `mcp` in
  the same interpreter — they check that the web routes and the MCP tools
  agree on what an omitted field means in a shared deck file. Neither venv
  has both, so those three skip in both passes and effectively never run.
  To close that gap, install one into the other's venv, e.g.
  `deckforge_mcp/venv/bin/python3 -m pip install fastapi`.
- The web backend and the MCP server both write the same deck/collection
  JSON files with no file locking between them; fine for one person using
  one client at a time, but simultaneous writes from both at the exact same
  instant could last-write-wins clobber each other.
