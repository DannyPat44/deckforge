"""
TCGplayer order tracking: what was ordered, and which of it has arrived.

TCGplayer splits one cart into an order per seller, so a single buy turns
into dozens of packages, most of them shipped in a stamped envelope with no
tracking. The one reliable signal that a package arrived is its cards
turning up in the collection. So a batch of orders is stored alongside a
SNAPSHOT of the collection taken when the batch was recorded, and arrival is
measured as copies gained since that snapshot -- never as copies owned. A
second Counterspell on order says nothing when the collection already held
one before the order was placed.

Nothing here talks to TCGplayer. Order history sits behind a login this tool
does not have and must not try to get, so orders come in as the text of the
order-history page, copied by the person or read out of their own browser.

A batch lives in ~/.deckforge/orders/<batch>.json:

    {"batch", "created_at", "collection",
     "baseline": {card key: copies at snapshot time},
     "orders": [{"number", "date", "seller", "direct", "tracking", "eta",
                 "total", "items": [{"name", "set", "condition", "price",
                                     "qty", "sold_by"}]}],
     "last_checked_at", "last_states": {order number: state}}
"""

import json
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

from deckforge_shared.decklist_text import _primary_face
from deckforge_shared.storage import DATA_DIR, DEFAULT_COLLECTION

ORDERS_DIR = DATA_DIR / "orders"

ARRIVED = "arrived"
PARTIAL = "partial"
OUTSTANDING = "outstanding"


def order_card_key(name: object) -> str:
    """
    The key an ordered card is matched to a collection row by.

    Looser than storage._card_key on purpose, in three ways TCGplayer forces:
    its listings carry a printing suffix ("Dragon-Cursed Halls (Borderless)",
    "Thorin, Company's Leader (Extended Art)") that no collection row has, it
    puts a flavor name before the real one ("Orb of the Emissary -
    Alhammarret's Archive"), and it drops accents Moxfield keeps ("Gloin,
    Dwarf Emissary" against "Glóin, Dwarf Emissary"). Both sides go through
    this key, so the folding can't make one side match and the other not.
    """
    name = re.sub(r"\s*\([^)]*\)\s*$", "", str(name or ""))
    name = _primary_face(name).rsplit(" - ", 1)[-1]
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", name).strip().lower()


def _batch_path(batch: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(batch).strip())
    if not safe.strip("_"):
        raise ValueError(f"'{batch}' is not a usable batch name.")
    return ORDERS_DIR / f"{safe}.json"


def load_batch(batch: str) -> dict:
    path = _batch_path(batch)
    if not path.exists():
        raise FileNotFoundError(f"No order batch named '{batch}'. Use order_list() to see them.")
    return json.loads(path.read_text())


def save_batch(data: dict) -> None:
    ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    path = _batch_path(data["batch"])
    # Temp file then replace: a half-written batch would lose its baseline,
    # and the baseline cannot be rebuilt once more cards have been logged.
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def list_batches() -> list:
    """Every stored batch, oldest first."""
    if not ORDERS_DIR.exists():
        return []
    batches = [json.loads(p.read_text()) for p in ORDERS_DIR.glob("*.json")]
    return sorted(batches, key=lambda b: (b.get("created_at") or "", b["batch"]))


def delete_batch(batch: str) -> bool:
    path = _batch_path(batch)
    if not path.exists():
        return False
    path.unlink()
    return True


def collection_counts(entries: list) -> dict:
    """{order_card_key: total copies} for a stored collection's entries."""
    counts = {}
    for e in entries:
        key = order_card_key(e.get("name"))
        if key:
            counts[key] = counts.get(key, 0) + int(e.get("qty", 0) or 0)
    return counts


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------
# Parsing the order-history page
# ---------------------------------------------------------------------
# The page arrives in two layouts, depending on how it was copied: a
# browser's innerText puts tabs between table cells ("Condition: Near
# Mint\t$0.25\t1"), and text extraction or a select-all copy puts spaces.
# Collapsing every run of whitespace within a line, and dropping blank
# lines, makes the two identical before anything is matched.
_ITEM_RE = re.compile(
    r"([^\n]+)\n"                       # card name, printing suffix and all
    r"([^\n]+)\n"                       # set
    r"(?:Sold by ([^\n]+)\n)?"          # TCGplayer Direct names each item's seller
    r"Rarity: [^\n]*\n"
    r"Condition: (.+?) \$([\d,]+\.\d{2}) (\d+)"
)


def _normalize_page_text(text: str) -> str:
    lines = (re.sub(r"\s+", " ", line).strip() for line in str(text).splitlines())
    return "\n".join(line for line in lines if line)


def _money(value: str | None) -> float | None:
    return float(value.replace(",", "")) if value else None


