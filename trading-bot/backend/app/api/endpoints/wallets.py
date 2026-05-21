"""Wallet management endpoints (user can view/manage own wallets)."""
import uuid
from fastapi import APIRouter, HTTPException, Query, status, Response
from sqlalchemy import select

from app.api.deps import DBSession, CurrentUser
from app.models.wallet import Wallet
from app.schemas import WalletCreate, WalletRead, WalletUpdate

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.post("/", response_model=WalletRead, status_code=status.HTTP_201_CREATED)
async def create_wallet(body: WalletCreate, db: DBSession, current_user: CurrentUser) -> WalletRead:
    """Create a new wallet for the current user."""
    wallet = Wallet(
        user_id=current_user.id,
        name=body.name,
        wallet_type=body.wallet_type,
        currency=body.currency,
        initial_balance=body.initial_balance,
        balance=body.initial_balance,
        portfolio_id=body.portfolio_id,
    )
    db.add(wallet)
    await db.commit()
    await db.refresh(wallet)
    return WalletRead.model_validate(wallet)


@router.get("/", response_model=list[WalletRead])
async def list_wallets(
    db: DBSession,
    current_user: CurrentUser,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[WalletRead]:
    """List all wallets for the current user with pagination."""
    result = await db.execute(
        select(Wallet)
        .where(Wallet.user_id == current_user.id)
        .order_by(Wallet.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [WalletRead.model_validate(w) for w in result.scalars().all()]


@router.get("/{wallet_id}", response_model=WalletRead)
async def get_wallet(wallet_id: uuid.UUID, db: DBSession, current_user: CurrentUser) -> WalletRead:
    """Get a specific wallet by ID (must own it)."""
    result = await db.execute(
        select(Wallet).where((Wallet.id == wallet_id) & (Wallet.user_id == current_user.id))
    )
    wallet = result.scalars().first()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    return WalletRead.model_validate(wallet)


@router.patch("/{wallet_id}", response_model=WalletRead)
async def update_wallet(
    wallet_id: uuid.UUID,
    body: WalletUpdate,
    db: DBSession,
    current_user: CurrentUser,
) -> WalletRead:
    """Update wallet balance or metadata (must own it)."""
    result = await db.execute(
        select(Wallet).where((Wallet.id == wallet_id) & (Wallet.user_id == current_user.id))
    )
    wallet = result.scalars().first()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")

    if body.balance is not None:
        wallet.balance = body.balance
    if body.initial_balance is not None:
        wallet.initial_balance = body.initial_balance
    if body.name is not None:
        wallet.name = body.name

    await db.commit()
    await db.refresh(wallet)
    return WalletRead.model_validate(wallet)


@router.delete("/{wallet_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_wallet(
    wallet_id: uuid.UUID, db: DBSession, current_user: CurrentUser
) -> Response:
    """Delete a wallet (must own it). Verifies deletion before returning."""
    result = await db.execute(
        select(Wallet).where((Wallet.id == wallet_id) & (Wallet.user_id == current_user.id))
    )
    wallet = result.scalars().first()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    await db.delete(wallet)
    await db.commit()
    # Verify deletion
    verify = await db.execute(select(Wallet).where(Wallet.id == wallet_id))
    if verify.scalars().first():
        raise HTTPException(status_code=500, detail="Wallet deletion failed — please retry")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
