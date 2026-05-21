"""
Tests for DataSourceManager — failover, health tracking, recovery.
"""
import pytest
from app.data.source_manager import DataSourceManager, SourceHealth


class TestSourceHealth:
    def test_initial_state(self):
        h = SourceHealth(name="dhan")
        assert h.is_healthy is True
        assert h.consecutive_failures == 0

    def test_record_failure_threshold(self):
        h = SourceHealth(name="dhan")
        for _ in range(2):
            h.record_failure("err")
        assert h.is_healthy is True
        h.record_failure("err")
        assert h.is_healthy is False
        assert h.consecutive_failures == 3

    def test_record_success_resets(self):
        h = SourceHealth(name="dhan")
        for _ in range(5):
            h.record_failure("err")
        assert h.is_healthy is False
        h.record_success()
        assert h.is_healthy is True
        assert h.consecutive_failures == 0

    def test_should_retry_healthy(self):
        h = SourceHealth(name="dhan")
        assert h.should_retry() is True

    def test_should_retry_unhealthy_before_recovery(self):
        h = SourceHealth(name="dhan")
        for _ in range(3):
            h.record_failure("err")
        assert h.should_retry() is False

    def test_to_dict(self):
        h = SourceHealth(name="kite")
        h.record_success()
        d = h.to_dict()
        assert d["name"] == "kite"
        assert d["is_healthy"] is True
        assert d["uptime_pct"] == 100.0


class TestDataSourceManager:
    def setup_method(self):
        self.manager = DataSourceManager()

    def test_get_health_status_returns_list(self):
        status = self.manager.get_health_status()
        assert isinstance(status, list)
        for item in status:
            assert "name" in item
            assert "is_healthy" in item

    def test_get_active_sources_returns_list(self):
        sources = self.manager.get_active_sources()
        assert isinstance(sources, list)

    def test_try_chain_all_fail(self):
        def failing_fn(instrument):
            raise Exception("source down")

        result = self.manager._try_chain(
            [("nse_live", failing_fn), ("dhan", failing_fn)], "NIFTY"
        )
        assert result is None

    def test_try_chain_first_succeeds(self):
        call_log = []

        def good_fn(instrument):
            call_log.append("good")
            return {"price": 100}

        def bad_fn(instrument):
            call_log.append("bad")
            raise Exception("fail")

        result = self.manager._try_chain(
            [("nse_live", good_fn), ("dhan", bad_fn)], "NIFTY"
        )
        assert result == {"price": 100}
        assert call_log == ["good"]

    def test_try_chain_failover_to_second(self):
        call_log = []

        def bad_fn(instrument):
            call_log.append("bad")
            raise Exception("fail")

        def good_fn(instrument):
            call_log.append("good")
            return {"price": 200}

        result = self.manager._try_chain(
            [("nse_live", bad_fn), ("dhan", good_fn)], "NIFTY"
        )
        assert result == {"price": 200}
        assert call_log == ["bad", "good"]

    def test_unhealthy_source_skipped(self):
        for _ in range(5):
            self.manager._health["nse_live"].record_failure("err")

        call_log = []

        def fn(instrument):
            call_log.append("called")
            return {"ok": True}

        result = self.manager._try_chain(
            [("nse_live", fn), ("dhan", fn)], "NIFTY"
        )
        assert len(call_log) == 1
        assert result == {"ok": True}

    def test_try_source_records_health(self):
        def good_fn(instrument):
            return {"price": 42}

        self.manager._try_source("nse_live", good_fn, "NIFTY")
        assert self.manager._health["nse_live"].total_requests == 1
        assert self.manager._health["nse_live"].consecutive_failures == 0
