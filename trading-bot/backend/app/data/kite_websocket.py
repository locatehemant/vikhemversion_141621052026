"""
Kite WebSocket streaming — real-time tick data via KiteTicker.

Feature-gated: only activates when KITE_API_KEY + access_token are available.
Pushes ticks to Redis pub/sub for consumption by strategy workers,
replacing the 15-second polling approach with sub-second push updates.

Uses the official pykiteconnect KiteTicker for binary protocol handling.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Callable

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Reconnect parameters
_MAX_RECONNECT_DELAY = 60  # seconds
_INITIAL_RECONNECT_DELAY = 1


class KiteWebSocketManager:
    """
    Manages a KiteTicker WebSocket connection for real-time market data.

    Lifecycle:
      1. start(access_token, instrument_tokens) — opens connection in a daemon thread
      2. subscribe(tokens) / unsubscribe(tokens) — dynamic instrument management
      3. stop() — graceful shutdown

    Ticks are published to Redis channel ``kite:ticks`` as JSON.
    Individual instrument prices are cached at ``price:{instrument}:latest``.
    """

    def __init__(self, on_tick: Callable[[list[dict]], None] | None = None) -> None:
        self._settings = get_settings()
        self._ticker = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._access_token: str | None = None
        self._instrument_tokens: list[int] = []
        self._token_to_symbol: dict[int, str] = {}
        self._on_tick_callback = on_tick
        self._reconnect_count = 0

    @property
    def is_connected(self) -> bool:
        return self._ticker is not None and self._running

    def start(
        self,
        access_token: str,
        instrument_tokens: list[int],
        token_symbol_map: dict[int, str] | None = None,
    ) -> None:
        """
        Start the WebSocket connection in a background daemon thread.

        Args:
            access_token: Valid Kite access token (expires daily).
            instrument_tokens: List of numeric instrument tokens to subscribe.
            token_symbol_map: Optional mapping of token → trading symbol for
                              Redis key naming.
        """
        if not self._settings.kite_api_key:
            logger.warning("Kite WebSocket not started — KITE_API_KEY not set")
            return

        if self._running:
            logger.warning("Kite WebSocket already running — call stop() first")
            return

        self._access_token = access_token
        self._instrument_tokens = list(instrument_tokens)
        self._token_to_symbol = dict(token_symbol_map or {})
        self._reconnect_count = 0

        self._thread = threading.Thread(
            target=self._run_ticker,
            name="kite-ws",
            daemon=True,
        )
        self._running = True
        self._thread.start()
        logger.info(
            "Kite WebSocket started — subscribing to %d instruments",
            len(instrument_tokens),
        )

    def _run_ticker(self) -> None:
        """Blocking method that runs in the daemon thread."""
        from kiteconnect import KiteTicker

        self._ticker = KiteTicker(
            api_key=self._settings.kite_api_key,
            access_token=self._access_token,
        )

        self._ticker.on_ticks = self._handle_ticks
        self._ticker.on_connect = self._handle_connect
        self._ticker.on_close = self._handle_close
        self._ticker.on_error = self._handle_error
        self._ticker.on_reconnect = self._handle_reconnect
        self._ticker.on_noreconnect = self._handle_noreconnect
        self._ticker.on_order_update = self._handle_order_update

        # KiteTicker.connect() is blocking — handles reconnection internally
        self._ticker.connect(threaded=False)

    # ── KiteTicker callbacks ──────────────────────────────────────────────

    def _handle_connect(self, ws, response) -> None:
        """Called when WebSocket connection is established."""
        logger.info("Kite WebSocket connected")
        self._reconnect_count = 0
        if self._instrument_tokens:
            ws.subscribe(self._instrument_tokens)
            # Request full quote mode for all instruments
            ws.set_mode(ws.MODE_FULL, self._instrument_tokens)
            logger.info(
                "Subscribed to %d instruments in FULL mode",
                len(self._instrument_tokens),
            )

    def _handle_ticks(self, ws, ticks: list[dict]) -> None:
        """
        Called on each tick batch from KiteTicker.

        Each tick dict contains fields like:
          instrument_token, last_price, volume_traded, ohlc, oi, change, etc.
        """
        if self._on_tick_callback:
            try:
                self._on_tick_callback(ticks)
            except Exception:
                logger.exception("User tick callback raised an error")

        # Publish ticks to Redis for strategy workers
        try:
            self._publish_ticks_sync(ticks)
        except Exception:
            logger.exception("Failed to publish ticks to Redis")

    def _publish_ticks_sync(self, ticks: list[dict]) -> None:
        """Synchronous Redis publish — runs in the KiteTicker thread."""
        import redis as sync_redis

        r = sync_redis.from_url(
            self._settings.redis_url, decode_responses=True
        )
        try:
            pipe = r.pipeline()
            for tick in ticks:
                token = tick.get("instrument_token")
                symbol = self._token_to_symbol.get(token, str(token))
                ohlc = tick.get("ohlc", {})

                price_data = {
                    "close": tick.get("last_price", 0),
                    "open": ohlc.get("open", 0),
                    "high": ohlc.get("high", 0),
                    "low": ohlc.get("low", 0),
                    "volume": tick.get("volume_traded", 0),
                    "oi": tick.get("oi", 0),
                    "change": tick.get("change", 0),
                    "source": "kite_ws",
                    "timestamp": time.time(),
                }
                payload = json.dumps(price_data)

                # Update price cache (TTL = 30s — WebSocket should refresh within 1s)
                pipe.setex(f"price:{symbol}:latest", 30, payload)
                # Publish for real-time consumers
                pipe.publish("kite:ticks", json.dumps({
                    "symbol": symbol,
                    "token": token,
                    **price_data,
                }))

            pipe.execute()
        finally:
            r.close()

    def _handle_close(self, ws, code, reason) -> None:
        logger.warning(
            "Kite WebSocket closed: code=%s reason=%s", code, reason
        )

    def _handle_error(self, ws, code, reason) -> None:
        logger.error(
            "Kite WebSocket error: code=%s reason=%s", code, reason
        )

    def _handle_reconnect(self, ws, attempts_count) -> None:
        self._reconnect_count = attempts_count
        logger.info("Kite WebSocket reconnecting — attempt %d", attempts_count)

    def _handle_noreconnect(self, ws) -> None:
        """Called when KiteTicker exhausts all reconnect attempts."""
        logger.error(
            "Kite WebSocket: all reconnection attempts exhausted — "
            "strategies using live Kite data will stall"
        )
        self._running = False

        # Notify via Redis that Kite feed is down
        try:
            import redis as sync_redis

            r = sync_redis.from_url(
                self._settings.redis_url, decode_responses=True
            )
            r.publish(
                "system:alerts",
                json.dumps({
                    "event": "kite_ws_disconnected",
                    "message": "Kite WebSocket disconnected — reconnection failed",
                    "timestamp": time.time(),
                }),
            )
            r.close()
        except Exception:
            logger.exception("Failed to publish Kite disconnect alert")

    def _handle_order_update(self, ws, data) -> None:
        """Forward order updates to Redis for the postback handler."""
        try:
            import redis as sync_redis

            r = sync_redis.from_url(
                self._settings.redis_url, decode_responses=True
            )
            r.publish("kite:order_updates", json.dumps(data))
            r.close()
        except Exception:
            logger.exception("Failed to publish Kite order update")

    # ── Dynamic subscription management ───────────────────────────────────

    def subscribe(self, tokens: list[int], symbol_map: dict[int, str] | None = None) -> None:
        """Subscribe to additional instrument tokens at runtime."""
        if not self._ticker or not self._running:
            logger.warning("Cannot subscribe — WebSocket not connected")
            return

        self._token_to_symbol.update(symbol_map or {})
        new_tokens = [t for t in tokens if t not in self._instrument_tokens]
        if new_tokens:
            self._instrument_tokens.extend(new_tokens)
            self._ticker.subscribe(new_tokens)
            self._ticker.set_mode(self._ticker.MODE_FULL, new_tokens)
            logger.info("Subscribed to %d new instruments", len(new_tokens))

    def unsubscribe(self, tokens: list[int]) -> None:
        """Unsubscribe from instrument tokens."""
        if not self._ticker or not self._running:
            return

        self._ticker.unsubscribe(tokens)
        self._instrument_tokens = [
            t for t in self._instrument_tokens if t not in tokens
        ]
        for t in tokens:
            self._token_to_symbol.pop(t, None)
        logger.info("Unsubscribed from %d instruments", len(tokens))

    def stop(self) -> None:
        """Gracefully close the WebSocket connection."""
        self._running = False
        if self._ticker:
            try:
                self._ticker.close()
            except Exception:
                pass
            self._ticker = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Kite WebSocket stopped")


# Module-level singleton — import and use from workers
_kite_ws_manager: KiteWebSocketManager | None = None


def get_kite_ws_manager() -> KiteWebSocketManager:
    """Return (or create) the module-level KiteWebSocketManager singleton."""
    global _kite_ws_manager
    if _kite_ws_manager is None:
        _kite_ws_manager = KiteWebSocketManager()
    return _kite_ws_manager
