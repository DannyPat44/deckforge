# DeckForge roadmap: from a local tool to a hosted app for a few friends

## Where this is going

One hosted DeckForge that a small, invited group uses from any device,
phone included:

- **A web app for working by hand**: browse and edit decks and collections.
- **A remote MCP connector for working with Claude.** Claude edits the same
  data, and a person and Claude can work on a deck at the same time.
- **Friends**: see each other's decks and collections, and offer trades
  through the app.
- **Card intake**: import from card-scanning apps and machines and from
  other files, and add cards by hand.
- **Sign-in with Google only**, limited to an allow-list of addresses while
  the app is in development.
- **Later, a game companion**: track each deck's win rate and follow games
  live, usable on a phone at the table.

## Decisions so far

- **No built-in Claude command bar.** It shelled out to the `claude` CLI on
  the local machine, which can't exist on a server, and would otherwise need
  a per-use API key. Claude reaches DeckForge through the MCP connector
  instead, from any Claude app. (Removed in phase 1.)
- **One shared deployment with accounts**, not one deployment per friend:
  separate deployments can't see each other's data.
- **The allow-list lives in configuration, never in the repo.** This
  repository is public, so the addresses go in a deployment secret (for
  example an `ALLOWED_EMAILS` environment variable).

## Phases

Each phase leaves the app working.

1. **Data safety now** (done in this PR): `DECKFORGE_HOME` puts the deck
   data in a synced folder; caches stay local. The command bar is removed.
2. **Database for several users**: replace the JSON files behind
   `deckforge_shared/storage.py` with Postgres tables. Every deck,
   collection, wishlist, order and history entry gets an owner. Add tables
   for trades. The app still runs locally, against that database, with one
   user.
3. **Accounts and hosting**: Google sign-in with the allow-list,
   permissions (edit your own data, view friends'), the GUI's API and the
   MCP server served over HTTP by one Python service, with the MCP side
   behind OAuth. Card images move to object storage.
4. **Friends and trades**: browse a friend's decks and collection, offer
   "my cards for yours", accept or decline, and have an accepted trade move
   the cards between the two collections.
5. **Card intake**: importers for scanner exports and other file formats,
   and a quick manual add.
6. **Game companion**: per-deck game log and win rate, then live game
   tracking (life totals, commander damage, turn order) designed for a
   phone first.

## Open questions

- **Backend language.** Amplify runs server code on Node.js only. Either
  keep the Python backend on another AWS service (Lambda or App Runner) next
  to Amplify's hosting, Postgres and sign-in, or rewrite it in TypeScript.
  Leaning: keep Python.
- **Where collections live.** Moxfield has no public write API, so trades
  can't update Moxfield. Leaning: DeckForge holds the collections, with
  Moxfield as an import source.
- **Which scanners and file formats** to support first.
- **The companion**: part of the web app (installable on a phone's home
  screen) or a separate app.
