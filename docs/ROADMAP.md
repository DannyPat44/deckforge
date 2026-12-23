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
7. **Play and simulation**: playtest a deck without sleeving it up, on top
   of [Forge](https://github.com/Card-Forge/forge), an open-source Java
   rules engine with AI opponents (Moxgate, a browser MTG simulator, is
   built on it). In order: goldfish draws and opening hands, then games
   against Forge's AI, then many headless AI games per deck to estimate win
   rate and how often the deck's combos and wincons come together. Results
   feed the deck context, the game companion's win rates, and swap
   proposals ("this cut lost N% of simulated games").

   A quick first step needs no Forge install: Moxgate's
   [Challenge Links](https://www.moxgate.com/developer/challenge-link/)
   (spec v1.2) open a deck in the browser for a rules-enforced game against
   Forge's AI or a friend, with no account or API key. The deck goes in the
   URL as text (`dt`) or zlib plus base64url (`d`), up to 16 KB.
   `GET /api/play/result?t=<ticket>` returns the signed outcome, reason and
   turn (60 polls a minute per IP, 20 results kept per ticket for 30 days),
   which could feed the game log. Moxgate has no REST API yet (planned),
   no analysis endpoints, and runs a game only when someone plays it in a
   browser, so automated simulation still means running Forge ourselves.
   Read its terms before relying on it; they could not be fetched.

## Open questions

- **How to use Forge.** Forge is GPLv3 and this repository has no license
  yet. Running Forge as a separate process (export a deck, launch a headless
  match, read the result) keeps the codebases apart; linking or bundling
  its code would bring DeckForge under GPLv3. Leaning: a separate process,
  and pick this repository's license before starting. Forge also needs Java
  17 or later wherever simulations run.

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
