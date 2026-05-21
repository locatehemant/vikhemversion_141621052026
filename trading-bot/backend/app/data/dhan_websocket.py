"""
Dhan WebSocket market feed — real-time streaming via dhanhq.MarketFeed.

Feature-gated: only activates when DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are set.
Pushes updates to Redis pub/sub for consumption by strategy workers.

Subscribe modes:
  - Ticker: LTP only (low bandwidth)
  - Quote: OHLC + OI
  - Full: Full depth (5 levels bid/ask)
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

try:
    from dhanhq import marketfeed
except ImportError:
    marketfeed = None  # type: ignore[assignment]

# Dhan exchange segment constants for MarketFeed
NSE = 0
BSE = 1
NSE_FNO = 2

# Subscribe modes
TICKER = "ticker"
QUOTE = "quote"
FULL = "full"


class DhanWebSocketFeed:
    """
    Manages a persistent WebSocket connection to Dhan for real-time market data.
    Publishes tick updates to Redis pub/sub channels.
    """

    def __init__(
        self,
        client_id: str,
        access_token: str,
        redis_url: str = "redis://localhost:6379/0",
    ) -> None:
        if marketfeed is None:
            raise ImportError("dhanhq package not installed. Run: pip install dhanhq")
        self._client_id = client_id
        self._access_token = access_token
        self._redis_url = redis_url
        self._feed: Any = None
        self._running = False
        self._subscriptions: dict[str, list[tuple[int, str]]] = {
            TICKER: [],
            QUOTE: [],
            FULL: [],
        }
        self._sec_id_to_symbol: dict[str, str] = {}
        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 60.0

    def subscribe(
        self,
        instruments: list[tuple[int, str]],
        mode: str = TICKER,
        symbol_map: dict[str, str] | None = None,
    ) -> None:
        """
        Add instruments to subscription list.

        Args:
            instruments: List of (exchange_segment, security_id) tuples
            mode: "ticker", "quote", or "full"
            symbol_map: Optional mapping of security_id → symbol name.
                        Required for strategy_worker compatibility.
        """
        self._subscriptions[mode].extend(instruments)
        if symbol_map:
            self._sec_id_to_symbol.update(symbol_map)

    async def start(self) -> None:
        """Start the WebSocket feed with auto-reconnect."""
        self._running = True

        while self._running:
            try:
                await self._connect_and_listen()
            except Exception as exc:
                if not self._running:
                    break
                logger.error("Dhan WebSocket disconnected: %s. Reconnecting in %.0fs…", exc, self._reconnect_delay)
                await asyncio.sleep(self._reconnect_delay)
                self._reconnect_delay = min(self._reconnect_delay * 2, self._max_reconnect_delay)

    async def stop(self) -> None:
        """Stop the WebSocket feed."""
        self._running = False
        if self._feed:
            try:
                await asyncio.to_thread(self._feed.close_connection)
            except Exception:
                pass

    async def _connect_and_listen(self) -> None:
        """Establish connection and process incoming ticks."""
        import redis.asyncio as aioredis

        r = aioredis.from_url(self._redis_url, decode_responses=True)

        try:
            # Build subscription list for MarketFeed
            instruments: list[tuple[int, str, int]] = []
            mode_map = {TICKER: 15, QUOTE: 17, FULL: 21}

            for mode, inst_list in self._subscriptions.items():
                mode_code = mode_map.get(mode, 15)
                for exchange, sec_id in inst_list:
                    instruments.append((exchange, sec_id, mode_code))

            if not instruments:
                logger.warning("No instruments subscribed for Dhan WebSocket")
                return

            self._feed = marketfeed.DhanFeed(
                self._client_id,
                self._access_token,
                instruments,
            )

            logger.info("Dhan WebSocket connected with %d instruments", len(instruments))
            self._reconnect_delay = 1.0  # Reset on successful connect

            # Process incoming data
            while self._running:
                data = await asyncio.to_thread(self._feed.get_data)
                if data:
                    await self._process_tick(data, r)

        finally:
            await r.aclose()

    async def _process_tick(self, data: dict, redis: Any) -> None:
        """Process a tick update and publish to Redis."""
        sec_id = str(data.get("security_id", ""))
        symbol = self._sec_id_to_symbol.get(sec_id, sec_id)
        tick = {
            "open": data.get("open", 0),
            "high": data.get("high", 0),
            "low": data.get("low", 0),
            "close": data.get("LTP", 0),
            "volume": data.get("volume", 0),
            "oi": data.get("oi", 0),
            "timestamp": time.time(),
            "source": "dhan_ws",
        }

        # Write to canonical key format used by strategy_worker
        await redis.setex(
            f"price:{symbol}:latest",
            30,
            json.dumps(tick),
        )

        # Publish to pub/sub for real-time consumers
        await redis.publish(f"tick:{symbol}", json.dumps(tick))
