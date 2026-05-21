from fastapi import APIRouter
from app.api.endpoints import auth, users, strategies, kill, ws, wallets, data_sources, portfolios, trades, kite_postback, instruments, multi_leg, screener

router = APIRouter()

router.include_router(auth.router)
router.include_router(users.router)
router.include_router(wallets.router)
router.include_router(strategies.router)
router.include_router(portfolios.router)
router.include_router(trades.router)
router.include_router(kill.router)
router.include_router(data_sources.router)
router.include_router(instruments.router)
router.include_router(kite_postback.router)
router.include_router(multi_leg.router)
router.include_router(screener.router)
router.include_router(ws.router)
