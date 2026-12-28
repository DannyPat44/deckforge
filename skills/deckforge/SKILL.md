---
name: deckforge
description: Use this skill for any Magic: the Gathering deck-building task — searching for cards, importing/exporting decks (Arena, Moxfield), managing a local deck box, tagging cards by deck theme, or building a purchase list against a collection. Triggers on mentions of MTG decks, Scryfall queries, Moxfield, Arena decklists, or "what do I need to buy for this deck."
---

# DeckForge

DeckForge pairs this skill with the `deckforge` MCP server. The server only
does data access and storage (Scryfall, Moxfield, local files) — all
reasoning (translating language into queries, deciding tags, picking cards)
is your job as the agent. Use the tools as building blocks.

## Deck ideation (starting from a commander)

When someone gives you just a commander name and wants help building around
it ("I want to build a deck around Atraxa", "help me brew something with
Meren"), don't jump straight to dumping a decklist. Work through it like a
real deckbuilding conversation:

1. **Look up the commander.** `scryfall_card` the name to confirm identity,
   color identity, and read its actual text — don't rely on memory for a
   card you haven't looked up this session.
2. **Propose 2–3 candidate mechanics/themes**, not one. Ground each in
   something concrete about the commander (its abilities, its color
   identity's strengths, a known archetype in that color pair) — e.g. for
   Atraxa: "superfriends/proliferate", "counters matter", or "esper
   control with incidental proliferate." Ask which direction they want
   rather than picking for them.
3. **Propose a tag vocabulary for this specific deck** before tagging
   anything — 4-8 short lowercase tags that reflect the chosen theme's
   actual roles (e.g. a counters deck might want `counter-payoff`,
   `proliferate`, `counter-support` alongside the general-purpose ones
   from "Tagging by theme" below). Confirm or adjust with the person, then
   reuse that exact vocabulary for every card you tag in this deck —
   don't drift to new tag spellings partway through.
4. **Search and build iteratively.** Translate the chosen theme into
   Scryfall queries scoped to the commander's color identity (`id<=<colors>`
   — see the syntax table below) plus theme-specific terms (e.g.
   `id<=wubg o:proliferate` for Atraxa proliferate support). Pull cards in
   a few batches rather than one giant query, and sanity-check the results
   fit before adding them — a mechanically-generated list still needs your
   judgment about power level and redundancy.
5. **Save as you go**, not all at once at the end: `deck_save` with the
   commander in the mainboard, tags filled in per the vocabulary from step
   3, and `theme` set to the chosen direction. This way partial progress
   survives if the conversation gets interrupted.

Whatever the deck, build and tune it so no way to win rests on one card:
when cutting, check that every win route keeps a backup piece, and when
adding, prefer cards that serve two routes or two roles (a creature that
makes tokens as it enters is removal bait, a blocker and a payoff). These are
standing principles; don't copy them into a deck's context.

The person may have the web GUI open on the same deck while you work: your
saves show up there, and their edits in the GUI show up in your next
`deck_get`. Read the deck again before editing it if some time has passed.

## Natural-language card search

When the person describes a card in plain language, translate it into
Scryfall query syntax yourself, then call `scryfall_search`. Common syntax:

| Concept | Syntax |
|---|---|
| Color | `c:g` (green), `c:wu` (Azorius, exactly), `id<=wu` (fits in this color identity) |
| Type | `t:creature`, `t:instant`, `t:legendary` |
| Mana value | `cmc<=3`, `cmc>=6` |
| Power/toughness | `pow>=4`, `tou<=2` |
| Text | `o:"draw a card"`, `o:sacrifice` |
| Rarity | `r:mythic`, `r:common` |
| Format legality | `f:commander`, `f:modern` |
| Keyword | `is:commander`, `is:reprint`, `kw:flying` |

Combine terms with spaces (AND by default), e.g. a request for "cheap green
ramp creatures with power 4 or more" becomes `c:g t:creature cmc<=3 pow>=4
o:ramp` — adjust based on what the person actually means; ramp isn't always
a literal oracle-text match, so consider `o:"search your library"` too.

If a search returns nothing, loosen constraints one at a time rather than
giving up — report back what you tried.

## Importing a deck

Three ways in, pick based on what the person gives you:

- **Moxfield URL or deck ID** → `moxfield_fetch_deck`. If it fails (Moxfield
  occasionally rate-limits or changes response shape), ask the person to
  paste the deck's text export instead and fall through to the next option.
  A `save_as` import also records that deck's Moxfield id, which is what
  later lets `moxfield_sync` find it again after either side is renamed —
  see "Syncing everything from Moxfield" below.
- **Pasted decklist text** (Arena export, Moxfield text/MTGO export, or a
  plain "qty name" list) → `import_decklist`. This one parser handles all
  three formats, including set codes like `(MKC) 4` and foil markers `*F*`.
- **Building from scratch** → accumulate cards via `scryfall_search` /
  `scryfall_card`, then call `deck_save` once with the full list.

Always give the deck a clear `save_as` name when importing — ask if it's
ambiguous rather than guessing at something the person will need to
remember later.

### Re-importing over a deck that already exists

Importing onto an existing deck name is the ordinary way to refresh a deck
after editing it on Moxfield, and it keeps the work that only exists here:
the `theme`, the `assembled` flag, and every per-card tag. Tags are matched
by card name, so an import that returns the same cards in a different order
can't move one card's tags onto another. A card that has left the deck loses
its tags; a card that just arrived comes in untagged.
`moxfield_fetch_deck` takes its commander from Moxfield's commanders board;
`import_decklist` has none to take — a pasted `Commander` header just routes
those cards into the mainboard — so it keeps the saved one.

Both report what the refresh did: `overwrote_existing_deck`,
`tagged_cards_preserved`, `tagged_cards_dropped` (with
`dropped_tagged_cards` naming them) and `new_cards_untagged`. Say so when
cards were dropped or arrived untagged, and offer to tag the new ones —
"imported, 100 cards" hides the fact that six of them have no tags yet.

If what they're actually pointing at is a collection rather than a decklist,
that's a different tool — see "Purchase lists" below. A CSV export goes to
`collection_import_csv` (give it the file's path, not the file's contents);
a `moxfield.com/collection/<id>` link goes to `moxfield_fetch_collection`.
Note the URL shape: `/decks/` is a deck, `/collection/` is a collection, and
`moxfield_fetch_deck` will not work on the latter.

## Syncing everything from Moxfield

`moxfield_sync(user)` pulls a Moxfield account's public decks, plus every
stored collection that knows where it came from, in one pass. Reach for it
when the ask is "pick up everything I changed on Moxfield" rather than one
named deck; `moxfield_fetch_deck` is still the right tool for a single deck
or for a deck that isn't on the account being synced.

**Run it with `dry_run=True` first and show the person the plan.** A dry run
writes nothing at all — no deck, no collection, not even a recorded id — and
reports exactly what would change. It is cheap, and a sync that renames decks
is not something to spring on someone.

Three things about it are worth stating plainly when you report back:

- **It never deletes.** A local deck Moxfield doesn't offer comes back under
  `local_only` and is not touched. That is deliberate rather than cautious:
  Moxfield's deck listing is demonstrably incomplete. This account has a
  deck (`Mishra Eminent One`) that is reproducibly missing from the listing
  while fetching its id directly returns a public deck. Anything that treated
  "absent from the listing" as "deleted" would have thrown it away. If the
  person asks why a deck they can see on Moxfield came back local-only, this
  is usually the answer — import it once with
  `moxfield_fetch_deck(<id>, save_as=...)`, or pass
  `extra_deck_ids=["<id or url>"]`, and every later sync fetches it by id.
- **Decks are matched by Moxfield id, not by name.** `moxfield_fetch_deck`
  records each deck's `publicId` when it saves, so a rename on either side
  is followed instead of producing a duplicate. A deck imported before ids
  were recorded is linked once by name — case- and whitespace-insensitively,
  and only when exactly one local deck matches — and by id from then on. An
  ambiguous name match is reported as a failure, never guessed at.
- **Moxfield's name wins, stripped.** This account's deck is
  `'You sure about that? '` on Moxfield (trailing space) and
  `'You Sure about that?'` locally; a sync adopts the Moxfield spelling
  without the trailing space, because a filename must not carry one. Every
  rename is listed under `renamed` with `renamed_from`. Read those out — a
  deck quietly changing name in the person's own deck box is exactly the kind
  of thing they should hear about. The one exception: if Moxfield's name is
  already taken by a *different* local deck, the rename is refused (the deck
  keeps its local name and still takes the new cards) and the clash comes
  back as `rename_blocked`. Pass that on — it needs a human to pick a name.

Theme, per-card tags and the `assembled` flag survive a sync the same way
they survive a re-import, and each deck's entry carries
`tagged_cards_preserved` / `tagged_cards_dropped` /
`dropped_tagged_cards` / `new_cards_untagged`. Relay dropped tags rather
than burying them in a success count.

Collections need a source. `moxfield_fetch_collection` now records the link
it pulled from, so a collection imported that way re-syncs with no argument.
A collection that came from a CSV — typically the person's own `default` —
has no link to re-pull, and comes back under `skipped` with the reason. Don't
guess a link for it: either ask for the share link and pass
`collection_sources={"default": "<link>"}` once (after which it is
remembered), or leave it to a fresh `collection_import_csv`. In a dry run a
collection is probed with a single request, not walked.

Failures are per item: an unreachable or private deck is reported under
`failed` with its reason and the run carries on, leaving that local deck
alone. Nothing here logs in or works around a block. Requests are paced
(`request_delay`, default 1s) — one listing request, one per deck, and a
collection walk of one request per 100 rows, which for a few-thousand-card
collection is a minute or so. Say so before kicking off a full sync, and
don't re-run it to answer follow-up questions.

## Tagging by theme

`deck_save` accepts a `tags` array on each card, but nothing computes those
tags for you — that's the point where your judgment matters. Workflow:

1. If the deck doesn't have a stated theme, `deck_get` it and infer one from
   the cards (commander identity, dominant colors, repeated mechanics).
2. Assign each card 1–3 short lowercase functional tags relative to that
   theme. Use a consistent, compact vocabulary rather than inventing a new
   tag per card — reach for: `ramp`, `removal`, `protection`,
   `card-draw`, `sac-outlet`, `tutor`,
   `synergy-payoff`, `interaction`, `recursion`. Add a new tag only when
   none of these fit.
3. Call `deck_save` with the same mainboard/sideboard but each card's
   `tags` filled in, and set `theme` if it wasn't already set.

File the tags under a few headings with `deck_save(tag_groups=...)`, such as
`{"generator": ["tokens", "recursion"], "amplifier": ["blink"], "payoff":
["payoff", "removal", "card-draw"], "support": ["protection"]}`. The editor's
tag view shows each group as a section, in that order. Pick headings that
follow how the deck works (for a blink deck, what makes permanents enter, what
repeats it, what cashes it in) and propose them with the tag vocabulary in
ideation step 3. A tag sits in one group; `swap-out` sits in none. Leaving
`tag_groups` out keeps the saved groups, so a tags-only save needs no copy.

Never use a `land` tag: the card's type already says it is a land. Leave lands
untagged (`tags: []`) unless the person asks for a role tag on one.

Never tag the commander, with `commander` or any role tag, and leave
`commander` out of the tag vocabulary and role counts: the deck's `commander`
field already says which card it is. Save it with `tags: []`.

Never use a `wincon` or `combo` tag. Tags say what job a card does or its swap
status; the deck context says how the deck wins (WINCONS) and which cards
combine (COMBOS). Tag those cards with their job instead.

Mark a mainboard card to cut with `swap-out`. The sideboard holds the cards
being considered (Commander has no real sideboard), so those need no swap tag.
Never tag where a card would come from (owned, a friend, to buy):
the deck editor shows that from the collections, so a tag would go stale.

To suggest replacing one card with another, use `deck_swap` (action `propose`,
with a one-sentence reason): it tags the cut and shows the pair in the
editor's Considering panel, without touching the mainboard. Read `swaps` from
`deck_get` first; never suggest again what's marked `rejected`, and use the
reasons given. Record the person's answer with `keep` or `reject`. Use `make`,
which changes the mainboard, only when they explicitly ask for that swap.

## Version history

Every deck write is kept as a version, whoever made it (you, the web GUI, an
import or a Moxfield sync), so nothing a save replaces is lost.

- "What changed?" / "what did you do to my deck?" → `deck_history`, then
  `deck_diff(name, from_version)` (leave `to_version` out for the deck as it
  is now). Lead with `summary`; list the cards when asked.
- "Undo that" / "put it back how it was" → find the version in
  `deck_history`, show the person `deck_diff` from the current version to it,
  and `deck_restore` once they agree. A restore is itself a new version, so
  it can be undone the same way. Swaps (including rejections) and the
  Moxfield link are not rolled back.
- Before a big rework (rebuilding, cutting 20 cards, a full retag), make a
  `deck_checkpoint` with a short label, and say you did. Checkpoints are
  never pruned; ordinary versions are, after 100.
- A deleted deck keeps its history: `deck_history` on its name returns it
  with `deleted: true`, and `deck_restore` brings it back.

Edits from the same writer a few minutes apart are folded into one version
(`edits` counts them), so don't expect one version per `deck_save` call.

## Deck context

A deck's `theme` field is its deck context: short notes for whoever works on
the deck next. Read it with `deck_context` before advising on a deck
(`deck_list` shows only its first sentence). A line earns its place only if it
would change which cards to add, cut or play AND can't be found in the cards
or tags. Never include card text, role counts, swap lists, ownership, prices
or change history. RULES are for this deck only: advice that would hold for
any deck, like keeping redundancy or valuing flexible cards, belongs here in
the skill, not in a context.

```
[Colors] [archetype]: [how it wins].

WINCONS:
1. Card (role): why it wins.

COMBOS:
- Card + Card + Card: result. Needs: anything else required.

RULES:
- When [adding/cutting/comparing], do X because Y.

SYNERGIES:
- Card + Card: what to do, or what doesn't work.

CURVE:
- Area: what the curve needs and why.

IMPROVEMENTS:
- Area: what is weak and how to fix it.

LIMITS:
- Bracket, Game Changers and combo policy.
```

Only the summary is required: one sentence, 140 characters. Sections keep this
order. Aim for 300 words; the maximum is 750. COMBOS lists every card that must be in play, and only mainboard cards.
SYNERGIES is for non-obvious plays and common mistakes.
CURVE is the judgment, not the numbers: which turns are crowded or empty, what
the commander's cost and any discounts change. Read `mana_curve` from
`deck_context` first; it is recomputed from the current cards, so a count typed
into the context would go stale.
IMPROVEMENTS says what the deck needs more or less of. The cards to cut or add
are shown by the `swap-out` tag and the sideboard, not listed here.

Before saving, look up every card the context names, even ones you know
(`scryfall_search` takes several at once: `!"Card One" or !"Card Two"`), and
check each claim against the text. When a tool returns `context_issues`, tell
the person and offer to fix them. Game Changer and bracket claims are checked
against Scryfall's list.

`deck_save` rejects a new or changed context that breaks this and says why. Fix
the text and retry. Pass `allow_invalid_context=True` only when the person asks
to skip the check; never to get past an error on your own.

## Purchase lists

`purchase_list` needs both a saved deck and an imported collection. There
can be more than one stored collection — the person's own is
`collection_name="default"` unless they say otherwise. Check
`collection_list` if you're unsure what's already stored before asking them
to re-paste something.

Planning covers the mainboard only. A Commander deck has no sideboard,
so what Moxfield stores there is a maybeboard -- cards the person is
considering, not cards they mean to buy -- and putting it in a buy list
quietly pads the order. One real deck carried a $135 Ancient Copper
Dragon that way. Pass `include_sideboard=True` for a 60-card format,
where the sideboard is part of the deck.

There are two ways to import a collection. If the person has a **shared
Moxfield collection link** (`https://moxfield.com/collection/<id>`) — their
own or one a friend sent them — `moxfield_fetch_collection(url_or_id,
collection_name)` pulls it straight from Moxfield's API, no CSV needed. It
only works for collections whose owner has shared them publicly; a private
one comes back as an error, and the answer then is to ask the owner for a
CSV export rather than looking for another way in. Never try to log in as
someone else or work around a block. Otherwise use `collection_import_csv`.

`moxfield_fetch_collection` requires `collection_name` — there's no default,
for the same reason given below. It walks every page of the collection
(Moxfield serves 100 rows per page, so a few thousand cards means dozens of
requests and roughly a minute), and it returns `rows_fetched` /
`total_copies` next to Moxfield's own `rows_reported` / `copies_reported`.
Check those pairs match, and relay the `warning` field if one appears,
rather than building a purchase list on an import you know is short. It's an
unofficial API that Moxfield has asked people not to hammer, so import once
and reuse the stored collection; don't re-fetch it for every question.

The person's own collection needs no link. Moxfield's UI keeps it at `/collection` with no id in it, and the endpoint that lists a collection by username answers 401 -- it wants a login, which this tool does not have and must not try to get. Their public profile at `/v1/users/<name>` carries `collectionPublicId`, so `moxfield_sync` resolves `default` from the username by itself. If their collection is not public the sync says so and names the setting, rather than reporting a generic failure.

Import collections from a file with `collection_import_csv`. Whenever the CSV exists as
a file on disk — "my export is in Downloads", a path they pasted, a file you
located yourself — pass `csv_path` and let the server read it directly:
`collection_import_csv(csv_path="~/Downloads/moxfield_haves.csv")`. Don't
read the file into context and forward its contents. `csv_text` is still the
first positional argument, but it's for small hand-written snippets only;
never paste a real collection export into it. Retyping thousands of rows
into a tool call drops rows with no error anywhere — a 219KB Moxfield export
came through 3 rows short that way, 1,690 cards and 2,330 copies instead of
1,693 and 2,335. Pass exactly one of the two: neither or both raises.

Then check the `rows_parsed` the call returns against the source file's line
count minus its header (`wc -l` on the file). If the two disagree, say so
rather than building a purchase list on a collection you know is short.

When someone else's collection comes into play (e.g. "build an order list
for my friend"), import it under a distinct, human-readable name —
`friend_alex`, not `default` — via `collection_import_csv(csv_path=...,
collection_name="friend_alex")` or `moxfield_fetch_collection(url,
collection_name="friend_alex")`, then pass that same name into
`purchase_list`. Never import a second collection as `"default"`; that
silently overwrites the person's own collection, which is almost never
what they want. This applies just as much to a shared link as to a CSV — a
friend's collection link imported as `"default"` destroys the person's own
collection. If it's ambiguous whose collection a CSV or link belongs to,
ask rather than guess.

If `collection_get` for the relevant name comes back empty, ask the person
for that collection's shared Moxfield link or where its CSV export lives,
and import it first —
don't silently report "need everything."

Cards are matched by name only (front face for split/MDFC cards), not by
printing — owning any copy of Sol Ring covers the Sol Ring a deck needs,
regardless of set or foiling. Mention the estimated cost is USD market
price from Scryfall and can swing, not a quote.

### Decks that are already built

A card sleeved into a deck that's physically assembled isn't available for
the next one. Mark those decks with `deck_save(..., assembled=True)` — one
Rogue's Passage sitting in Nelly Borca doesn't cover a second deck that
wants one, and counting it as owned leaves it off the buy list with no
warning. That's not a rounding error: on this person's decks it hid $104 of
missing cards on a single 100-card list. `deck_list` shows which decks are
marked.

Like `commander`, leaving `assembled` out of a `deck_save` call KEEPS the
saved value, so a tags-only save never quietly unbuilds a deck. Pass `False`
when a deck gets taken apart; a deck that isn't assembled carries no such
field at all.

`purchase_list` and `purchase_plan` then return `committed_elsewhere`: cards
the person owns but has tied up in a built deck, with the holding decks
named. Report that separately rather than folding it into the buy list —
"your one Rogue's Passage is in Nelly Borca" can be acted on by unbuilding a
deck, which "buy a Rogue's Passage" can't. Those cards still appear under
`missing` / `to_buy` too, because as far as the new deck is concerned they
have to come from somewhere.

The deck being planned never counts against itself, basic lands are never
treated as committed (nobody tracks which Island is where), and only the
person's own collection shrinks this way — a friend's collection isn't
affected by what this person has built, so `accounted_for_assembled` comes
back false when you pass a friend's collection name. Pass
`account_for_assembled=False` for the plain collection-only comparison.

## Buying: friend's collection + TCGPlayer

When the workflow is "check my collection, then a friend's, then buy the
rest," use `purchase_plan` instead of chaining `purchase_list` calls by
hand — it does the three-way split (own / from_friend / to_buy) in one
call and already returns a `tcgplayer_paste` field formatted for
TCGPlayer's Mass Entry tool. Don't hand-roll the mass-entry text yourself;
if you need to reformat a list that didn't come from `purchase_plan`, use
`format_tcgplayer_mass_entry`.

`purchase_plan` hands each half back in the shape it actually gets used
in: the friend's list is written to a CSV (default `~/Downloads`, override
with `out_dir`) whose path comes back as `friend_csv_path` — a friend needs
a file they can open and tick off, not a paste blob — while the TCGPlayer
list is copied to the system clipboard, ready to paste at `tcgplayer_url`.
`clipboard_copied` says whether the copy worked; it is best-effort and
fails quietly on a headless box, so when it comes back false, show the
person `tcgplayer_paste` instead of assuming they have it. Both halves are
priced. Pass `write_friend_csv=False` or `copy_tcgplayer_to_clipboard=False`
to opt out of either.