def parse_order_history(text: str) -> dict:
    """
    Reads the orders out of the text of TCGplayer's order-history page
    (store.tcgplayer.com/myaccount/orderhistory) -- one page or several
    pasted together.

    Returns {"orders": [...], "warnings": [...]}. Every order's items are
    checked against the "Quantity" TCGplayer prints for it, and a shortfall
    is a warning naming the order: an order whose items didn't all parse
    would otherwise look like it had arrived once its visible cards did.
    """
    normalized = "\n" + _normalize_page_text(text)
    orders, warnings, seen = [], [], set()
    for chunk in re.split(r"\nORDER DATE\n", normalized)[1:]:
        number_match = re.search(r"(ORDER NUMBER|TCGPLAYER DIRECT #)\n(\S+)", chunk)
        if not number_match:
            warnings.append("Skipped an order with no order number: " + chunk[:80].replace("\n", " "))
            continue
        number = number_match.group(2)
        if number in seen:
            # The same page pasted twice, or pages that overlap.
            continue
        seen.add(number)

        date_text = re.sub(r"\s*CHANNEL.*", "", chunk.split("\n", 1)[0]).strip()
        try:
            date = datetime.strptime(date_text, "%B %d, %Y").date().isoformat()
        except ValueError:
            date = date_text

        seller = re.search(r"SHIPPED (?:AND SOLD )?BY\n([^\n]+)", chunk)
        tracking = re.search(r"SHIPPED WITH TRACKING:\n(\S+)", chunk)
        eta = re.search(r"est\. ?delivery by ([^)]+)\)", chunk)
        total = re.search(r"Total: \$([\d,]+\.\d{2})", chunk)
        quantity = re.search(r"Quantity: (\d+)", chunk)

        items = []
        block = re.split(r"ITEMS DETAILS PRICE QUANTITY\n", chunk, maxsplit=1)
        for m in _ITEM_RE.finditer(block[1] if len(block) > 1 else ""):
            items.append({
                "name": m.group(1).strip(),
                "set": m.group(2).strip(),
                "condition": m.group(4).strip(),
                "price": _money(m.group(5)),
                "qty": int(m.group(6)),
                "sold_by": (m.group(3) or "").strip() or None,
            })

        parsed_qty = sum(i["qty"] for i in items)
        if quantity and int(quantity.group(1)) != parsed_qty:
            warnings.append(
                f"Order {number}: TCGplayer lists {quantity.group(1)} cards but "
                f"{parsed_qty} were read. Check that order by hand."
            )

        orders.append({
            "number": number,
            "date": date,
            "seller": seller.group(1).strip() if seller else None,
            "direct": number_match.group(1) == "TCGPLAYER DIRECT #",
            "tracking": tracking.group(1) if tracking else None,
            "eta": eta.group(1).strip() if eta else None,
            "total": _money(total.group(1)) if total else None,
            "items": items,
        })
    return {"orders": orders, "warnings": warnings}


# ---------------------------------------------------------------------
# Arrival accounting
# ---------------------------------------------------------------------
def batch_status(batch: dict, current: dict) -> dict:
    """
    Lines a batch's orders up against the collection as it is now.

    current is collection_counts() of the collection today. Every copy gained
    since the batch's baseline is handed to an ordered item of that card, in
    the order the orders were recorded; an order is ARRIVED when all its
    copies are covered, PARTIAL when some are, OUTSTANDING when none are.

    When one card sits in two orders and only one copy has turned up, which
    package it came in is unknowable from the collection. The first order
    gets it, and "shared_cards" names every card in that position so the
    report can say so instead of stating a guess as a fact.

    Returns the per-order states plus two things the person should see:
    copies gained that match no order ("unmatched_gains" -- a friend's
    cards, a local-store buy, or a logging mistake) and cards the collection
    holds fewer of than at the baseline ("fewer_than_baseline" -- usually a
    row deleted by accident while logging).
    """
    baseline = batch.get("baseline") or {}
    pool = {k: q - baseline.get(k, 0) for k, q in current.items() if q > baseline.get(k, 0)}
    gained_total = sum(pool.values())

    ordered_in = {}
    for o in batch["orders"]:
        for item in o["items"]:
            ordered_in.setdefault(order_card_key(item["name"]), set()).add(o["number"])

    orders = []
    for o in batch["orders"]:
        received, missing = [], []
        for item in o["items"]:
            key = order_card_key(item["name"])
            got = min(item["qty"], pool.get(key, 0))
            if got:
                pool[key] -= got
                received.append({"name": item["name"], "qty": got})
            if item["qty"] - got:
                missing.append({"name": item["name"], "qty": item["qty"] - got})
        state = OUTSTANDING if not received else PARTIAL if missing else ARRIVED
        orders.append({
            "number": o["number"],
            "seller": o.get("seller"),
            "tracking": o.get("tracking"),
            "eta": o.get("eta"),
            "total": o.get("total"),
            "state": state,
            "received": received,
            "missing": missing,
        })

    names = {}
    for o in batch["orders"]:
        for item in o["items"]:
            names.setdefault(order_card_key(item["name"]), item["name"])
    shared = sorted(names[k] for k, nums in ordered_in.items() if len(nums) > 1)

    return {
        "batch": batch["batch"],
        "orders": orders,
        "gained_copies": gained_total,
        "unmatched_gains": sorted(
            ({"key": k, "qty": q} for k, q in pool.items() if q > 0), key=lambda r: r["key"]
        ),
        "fewer_than_baseline": sorted(
            ({"key": k, "qty": q - current.get(k, 0)} for k, q in baseline.items() if current.get(k, 0) < q),
            key=lambda r: r["key"],
        ),
        "shared_cards": shared,
    }


def on_order(current: dict) -> dict:
    """
    Copies ordered but not yet arrived, across every stored batch:
    {order_card_key: {"qty", "orders": [{"batch", "number", "seller", "qty"}]}}.

    This is what purchase_plan reads so it stops telling the person to buy a
    card that is already in the mail.
    """
    out = {}
    for batch in list_batches():
        for o in batch_status(batch, current)["orders"]:
            for m in o["missing"]:
                key = order_card_key(m["name"])
                info = out.setdefault(key, {"qty": 0, "orders": []})
                info["qty"] += m["qty"]
                info["orders"].append({
                    "batch": batch["batch"], "number": o["number"],
                    "seller": o["seller"], "qty": m["qty"],
                })
    return out


def new_batch(batch: str, orders: list, collection_entries: list,
              collection_name: str = DEFAULT_COLLECTION) -> dict:
    return {
        "batch": batch,
        "created_at": now_iso(),
        "collection": collection_name,
        "baseline": collection_counts(collection_entries),
        "orders": orders,
        "last_checked_at": None,
        "last_states": {},
    }
