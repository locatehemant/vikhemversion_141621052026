"""
Smart Data Source Router — routes data requests to the best available source
with automatic failover and health monitoring.

Routing by instrument class:
  - NSE equity/index live: Dhan → NSE Live (jugaad-data) fallback
  - NSE options chain: Dhan → NSE Live (jugaad-data) fallback
  - NSE historical: Dhan → NSE Live (jugaad-data) fallback
  - India VIX / Market Breadth: NSE Live only (no Dhan equivalent)
  - Crypto: Delta (sole source)

Kite is used ONLY for trade execution, never for market data.
NSE Live (jugaad-data) is used only as a fallback where Dhan has gaps.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Literal

logger = logging.getLogger(__name__)

SourceName = Literal["dhan", "kite", "nse_live", "delta"]


@dataclass
class SourceHealth:
    """Tracks health status and metrics for a single data source."""
    name: SourceName
    is_healthy: bool = True
    consecutive_failures: int = 0
    last_success: float = 0.0
    last_failure: float = 0.0
    last_error: str = ""
    total_requests: int = 0
    total_failures: int = 0

    # Source is unhealthy after 3 consecutive failures
    FAILURE_THRESHOLD: int = 3
    # Re-check unhealthy source after 60 seconds
    RECOVERY_INTERVAL: float = 60.0

    def record_success(self) -> None:
        self.is_healthy = True
        self.consecutive_failures = 0
        self.last_success = time.monotonic()
        self.total_requests += 1

    def record_failure(self, error: str) -> None:
        self.consecutive_failures += 1
        self.last_failure = time.monotonic()
        self.last_error = error
        self.total_requests += 1
        self.total_failures += 1
        if self.consecutive_failures >= self.FAILURE_THRESHOLD:
            self.is_healthy = False
            logger.warning(
                "Data source '%s' marked unhealthy after %d consecutive failures: %s",
                self.name, self.consecutive_failures, error,
            )

    def should_retry(self) -> bool:
        """Check if an unhealthy source should be retried (recovery window)."""
        if self.is_healthy:
            return True
        elapsed = time.monotonic() - self.last_failure
        return elapsed >= self.RECOVERY_INTERVAL

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "is_healthy": self.is_healthy,
            "consecutive_failures": self.consecutive_failures,
            "last_error": self.last_error,
            "total_requests": self.total_requests,
            "total_failures": self.total_failures,
            "uptime_pct": round(
                (1 - self.total_failures / max(self.total_requests, 1)) * 100, 1
            ),
        }


# Crypto symbols that route to Delta
_CRYPTO_KEYWORDS = ("BTC", "ETH", "SOL", "USDT", "USDC", "PERP", "LTC", "XRP", "DOGE", "ADA")


def _is_crypto(instrument: str) -> bool:
    upper = instrument.upper()
    return any(kw in upper for kw in _CRYPTO_KEYWORDS)


class DataSourceManager:
    """
    Routes data requests to the best available source with automatic failover.

    Usage:
        manager = DataSourceManager(settings)
        price = manager.get_realtime_price("NIFTY")
        chain = manager.get_option_chain("NIFTY")
        history = manager.get_historical_data("RELIANCE", from_date, to_date)
    """

    def __init__(self, settings: Any = None) -> None:
        self._settings = settings
        self._health: dict[SourceName, SourceHealth] = {
            "nse_live": SourceHealth(name="nse_live"),
            "dhan": SourceHealth(name="dhan"),
            "kite": SourceHealth(name="kite"),
            "delta": SourceHealth(name="delta"),
        }

        # Detect which sources are configured
        self._dhan_available = bool(
            settings and getattr(settings, "dhan_client_id", "") and getattr(settings, "dhan_access_token", "")
        )
        self._kite_available = bool(
            settings and getattr(settings, "kite_api_key", "")
        )
        self._delta_available = bool(
            settings and getattr(settings, "delta_api_key", "")
        )

    # ── Public API ────────────────────────────────────────────────────────────

    def get_realtime_price(self, instrument: str) -> dict[str, Any] | None:
        """
        Fetch real-time price with failover chain.
        NSE: Dhan → NSE Live (jugaad-data) fallback
        Crypto: Delta
        """
        if _is_crypto(instrument):
            return self._try_source("delta", self._delta_realtime, instrument)

        # NSE priority chain — Dhan primary, NSE Live fallback only
        sources: list[tuple[SourceName, Callable]] = []
        if self._dhan_available:
            sources.append(("dhan", self._dhan_realtime))
        sources.append(("nse_live", self._nse_realtime))

        return self._try_chain(sources, instrument)

    def get_option_chain(self, underlying: str) -> dict[str, Any] | None:
        """
        Fetch option chain with failover.
        Crypto: Delta Exchange (sole source)
        NSE: Dhan → NSE Live (jugaad-data) fallback
        """
        if _is_crypto(underlying):
            return self._try_source("delta", self._delta_option_chain, underlying)

        sources: list[tuple[SourceName, Callable]] = []
        if self._dhan_available:
            sources.append(("dhan", self._dhan_option_chain))
        sources.append(("nse_live", self._nse_option_chain))

        return self._try_chain(sources, underlying)

    def get_historical_data(
        self,
        instrument: str,
        from_date: date | None = None,
        to_date: date | None = None,
        period: str = "1mo",
    ) -> list[dict[str, Any]]:
        """
        Fetch historical OHLCV with failover.
        Priority: Dhan → NSE Live (jugaad-data) fallback
        """
        sources: list[tuple[SourceName, Callable]] = []
        if self._dhan_available:
            sources.append(("dhan", lambda i: self._dhan_historical(i, from_date, to_date)))
        sources.append(("nse_live", lambda i: self._nse_historical(i, from_date, to_date, period)))

        result = self._try_chain(sources, instrument)
        return result if result else []

    def get_india_vix(self) -> float | None:
        """Fetch India VIX (NSE only)."""
        return self._try_source("nse_live", self._nse_india_vix)

    def get_market_breadth(self) -> dict[str, Any] | None:
        """Fetch market breadth (NSE only)."""
        return self._try_source("nse_live", self._nse_market_breadth)

    def get_health_status(self) -> list[dict[str, Any]]:
        """Return health status of all sources."""
        return [h.to_dict() for h in self._health.values()]

    def get_active_sources(self) -> list[str]:
        """Return names of healthy, available data sources (Kite excluded — execution only)."""
        result = []
        if self._dhan_available and self._health["dhan"].is_healthy:
            result.append("dhan")
        if self._health["nse_live"].is_healthy:
            result.append("nse_live")
        if self._delta_available and self._health["delta"].is_healthy:
            result.append("delta")
        return result

    def diagnose_sources(self, instrument: str) -> dict[str, Any]:
        """
        Return diagnostic info about which sources are available for an instrument
        and why unavailable ones can't serve it.
        """
        is_crypto = _is_crypto(instrument)
        diag: dict[str, Any] = {"instrument": instrument, "sources": {}}

        if is_crypto:
            diag["sources"]["delta"] = {
                "configured": self._delta_available,
                "healthy": self._health["delta"].is_healthy,
                "last_error": self._health["delta"].last_error,
                "reason": None if self._delta_available else "DELTA_API_KEY not set",
            }
        else:
            diag["sources"]["dhan"] = {
                "configured": self._dhan_available,
                "healthy": self._health["dhan"].is_healthy if self._dhan_available else False,
                "last_error": self._health["dhan"].last_error,
                "reason": None if self._dhan_available else "DHAN_CLIENT_ID / DHAN_ACCESS_TOKEN not set",
            }
            diag["sources"]["nse_live"] = {
                "configured": True,  # always available (no auth)
                "healthy": self._health["nse_live"].is_healthy,
                "last_error": self._health["nse_live"].last_error,
                "reason": "Fallback only — used for India VIX and market breadth gaps",
            }

        diag["any_available"] = any(
            s["configured"] and s["healthy"] for s in diag["sources"].values()
        )
        return diag

    # ── Failover logic ────────────────────────────────────────────────────────

    def _try_chain(
        self,
        sources: list[tuple[SourceName, Callable]],
        *args: Any,
    ) -> Any | None:
        """Try each source in priority order, skip unhealthy ones (unless recovery window)."""
        for name, func in sources:
            health = self._health[name]
            if not health.should_retry():
                continue
            result = self._try_source(name, func, *args)
            if result is not None:
                return result
        return None

    def _try_source(self, name: SourceName, func: Callable, *args: Any) -> Any | None:
        """Execute a source function with health tracking."""
        health = self._health[name]
        try:
            result = func(*args)
            if result is not None:
                health.record_success()
                return result
            health.record_failure("returned None")
            return None
        except Exception as exc:
            health.record_failure(str(exc))
            logger.error("Source '%s' failed: %s", name, exc)
            return None

    # ── NSE (jugaad-data) adapters ────────────────────────────────────────────

    @staticmethod
    def _nse_realtime(instrument: str) -> dict[str, Any] | None:
        from app.data.nse_data import get_realtime_price
        return get_realtime_price(instrument)

    @staticmethod
    def _nse_option_chain(underlying: str) -> dict[str, Any] | None:
        from app.data.nse_data import get_option_chain
        return get_option_chain(underlying)

    @staticmethod
    def _nse_historical(
        instrument: str,
        from_date: date | None,
        to_date: date | None,
        period: str = "1mo",
    ) -> list[dict[str, Any]] | None:
        from app.data.nse_data import get_historical_data
        result = get_historical_data(instrument, from_date, to_date, period)
        return result if result else None

    @staticmethod
    def _nse_india_vix(*_args: Any) -> float | None:
        from app.data.nse_data import get_india_vix
        return get_india_vix()

    @staticmethod
    def _nse_market_breadth(*_args: Any) -> dict[str, Any] | None:
        from app.data.nse_data import get_market_breadth
        return get_market_breadth()

    # ── Dhan adapters ─────────────────────────────────────────────────────────

    def _dhan_realtime(self, instrument: str) -> dict[str, Any] | None:
        try:
            import asyncio
            from app.data.dhan_market_data import DhanMarketData
            from app.core.config import get_settings
            settings = get_settings()
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            loop = asyncio.new_event_loop()
            try:
                ltp_map = loop.run_until_complete(dhan.get_ltp([instrument]))
            finally:
                loop.close()
            price = ltp_map.get(instrument)
            if price is None or price <= 0:
                return None
            return {
                "instrument": instrument,
                "close": price,
                "last_price": price,
                "source": "dhan",
            }
        except Exception:
            return None

    def _dhan_option_chain(self, underlying: str) -> dict[str, Any] | None:
        try:
            import asyncio
            from app.data.dhan_market_data import DhanMarketData
            from app.core.config import get_settings
            settings = get_settings()
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            loop = asyncio.new_event_loop()
            try:
                # Get nearest expiry, then fetch chain
                expiries = loop.run_until_complete(dhan.get_expiry_list(underlying))
                if not expiries:
                    return None
                expiry = expiries[0]  # nearest expiry
                return loop.run_until_complete(dhan.get_option_chain(underlying, expiry))
            finally:
                loop.close()
        except Exception:
            return None

    def _dhan_historical(
        self,
        instrument: str,
        from_date: date | None,
        to_date: date | None,
    ) -> list[dict[str, Any]] | None:
        try:
            import asyncio
            from app.data.dhan_market_data import DhanMarketData
            from app.core.config import get_settings
            settings = get_settings()
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            _from = from_date or date.today()
            _to = to_date or date.today()
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(dhan.get_historical_daily(instrument, _from, _to))
            finally:
                loop.close()
        except Exception:
            return None

    # ── Delta adapter ─────────────────────────────────────────────────────────

    @staticmethod
    def _delta_realtime(instrument: str) -> dict[str, Any] | None:
        try:
            import asyncio
            from app.brokers.delta_adapter import DeltaAdapter
            delta = DeltaAdapter()
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(delta.get_ticker(instrument))
            finally:
                loop.close()
        except Exception:
            return None

    @staticmethod
    def _delta_option_chain(underlying: str) -> dict[str, Any] | None:
        """Fetch crypto options chain from Delta Exchange."""
        try:
            import asyncio
            from app.brokers.delta_adapter import DeltaAdapter
            delta = DeltaAdapter()
            loop = asyncio.new_event_loop()
            try:
                chain = loop.run_until_complete(delta.get_option_chain(underlying))
            finally:
                loop.close()
            if chain:
                return {"chain": chain, "source": "delta"}
            return None
        except Exception:
            return None


# ── Module-level singleton ────────────────────────────────────────────────────
_manager: DataSourceManager | None = None


def get_source_manager(settings: Any = None) -> DataSourceManager:
    """Get or create the global DataSourceManager singleton."""
    global _manager
    if _manager is None:
        if settings is None:
            from app.core.config import get_settings
            settings = get_settings()
        _manager = DataSourceManager(settings)
    return _manager