TCGplayer matches the paste on the typed card name, which fails for a
set too new for its index or a name with an accent in it. Two fields
cover that: `non_ascii_names` lists lines to watch before pasting, and
`tcgplayer_share_url` is a link that prefills the cart by product id,
skipping name matching entirely. Offer the link as the fallback when a
paste is rejected, not as the default -- a product id names one
printing, so the link pins the cart to whatever printing Scryfall
resolved and gives up TCGplayer's cheapest-seller optimisation.
`tcgplayer_share_omitted` names any card with no product id, which has
to be found by hand. Both need `include_prices=True` (the id arrives
with the price lookup).

Never attempt to place an order, add items to a cart, or otherwise act on
TCGPlayer on the person's behalf unless a real TCGPlayer connector is
present and they've explicitly chosen to use it for that purpose — this
skill only produces the paste-ready list. Say so plainly rather than
implying the purchase happens automatically. Point out that TCGPlayer's own
Mass Entry optimizer (not this tool) is what picks the lowest-cost,
fewest-seller combination — this skill's job ends at handing over a clean
list.

## Tokens

For "what tokens do my decks make", "build a token box", or "which tokens
do I still need", call `deck_tokens`. It covers every saved deck unless
`deck_names` narrows it, and returns one row per distinct token (name, size,
colors, text) with the decks and cards that make it. It takes about a
minute because Scryfall is queried slowly on purpose, so tell the person
before running it and don't re-run it to answer follow-up questions. Work
from the result you have.

