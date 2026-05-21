"""
Tests for trailing stop functionality in paper trading engine.
"""
import pytest
from app.engines.paper_trading import PaperTradingEngine


class TestTrailingStop:
    def setup_method(self):
        self.engine = PaperTradingEngine.__new__(PaperTradingEngine)
        self.engine._positions = {}
        self.engine._orders = {}
        self.engine._balances = {"paper": 100000}

    def test_update_trailing_stop_long_tracks_peak(self):
        self.engine._positions["NIFTY"] = {
            "direction": "long",
            "avg_price": 100,
            "quantity": 1,
            "peak_price": 100,
        }
        stop = self.engine.update_trailing_stop("NIFTY", 110, trail_pct=0.05)
        assert self.engine._positions["NIFTY"]["peak_price"] == 110
        assert stop == pytest.approx(110 * 0.95, rel=1e-4)

    def test_update_trailing_stop_long_no_downward_peak(self):
        self.engine._positions["NIFTY"] = {
            "direction": "long",
            "avg_price": 100,
            "quantity": 1,
            "peak_price": 120,
        }
        stop = self.engine.update_trailing_stop("NIFTY", 115, trail_pct=0.05)
        assert self.engine._positions["NIFTY"]["peak_price"] == 120
        assert stop == pytest.approx(120 * 0.95, rel=1e-4)

    def test_update_trailing_stop_short_tracks_trough(self):
        self.engine._positions["NIFTY"] = {
            "direction": "short",
            "avg_price": 100,
            "quantity": 1,
            "peak_price": 100,
        }
        stop = self.engine.update_trailing_stop("NIFTY", 90, trail_pct=0.05)
        assert self.engine._positions["NIFTY"]["peak_price"] == 90
        assert stop == pytest.approx(90 * 1.05, rel=1e-4)

    def test_check_trailing_stop_hit_long(self):
        self.engine._positions["NIFTY"] = {
            "direction": "long",
            "avg_price": 100,
            "quantity": 1,
            "peak_price": 110,
        }
        assert self.engine.check_trailing_stop_hit("NIFTY", 106, trail_pct=0.05) is False
        assert self.engine.check_trailing_stop_hit("NIFTY", 104, trail_pct=0.05) is True

    def test_check_trailing_stop_hit_short(self):
        self.engine._positions["NIFTY"] = {
            "direction": "short",
            "avg_price": 100,
            "quantity": 1,
            "peak_price": 90,
        }
        assert self.engine.check_trailing_stop_hit("NIFTY", 93, trail_pct=0.05) is False
        assert self.engine.check_trailing_stop_hit("NIFTY", 95, trail_pct=0.05) is True

    def test_no_position_returns_none(self):
        stop = self.engine.update_trailing_stop("MISSING", 100)
        assert stop is None

    def test_no_position_check_returns_false(self):
        assert self.engine.check_trailing_stop_hit("MISSING", 100) is False
