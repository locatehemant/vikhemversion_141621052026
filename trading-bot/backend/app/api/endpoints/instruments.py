"""Instruments API — search and list tradeable instruments, add custom instruments."""
import asyncio
import logging
import uuid

from fastapi import APIRouter, Query, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DBSession, CurrentUser, OptionalUser
from app.data.instrument_registry import (
    get_all_instruments,
    get_instrument_info,
    has_options as registry_has_options,
    get_lot_size,
    search_instruments,
)
from app.models.custom_instrument import CustomInstrument

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/instruments", tags=["instruments"])


class CustomInstrumentCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=50)
    name: str = Field("", max_length=200)
    exchange: str = Field("CUSTOM", max_length=50)
    instrument_type: str = Field("equity", max_length=20)


class CustomInstrumentRead(BaseModel):
    id: str
    symbol: str
    name: str
    exchange: str
    type: str


async def _get_user_custom_instruments(db, user_id: uuid.UUID) -> list[dict[str, str]]:
    """Get user's custom instruments as dicts compatible with registry format."""
    result = await db.execute(
        select(CustomInstrument).where(CustomInstrument.user_id == user_id)
    )
    customs = result.scalars().all()
    return [
        {"symbol": c.symbol, "name": c.name, "exchange": c.exchange, "type": c.instrument_type}
        for c in customs
    ]


@router.get("/", response_model=list[dict])
async def list_instruments(
    instrument_type: str | None = Query(None, alias="type", description="Filter by type: index, equity, crypto, commodity"),
    exchange: str | None = Query(None, description="Filter by exchange: NSE, BSE, MCX, Crypto"),
    db: DBSession = None,
    user: OptionalUser = None,
) -> list[dict]:
    """Return full instrument registry (including custom), optionally filtered by type or exchange."""
    custom = []
    if db and user:
        custom = await _get_user_custom_instruments(db, user.id)

    if instrument_type or exchange:
        return search_instruments(query="", instrument_type=instrument_type, exchange=exchange, limit=200, custom_instruments=custom)

    all_instruments = get_all_instruments()
    return all_instruments + custom


@router.get("/search", response_model=list[dict])
async def search(
    q: str = Query("", min_length=0, description="Search substring (symbol or name)"),
    instrument_type: str | None = Query(None, alias="type", description="Filter by type"),
    exchange: str | None = Query(None, description="Filter by exchange"),
    limit: int = Query(20, ge=1, le=100, description="Max results"),
    db: DBSession = None,
    user: OptionalUser = None,
) -> list[dict]:
    """Search instruments by substring match on symbol or name."""
    custom = []
    if db and user:
        custom = await _get_user_custom_instruments(db, user.id)

    return search_instruments(query=q, instrument_type=instrument_type, exchange=exchange, limit=limit, custom_instruments=custom)


@router.post("/custom", response_model=CustomInstrumentRead, status_code=status.HTTP_201_CREATED)
async def add_custom_instrument(
    body: CustomInstrumentCreate,
    db: DBSession,
    user: CurrentUser,
) -> CustomInstrumentRead:
    """Add a custom instrument for the current user."""
    # Check if symbol already exists in the registry
    existing = get_all_instruments()
    if any(i["symbol"].upper() == body.symbol.upper() for i in existing):
        raise HTTPException(status_code=409, detail=f"Instrument '{body.symbol}' already exists in the registry")

    # Check if user already added this custom symbol
    result = await db.execute(
        select(CustomInstrument).where(
            CustomInstrument.user_id == user.id,
            CustomInstrument.symbol == body.symbol.upper(),
        )
    )
    if result.scalars().first():
        raise HTTPException(status_code=409, detail=f"Custom instrument '{body.symbol}' already added")

    instrument = CustomInstrument(
        user_id=user.id,
        symbol=body.symbol.upper(),
        name=body.name or body.symbol.upper(),
        exchange=body.exchange.upper(),
        instrument_type=body.instrument_type.lower(),
    )
    db.add(instrument)
    await db.commit()
    await db.refresh(instrument)

    return CustomInstrumentRead(
        id=str(instrument.id),
        symbol=instrument.symbol,
        name=instrument.name,
        exchange=instrument.exchange,
        type=instrument.instrument_type,
    )


@router.get("/custom", response_model=list[CustomInstrumentRead])
async def list_custom_instruments(
    db: DBSession,
    user: CurrentUser,
) -> list[CustomInstrumentRead]:
    """List user's custom instruments."""
    result = await db.execute(
        select(CustomInstrument).where(CustomInstrument.user_id == user.id)
    )
    customs = result.scalars().all()
    return [
        CustomInstrumentRead(
            id=str(c.id), symbol=c.symbol, name=c.name,
            exchange=c.exchange, type=c.instrument_type,
        )
        for c in customs
    ]


@router.delete("/custom/{instrument_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_custom_instrument(
    instrument_id: uuid.UUID,
    db: DBSession,
    user: CurrentUser,
) -> None:
    """Delete a custom instrument."""
    result = await db.execute(
        select(CustomInstrument).where(
            CustomInstrument.id == instrument_id,
            CustomInstrument.user_id == user.id,
        )
    )
    instrument = result.scalars().first()
    if not instrument:
        raise HTTPException(status_code=404, detail="Custom instrument not found")
    await db.delete(instrument)
    await db.commit()


@router.get("/info/{symbol}")
async def instrument_info(symbol: str) -> dict:
    """Get instrument metadata including has_options and lot_size."""
    info = get_instrument_info(symbol)
    if info:
        return {
            "symbol": info["symbol"],
            "name": info["name"],
            "exchange": info["exchange"],
            "type": info["type"],
            "has_options": info.get("has_options", False),
            "lot_size": info.get("lot_size", 1),
        }
    # Not in registry — return defaults
    return {
        "symbol": symbol.upper(),
        "name": symbol.upper(),
        "exchange": "UNKNOWN",
        "type": "equity",
        "has_options": False,
        "lot_size": 1,
    }


@router.get("/live-search", response_model=list[dict])
async def live_search(
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(20, ge=1, le=50),
) -> list[dict]:
    """
    Search instruments — first from local registry, then via Dhan API
    for unlisted instruments (if Dhan is configured).
    """
    # First search local registry
    local = search_instruments(query=q, limit=limit)

    if len(local) >= limit:
        return local

    # Try Dhan live search for additional results
    remaining = limit - len(local)
    local_symbols = {i["symbol"] for i in local}

    try:
        from app.core.config import get_settings
        settings = get_settings()
        if settings.dhan_client_id and settings.dhan_access_token:
            from dhanhq import dhanhq as DhanHQ
            client = DhanHQ(settings.dhan_client_id, settings.dhan_access_token)
            resp = await asyncio.to_thread(client.search_scrip, q)
            for item in (resp.get("data", []) or [])[:remaining]:
                sym = item.get("tradingSymbol", "") or item.get("symbol", "")
                if sym and sym not in local_symbols:
                    local.append({
                        "symbol": sym,
                        "name": item.get("securityDesc", sym),
                        "exchange": item.get("exchangeSegment", "NSE"),
                        "type": "equity",
                        "has_options": False,
                        "lot_size": 1,
                    })
                    local_symbols.add(sym)
    except Exception as exc:
        logger.debug("Dhan live search failed (non-critical): %s", exc)

    return local[:limit]
