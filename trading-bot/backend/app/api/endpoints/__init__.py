from app.api.endpoints.auth import router as auth_router
from app.api.endpoints.users import router as users_router
from app.api.endpoints.wallets import router as wallets_router
from app.api.endpoints.strategies import router as strategies_router
from app.api.endpoints.kill import router as kill_router
from app.api.endpoints.ws import router as ws_router

__all__ = ["auth_router", "users_router", "wallets_router", "strategies_router", "kill_router", "ws_router"]
