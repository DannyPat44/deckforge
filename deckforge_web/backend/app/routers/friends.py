from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from deckforge_shared import wishlist

from .. import cache

router = APIRouter()


class CutIn(BaseModel):
    name: str
    cut: bool


@router.get("/friends")
def list_friends() -> list[dict[str, str]]:
    return wishlist.friends()


@router.get("/friends/{friend}/wishlist")
def get_wishlist(friend: str) -> dict:
    """The cards any deck could borrow from this friend, with their card data."""
    try:
        result = wishlist.friend_wishlist(friend)
    except wishlist.UnknownFriend as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    entries = result["cards"] + result["cut"]
    found = cache.get_cards_bulk([c["name"] for c in entries])
    for entry in entries:
        entry["card"] = found.get(entry["name"].strip().lower())
    return result


@router.put("/friends/{friend}/wishlist/cut")
def cut_card(friend: str, payload: CutIn) -> dict:
    try:
        wishlist.set_cut(friend, payload.name, payload.cut)
    except wishlist.UnknownFriend as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return get_wishlist(friend)
