"""User management endpoints (admin only for create/list; self for profile)."""
import logging
import uuid
from fastapi import APIRouter, HTTPException, Query, status, Response
from sqlalchemy import select, delete

from app.api.deps import DBSession, CurrentUser, AdminUser
from app.core.security import hash_password
from app.models.user import User
from app.models.audit_log import AuditLog
from app.schemas import UserCreate, UserRead

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["users"])


@router.post("/", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: DBSession, _: AdminUser) -> UserRead:
    existing = await db.execute(
        select(User).where(
            (User.username == body.username) | (User.email == body.email)
        )
    )
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="Username or email already exists")

    role = body.role
    if role == "user":
        role = "trader"

    user = User(
        username=body.username,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=role,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


@router.get("/me", response_model=UserRead)
async def get_me(current_user: CurrentUser) -> UserRead:
    return UserRead.model_validate(current_user)


@router.get("/", response_model=list[UserRead])
async def list_users(
    db: DBSession,
    _: AdminUser,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[UserRead]:
    """List all users with pagination (S-17)."""
    result = await db.execute(
        select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
    )
    return [UserRead.model_validate(u) for u in result.scalars().all()]


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_user(user_id: uuid.UUID, db: DBSession, admin: AdminUser) -> Response:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = False
    # Audit log
    db.add(AuditLog(
        user_id=admin.id,
        event_type="user_deactivated",
        description=f"Admin {admin.username} deactivated user {user.username} ({user_id})",
    ))
    await db.commit()
    # Verify deactivation persisted
    verify = await db.execute(select(User).where(User.id == user_id))
    verified_user = verify.scalars().first()
    if verified_user and verified_user.is_active:
        logger.error("User deactivation verification failed for %s", user_id)
        raise HTTPException(status_code=500, detail="User deactivation failed — please retry")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{user_id}/hard", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: uuid.UUID, db: DBSession, admin: AdminUser) -> Response:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Prevent admin from deleting themselves
    if admin.id == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")

    username = user.username

    # Cascade-clean all user-related data in correct order
    from app.models.trade import Trade, Signal
    from app.models.strategy import Strategy
    from app.models.wallet import Wallet
    from app.models.portfolio import Portfolio
    from app.models.audit_log import AuditLog

    try:
        # Delete in order: trades -> signals -> strategies -> wallets -> portfolios -> audit logs -> user
        await db.execute(delete(Trade).where(Trade.user_id == user_id))
        await db.execute(delete(Signal).where(Signal.user_id == user_id))
        await db.execute(delete(Strategy).where(Strategy.user_id == user_id))
        await db.execute(delete(Wallet).where(Wallet.user_id == user_id))
        await db.execute(delete(Portfolio).where(Portfolio.user_id == user_id))
        await db.execute(delete(AuditLog).where(AuditLog.user_id == user_id))

        # Audit log before deletion (user_id set to admin performing the action)
        db.add(AuditLog(
            user_id=admin.id,
            event_type="user_hard_deleted",
            description=f"Admin {admin.username} hard-deleted user {username} ({user_id})",
        ))

        await db.delete(user)
        await db.commit()

        # Verify deletion
        verify = await db.execute(select(User).where(User.id == user_id))
        if verify.scalars().first():
            logger.error("User hard-delete verification failed for %s", user_id)
            raise HTTPException(status_code=500, detail="User deletion failed — please retry")

        logger.info("User %s (%s) hard-deleted by admin %s", username, user_id, admin.username)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    except Exception as e:
        await db.rollback()
        logger.error("Failed to delete user %s: %s", user_id, str(e))
        raise HTTPException(status_code=500, detail=f"User deletion failed: {str(e)}")