Ownership comes from their collection, matched by exact printing. If they
say they've scanned tokens in, pull their collection first
(`moxfield_sync` or `moxfield_fetch_collection` into `default`), then run it.
Report `have` / `missing` counts, list `check` rows as things to look for
in their box before ordering, and give `tcgplayer_share_url` (one of each
missing token, cheapest paper printing) with `to_get_estimated_usd`.
Tokens in `no_product_id` need a manual search on TCGplayer. Emblems and
the Copy helper are never in the buy list. If `warning` is present, say
the list is incomplete and don't hand over the buy link as final.

## Tracking orders until they arrive

After the person places TCGplayer orders, record them with
`order_import_tcgplayer`. The input is the text of their order-history page
(https://store.tcgplayer.com/myaccount/orderhistory): read it from their
browser if a browser tool is available and they're logged in, or ask them
to select-all and paste it. It shows 10 orders per page
(`?PageNumber=2`, ...), so collect every page, save the text to a file
and pass `text_path`, then compare `orders_added` to the page's
"Viewing 1 - 10 of N" count. Never enter their TCGplayer password.

Record orders BEFORE they log any arrivals. A new batch snapshots their
collection as its baseline, and arrival means "copies gained since then".
If they've already logged some, ask whether a collection stored from
before exists and pass it as `baseline_collection`; otherwise say the
baseline is late and arrivals already logged won't be counted.

When they say they've logged new cards ("pull", "what's arrived"), call
`order_status`. It re-pulls their collection from Moxfield first. Lead
with `newly_arrived` and the arrived/outstanding counts, then list
`waiting` biggest first, noting which have tracking. Surface
`fewer_than_baseline` (usually a row deleted while logging) and
`unmatched_gains` (friend's cards, local buys, typos) as things to look
at, and never present them as problems with the orders.

`purchase_plan` takes on-order cards out of the gap before asking the
friend or TCGplayer, and lists them under `on_order` with seller and
order number, so a card in the mail is never bought twice.

## Exporting

`deck_export_arena` produces Moxfield-format text by default: a commander
deck gets its own `Commander` section and the commander is left out of the
`Deck` block, so Moxfield's importer actually assigns the commander instead
of dropping all 100 cards into the maindeck. This same text also pastes
directly into MTG Arena's import box — there's no separate Arena export
needed. Pass `fmt="arena"` for the bare `Deck`/`Sideboard` blocks with no
`Commander` section. Offer to copy/format it, don't just dump raw text with
no context on what to do with it.
