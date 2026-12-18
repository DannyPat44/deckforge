
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CardOut(BaseModel):
    name_key: str
    scryfall_id: str | None = None
    name: str
    mana_cost: str | None = None
    cmc: float | None = None
    type_line: str | None = None
    oracle_text: str | None = None
    colors: list[str] | None = None
    color_identity: list[str] | None = None
    power: str | None = None
    toughness: str | None = None
    rarity: str | None = None
    set: str | None = None
    set_name: str | None = None
    collector_number: str | None = None
    price_usd: str | None = None
    price_usd_foil: str | None = None
    local_image_path: str | None = None
    scryfall_uri: str | None = None
    fetched_at: str
    price_updated_at: str
    image_url: str | None = None
    back_image_url: str | None = None


class DeckCardIn(BaseModel):
    name: str
    qty: int
    tags: list[str] | None = None


class DeckLineOut(BaseModel):
    name: str
    qty: int
    tags: list[str] | None = None
    card: CardOut | None = None


class Swap(BaseModel):
    """One suggested card swap. There's no "in" card on a cut the person turned down."""

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    out: str
    in_card: str | None = Field(default=None, alias="in")
    reason: str = ""
    status: str = "proposed"


class SwapActionIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    action: Literal["propose", "keep", "reject", "forget", "make"]
    out: str
    in_card: str | None = Field(default=None, alias="in")
    reason: str = ""


class ReplacementOut(BaseModel):
    card: CardOut
    status: str
    detail: str


class DeckOut(BaseModel):
    name: str
    theme: str = ""
    commander: str | None = None
    assembled: bool = False
    main: list[DeckLineOut] = []
    side: list[DeckLineOut] = []
    context_issues: list[str] = []
    swaps: list[Swap] = []
    revision: str | None = None


class DeckSummary(BaseModel):
    name: str
    theme: str = ""
    main_count: int = 0
    side_count: int = 0
    assembled: bool = False
    context_issues: list[str] = []
    revision: str | None = None


class DeckCreateIn(BaseModel):
    name: str
    theme: str | None = ""


class DeckSaveIn(BaseModel):
    main: list[DeckCardIn] = []
    side: list[DeckCardIn] = []
    theme: str = ""
    commander: str | None = None
    # None means "leave the deck's saved value alone", matching the MCP
    # deck_save tool: a client that doesn't know about this field (the deck
    # editor's autosave, say) must not unbuild a deck by omitting it.
    assembled: bool | None = None
    allow_invalid_context: bool = False
    # The revision this edit started from; a save over anything newer is refused.
    revision: str | None = None


class DeckVersionOut(BaseModel):
    version: int
    saved_at: str | None = None
    source: str | None = None
    label: str | None = None
    edits: int = 1
    restored_from: int | None = None
    main_count: int = 0
    side_count: int = 0
    commander: str | list[str] | None = None


class DeckHistoryOut(BaseModel):
    deck: str
    deleted: bool = False
    current_version: int | None = None
    versions: list[DeckVersionOut]


class CheckpointIn(BaseModel):
    label: str


class RefreshCardsIn(BaseModel):
    names: list[str]


class DeckImportCreateIn(BaseModel):
    name: str
    text: str


class DeckImportReplaceIn(BaseModel):
    text: str


class DeckMoxfieldImportCreateIn(BaseModel):
    name: str
    url: str


class DeckMoxfieldImportReplaceIn(BaseModel):
    url: str


class ClaudeCommandIn(BaseModel):
    prompt: str
    session_id: str | None = None


class ClaudeCommandStartOut(BaseModel):
    job_id: str


class ClaudeCommandStatusOut(BaseModel):
    status: str  # "running" | "done" | "cancelled"
    elapsed_seconds: float | None = None
    result: str | None = None
    cards_mentioned: list[str] = []
    session_id: str | None = None
    cost_usd: float | None = None
    duration_ms: int | None = None
    is_error: bool = False
