from typing import Optional
from pydantic import BaseModel


class CardOut(BaseModel):
    name_key: str
    scryfall_id: Optional[str] = None
    name: str
    mana_cost: Optional[str] = None
    cmc: Optional[float] = None
    type_line: Optional[str] = None
    oracle_text: Optional[str] = None
    colors: Optional[list[str]] = None
    color_identity: Optional[list[str]] = None
    power: Optional[str] = None
    toughness: Optional[str] = None
    rarity: Optional[str] = None
    set: Optional[str] = None
    set_name: Optional[str] = None
    collector_number: Optional[str] = None
    price_usd: Optional[str] = None
    price_usd_foil: Optional[str] = None
    local_image_path: Optional[str] = None
    scryfall_uri: Optional[str] = None
    fetched_at: str
    price_updated_at: str
    image_url: Optional[str] = None


class DeckCardIn(BaseModel):
    name: str
    qty: int
    tags: Optional[list[str]] = None


class DeckLineOut(BaseModel):
    name: str
    qty: int
    tags: Optional[list[str]] = None
    card: Optional[CardOut] = None


class DeckOut(BaseModel):
    name: str
    theme: str = ""
    commander: Optional[str] = None
    assembled: bool = False
    main: list[DeckLineOut] = []
    side: list[DeckLineOut] = []


class DeckSummary(BaseModel):
    name: str
    theme: str = ""
    main_count: int = 0
    side_count: int = 0
    assembled: bool = False


class DeckCreateIn(BaseModel):
    name: str
    theme: Optional[str] = ""


class DeckSaveIn(BaseModel):
    main: list[DeckCardIn] = []
    side: list[DeckCardIn] = []
    theme: str = ""
    commander: Optional[str] = None
    # None means "leave the deck's saved value alone", matching the MCP
    # deck_save tool: a client that doesn't know about this field (the deck
    # editor's autosave, say) must not unbuild a deck by omitting it.
    assembled: Optional[bool] = None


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
    session_id: Optional[str] = None


class ClaudeCommandStartOut(BaseModel):
    job_id: str


class ClaudeCommandStatusOut(BaseModel):
    status: str  # "running" | "done" | "cancelled"
    elapsed_seconds: Optional[float] = None
    result: Optional[str] = None
    cards_mentioned: list[str] = []
    session_id: Optional[str] = None
    cost_usd: Optional[float] = None
    duration_ms: Optional[int] = None
    is_error: bool = False
