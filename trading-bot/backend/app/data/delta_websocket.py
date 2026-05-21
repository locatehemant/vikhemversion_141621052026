"""
Delta Exchange WebSocket feed — real-time orderbook, mark price, and trades.

API docs: https://docs.delta.exchange/#websocket-feed

Uses the ``websockets`` library for async WebSocket connections.
Pushes updates to Redis pub/sub for consumption by strategy workers.

Feature-gated: only activates when DELTA_API_KEY + DELTA_API_SECRET are set.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from typing import Callable

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Delta Exchange WebSocket endpoints
_WS_URL = "wss://socket.delta.exchange"
_WS_TESTNET_URL = "wss://testnet-socket.delta.exchange"

_MAX_RECONNECT_DELAY = 60
_INITIAL_RECONNECT_DELAY = 1
_HEARTBEAT_INTERVAL = 30  # seconds


class DeltaWebSocketManager:
    """
    Manages a WebSocket connection to Delta Exchange for real-time market data.

    Supported channels:
      - ``v2/ticker`` — real-time mark price, LTP, 24h stats
      - ``l2_orderbook`` — level-2 orderbook snapshots
      - ``all_trades`` — recent trades stream
      - ``candlestick_1m`` — 1-minute candles

    Lifecycle:
      1. start(channels) — opens connection in an async task
      2. subscribe(channels) / unsubscribe(channels) — dynamic management
      3. stop() — graceful shutdown
    """

    def __init__(self, on_message: Callable[[dict], None] | None = None) -> None:
        self._settings = get_settings()
        self._ws = None
        self._task: asyncio.Task | None = None
        self._running = False
        self._channels: list[str] = []
        self._on_message_callback = on_message
        self._reconnect_count = 0

    @property
    def is_connected(self) -> bool:
        return self._ws is not None and self._running

    def _sign_auth(self) -> dict:
        """Generate authentication payload for private channels."""
        method = "GET"
        timestamp = str(int(time.time()))
        path = "/live"
        message = method + timestamp + path
        signature = hmac.new(
            self._settings.delta_api_secret.encode(),
            message.encode(),
            hashlib.sha256,
        ).hexdigest()
        return {
            "type": "auth",
            "payload": {
                "api-key": self._settings.delta_api_key,
                "signature": signature,
                "timestamp": timestamp,
            },
        }

    async def start(self, channels: list[str] | None = None) -> None:
        """
        Start the WebSocket connection as an asyncio task.

        Args:
            channels: List of channels to subscribe to, e.g.
                      ["v2/ticker:BTCUSDT", "v2/ticker:ETHUSDT"]
        """
        if not self._settings.delta_api_key or not self._settings.delta_api_secret:
            logger.warning("Delta WebSocket not started — API credentials not set")
            return

        if self._running:
            logger.warning("Delta WebSocket already running — call stop() first")
            return

        self._channels = list(channels or [])
        self._running = True
        self._reconnect_count = 0
        self._task = asyncio.create_task(self._connect_loop())
        logger.info(
            "Delta WebSocket starting — %d channels requested",
            len(self._channels),
        )

    async def _connect_loop(self) -> None:
        """Main connection loop with exponential backoff reconnection."""
        import websockets

        delay = _INITIAL_RECONNECT_DELAY

        while self._running:
            try:
                ws_url = _WS_URL
                if "testnet" in self._settings.delta_base_url:
                    ws_url = _WS_TESTNET_URL

                async with websockets.connect(
                    ws_url,
                    ping_interval=_HEARTBEAT_INTERVAL,
                    ping_timeout=10,
                    close_timeout=5,
                ) as ws:
                    self._ws = ws
                    delay = _INITIAL_RECONNECT_DELAY
                    self._reconnect_count = 0
                    logger.info("Delta WebSocket connected to %s", ws_url)

                    # Authenticate for private channels
                    auth_msg = self._sign_auth()
                    await ws.send(json.dumps(auth_msg))

                    # Subscribe to requested channels
                    if self._channels:
                        await self._send_subscribe(self._channels)

                    # Message processing loop
                    async for raw_msg in ws:
                        if not self._running:
                            break
                        try:
                            data = json.loads(raw_msg)
                            await self._handle_message(data)
                        except json.JSONDecodeError:
                            logger.warning(
                                "Delta WS: non-JSON message (len=%d)", len(raw_msg)
                            )

            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._reconnect_count += 1
                logger.warning(
                    "Delta WebSocket disconnected — reconnect #%d in %.1fs: %s",
                    self._reconnect_count,
                    delay,
                    exc,
                )

                if self._running:
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, _MAX_RECONNECT_DELAY)

        self._ws = None
        logger.info("Delta WebSocket loop exited")

    async def _send_subscribe(self, channels: list[str]) -> None:
        """Send a subscribe message for the given channels."""
        if self._ws:
            msg = {
                "type": "subscribe",
                "payload": {"channels": channels},
            }
            await self._ws.send(json.dumps(msg))
            logger.info("Delta WS subscribed to: %s", channels)

    async def _send_unsubscribe(self, channels: list[str]) -> None:
        """Send an unsubscribe message for the given channels."""
        if self._ws:
            msg = {
                "type": "unsubscribe",
                "payload": {"channels": channels},
            }
            await self._ws.send(json.dumps(msg))
            logger.info("Delta WS unsubscribed from: %s", channels)

    async def _handle_message(self, data: dict) -> None:
        """Process an incoming WebSocket message and publish to Redis."""
        msg_type = data.get("type", "")

        if msg_type == "subscriptions":
            logger.debug("Delta WS subscriptions ack: %s", data)
            return

        if msg_type == "error":
            logger.error("Delta WS error: %s", data.get("message", data))
            return

        # Forward to user callback
        if self._on_message_callback:
            try:
                self._on_message_callback(data)
            except Exception:
                logger.exception("User message callback raised an error")

        # Publish to Redis
        channel_name = data.get("channel", "")
        if not channel_name:
            return

        try:
            import redis.asyncio as aioredis

            r = aioredis.from_url(
                self._settings.redis_url, decode_responses=True
            )
            try:
                payload = data.get("data", data)

                # Update price cache for ticker messages
                if "ticker" in channel_name:
                    symbol = data.get("symbol", "")
                    if symbol and isinstance(payload, dict):
                        price_data = {
                            "close": float(payload.get("mark_price", payload.get("close", 0))),
                            "open": float(payload.get("open", 0)),
                            "high": float(payload.get("high", 0)),
                            "low": float(payload.get("low", 0)),
                            "volume": float(payload.get("volume", 0)),
                            "oi": float(payload.get("oi", 0)),
                            "source": "delta_ws",
                            "timestamp": time.time(),
                        }
                        await r.setex(
                            f"price:{symbol}:latest",
                            30,
                            json.dumps(price_data),
                        )

                # Publish raw message for any consumer
                await r.publish(
                    f"delta:{channel_name}",
                    json.dumps(data),
                )
            finally:
                await r.aclose()
        except Exception:
            logger.exception("Failed to publish Delta WS message to Redis")

    # ── Dynamic subscription management ───────────────────────────────────

    async def subscribe(self, channels: list[str]) -> None:
        """Subscribe to additional channels at runtime."""
        new_channels = [c for c in channels if c not in self._channels]
        if new_channels:
            self._channels.extend(new_channels)
            await self._send_subscribe(new_channels)

    async def unsubscribe(self, channels: list[str]) -> None:
        """Unsubscribe from channels."""
        await self._send_unsubscribe(channels)
        self._channels = [c for c in self._channels if c not in channels]

    async def stop(self) -> None:
        """Gracefully close the WebSocket connection."""
        self._running = False
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Delta WebSocket stopped")


# Module-level singleton
_delta_ws_manager: DeltaWebSocketManager | None = None


def get_delta_ws_manager() -> DeltaWebSocketManager:
    """Return (or create) the module-level DeltaWebSocketManager singleton."""
    global _delta_ws_manager
    if _delta_ws_manager is None:
        _delta_ws_manager = DeltaWebSocketManager()
    return _delta_ws_manager
