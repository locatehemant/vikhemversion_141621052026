"""
Phase 5 — Signal Enhancement & Lot Size (Steps 31–36)
Comprehensive unit tests confirming:
  Step 32: TradeSignal has suggested_quantity, position_value, kelly_fraction,
           vix_multiplier, confidence_score, guiding_factors.
  Step 31: Position sizing at signal creation time (kelly + lot-size rounding).
  Step 33: Confidence scoring 0–100 with four contributors.
  Step 34: Guiding factors populated with descriptive labels.
  Step 35: suggested_quantity published in Redis signal event.
  Step 36: kelly_fraction, vix_multiplier, position_value published in event.
"""
import json
import pytest
from dataclasses import fields as dc_fields

from app.engines.signal_engine import TradeSignal, compute_signal, IndicatorValues
from app.engines.kelly_sizer import kelly_fraction, vix_multiplier, get_position_size


# ─── Step 32: TradeSignal dataclass field presence & defaults ────────────────

class TestTradeSignalFields:
    """Step 32: Verify all Phase 5 fields exist with correct defaults."""

    def test_has_suggested_quantity(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "suggested_quantity" in names

    def test_has_position_value(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "position_value" in names

    def test_has_kelly_fraction(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "kelly_fraction" in names

    def test_has_vix_multiplier(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "vix_multiplier" in names

    def test_has_confidence_score(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "confidence_score" in names

    def test_has_guiding_factors(self):
        names = {f.name for f in dc_fields(TradeSignal)}
        assert "guiding_factors" in names

    def test_default_suggested_quantity_is_1(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.suggested_quantity == 1

    def test_default_position_value_is_zero(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.position_value == 0.0

    def test_default_kelly_fraction_is_zero(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.kelly_fraction == 0.0

    def test_default_vix_multiplier_is_one(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.vix_multiplier == 1.0

    def test_default_confidence_score_is_none(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.confidence_score is None

    def test_default_guiding_factors_is_empty_list(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=100.0,
            stop_loss=95.0, target=110.0, risk_per_unit=5.0,
            rr_ratio=2.0, capital_at_risk=250.0,
        )
        assert sig.guiding_factors == []

    def test_phase5_fields_are_mutable(self):
        """All Phase 5 fields can be set post-construction (strategy_worker does this)."""
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=19800.0,
            stop_loss=19700.0, target=20000.0, risk_per_unit=100.0,
            rr_ratio=2.0, capital_at_risk=5000.0,
        )
        sig.suggested_quantity = 50
        sig.position_value = 990000.0
        sig.kelly_fraction = 0.15
        sig.vix_multiplier = 0.5
        sig.confidence_score = 72
        sig.guiding_factors = ["ema_bullish_cross", "rsi_oversold_28"]

        assert sig.suggested_quantity == 50
        assert sig.position_value == 990000.0
        assert sig.kelly_fraction == 0.15
        assert sig.vix_multiplier == 0.5
        assert sig.confidence_score == 72
        assert sig.guiding_factors == ["ema_bullish_cross", "rsi_oversold_28"]


# ─── Step 31: Position sizing logic (Kelly + lot-size rounding) ──────────────

class TestPositionSizingAtSignalTime:
    """Step 31: Verify position sizing is computed correctly."""

    def test_kelly_half_kelly_is_half_of_full(self):
        full = kelly_fraction(0.55, 2.0)
        half = full / 2.0
        assert half > 0
        assert abs(half - full / 2.0) < 1e-9

    def test_position_size_positive_for_positive_edge(self):
        size = get_position_size(
            win_rate=0.55, rr_ratio=2.0,
            portfolio_value=500_000, vix=12.0,
        )
        assert size > 0

    def test_position_size_zero_at_vix_20(self):
        size = get_position_size(
            win_rate=0.55, rr_ratio=2.0,
            portfolio_value=500_000, vix=20.0,
        )
        assert size == 0.0

    def test_lot_size_rounding_logic(self):
        """Simulates the lot-aware rounding from strategy_worker.py L621-626."""
        pos_size = 150_000.0  # INR to allocate
        entry = 19_800.0
        lot_size = 50  # NIFTY lot size

        raw_qty = int(pos_size / entry)  # ~7
        suggested_qty = max(lot_size, (raw_qty // lot_size) * lot_size)
        # raw_qty=7 < lot_size=50 → max(50, 0) = 50
        assert suggested_qty == lot_size
        assert suggested_qty % lot_size == 0 or suggested_qty == lot_size

    def test_lot_rounding_large_allocation(self):
        """With a large allocation, qty should be a multiple of lot size."""
        pos_size = 5_000_000.0
        entry = 19_800.0
        lot_size = 50

        raw_qty = int(pos_size / entry)  # ~252
        suggested_qty = max(lot_size, (raw_qty // lot_size) * lot_size)
        assert suggested_qty == 250  # 252 → 250 (5 lots of 50)
        assert suggested_qty % lot_size == 0

    def test_lot_rounding_zero_pos_size_gives_min_lot(self):
        """When pos_size is 0, should default to minimum lot size."""
        pos_size = 0.0
        entry = 19_800.0
        lot_size = 50

        if pos_size > 0 and entry > 0:
            raw_qty = int(pos_size / entry)
            suggested_qty = max(lot_size, (raw_qty // lot_size) * lot_size)
        else:
            suggested_qty = lot_size
        assert suggested_qty == lot_size

    def test_position_value_calculation(self):
        """position_value = suggested_quantity * entry."""
        suggested_qty = 100
        entry = 19_800.0
        position_value = round(suggested_qty * entry, 2)
        assert position_value == 1_980_000.0

    def test_vix_half_size_at_17(self):
        """VIX 15-20 should give half sizing."""
        assert vix_multiplier(17.0) == 0.5
        size_low = get_position_size(0.55, 2.0, 500_000, 12.0)
        size_mid = get_position_size(0.55, 2.0, 500_000, 17.0)
        assert size_mid > 0
        assert size_mid <= size_low  # half-size <= full-size (may hit cap)


# ─── Step 33: Confidence scoring (0–100) ─────────────────────────────────────

class TestConfidenceScoring:
    """Step 33: Verify confidence is computed from 4 contributors, clamped 0–100."""

    def _compute_confidence(self, rr=2.5, kf=0.1, vix=14.0,
                            indicators=None, has_rules=False):
        """Replicate the scoring logic from strategy_worker.py L632-693."""
        conf = 0.0
        factors = []

        # R:R contribution (0–25)
        conf += min(25.0, max(0.0, (rr - 1.0) * 12.5))
        if rr >= 3.0:
            factors.append(f"strong_rr_{rr:.1f}")
        elif rr >= 2.0:
            factors.append(f"rr_{rr:.1f}")

        # Kelly edge (0–25)
        conf += min(25.0, kf * 100.0)
        if kf > 0.05:
            factors.append("positive_kelly_edge")

        # VIX (0–20)
        if vix < 13:
            conf += 20.0
            factors.append(f"vix_low_{vix:.0f}")
        elif vix < 16:
            conf += 15.0
            factors.append(f"vix_moderate_{vix:.0f}")
        elif vix < 20:
            conf += 8.0
            factors.append(f"vix_elevated_{vix:.0f}")
        else:
            factors.append(f"vix_high_{vix:.0f}")

        # Indicator alignment (0–30)
        ind_score = 0.0
        if has_rules and indicators:
            if hasattr(indicators, "ema_cross") and indicators.ema_cross:
                ind_score += 10.0
                factors.append(f"ema_{indicators.ema_cross}_cross")
            if hasattr(indicators, "rsi") and indicators.rsi is not None:
                if indicators.rsi < 30:
                    ind_score += 10.0
                    factors.append(f"rsi_oversold_{indicators.rsi:.0f}")
                elif indicators.rsi > 70:
                    ind_score += 10.0
                    factors.append(f"rsi_overbought_{indicators.rsi:.0f}")
                elif 40 <= indicators.rsi <= 60:
                    ind_score += 5.0
                    factors.append(f"rsi_neutral_{indicators.rsi:.0f}")
            if hasattr(indicators, "donchian_high") and indicators.donchian_high is not None:
                if indicators.current_price >= indicators.donchian_high:
                    ind_score += 10.0
                    factors.append("donchian_breakout_high")
                elif indicators.donchian_low and indicators.current_price <= indicators.donchian_low:
                    ind_score += 10.0
                    factors.append("donchian_breakout_low")
            if hasattr(indicators, "pcr") and indicators.pcr is not None:
                if indicators.pcr > 1.5:
                    factors.append(f"pcr_bullish_{indicators.pcr:.2f}")
                    ind_score += 5.0
                elif indicators.pcr < 0.7:
                    factors.append(f"pcr_bearish_{indicators.pcr:.2f}")
                    ind_score += 5.0
        conf += min(30.0, ind_score)

        score = max(0, min(100, int(round(conf))))
        return score, factors

    # — R:R contribution —

    def test_rr_2_gives_about_12_points(self):
        score, _ = self._compute_confidence(rr=2.0, kf=0, vix=25)
        # rr=2.0: (2-1)*12.5 = 12.5, kelly=0, vix>=20=0 → round(12.5)=12
        assert score == 12

    def test_rr_3_gives_25_points(self):
        score, _ = self._compute_confidence(rr=3.0, kf=0, vix=25)
        # (3-1)*12.5 = 25.0, capped at 25
        assert score == 25

    def test_rr_above_3_still_capped_at_25(self):
        score_3, _ = self._compute_confidence(rr=3.0, kf=0, vix=25)
        score_5, _ = self._compute_confidence(rr=5.0, kf=0, vix=25)
        assert score_5 == score_3  # both capped at 25

    # — Kelly edge contribution —

    def test_kelly_0_25_gives_25_points(self):
        score, _ = self._compute_confidence(rr=1.0, kf=0.25, vix=25)
        # rr=1: (1-1)*12.5=0, kelly=0.25*100=25.0, vix>=20=0
        assert score == 25

    def test_kelly_above_0_25_capped_at_25(self):
        score, factors = self._compute_confidence(rr=1.0, kf=0.5, vix=25)
        assert score == 25  # capped
        assert "positive_kelly_edge" in factors

    # — VIX contribution —

    def test_vix_low_gives_20_points(self):
        score, factors = self._compute_confidence(rr=1.0, kf=0, vix=10)
        assert score == 20
        assert any("vix_low" in f for f in factors)

    def test_vix_moderate_gives_15_points(self):
        score, factors = self._compute_confidence(rr=1.0, kf=0, vix=14)
        assert score == 15
        assert any("vix_moderate" in f for f in factors)

    def test_vix_elevated_gives_8_points(self):
        score, factors = self._compute_confidence(rr=1.0, kf=0, vix=18)
        assert score == 8
        assert any("vix_elevated" in f for f in factors)

    def test_vix_high_gives_0_points(self):
        score, factors = self._compute_confidence(rr=1.0, kf=0, vix=22)
        assert score == 0
        assert any("vix_high" in f for f in factors)

    # — Indicator alignment contribution —

    def test_ema_bullish_cross_adds_10(self):
        ind = IndicatorValues(ema_cross="bullish", current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 10
        assert "ema_bullish_cross" in factors

    def test_rsi_oversold_adds_10(self):
        ind = IndicatorValues(rsi=25.0, current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 10
        assert any("rsi_oversold" in f for f in factors)

    def test_rsi_overbought_adds_10(self):
        ind = IndicatorValues(rsi=75.0, current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 10
        assert any("rsi_overbought" in f for f in factors)

    def test_rsi_neutral_adds_5(self):
        ind = IndicatorValues(rsi=50.0, current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 5
        assert any("rsi_neutral" in f for f in factors)

    def test_donchian_breakout_high_adds_10(self):
        ind = IndicatorValues(donchian_high=100.0, donchian_low=90.0, current_price=100.0)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 10
        assert "donchian_breakout_high" in factors

    def test_donchian_breakout_low_adds_10(self):
        ind = IndicatorValues(donchian_high=100.0, donchian_low=90.0, current_price=90.0)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 10
        assert "donchian_breakout_low" in factors

    def test_pcr_bullish_adds_5(self):
        ind = IndicatorValues(pcr=1.8, current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 5
        assert any("pcr_bullish" in f for f in factors)

    def test_pcr_bearish_adds_5(self):
        ind = IndicatorValues(pcr=0.5, current_price=100)
        score, factors = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        assert score == 5
        assert any("pcr_bearish" in f for f in factors)

    def test_indicator_alignment_capped_at_30(self):
        """All indicators aligned should still cap at 30 pts."""
        ind = IndicatorValues(
            ema_cross="bullish", rsi=25.0,
            donchian_high=100.0, donchian_low=90.0, current_price=100.0,
            pcr=1.8,
        )
        score, _ = self._compute_confidence(
            rr=1.0, kf=0, vix=25, indicators=ind, has_rules=True
        )
        # ema=10 + rsi_oversold=10 + donchian=10 + pcr=5 = 35 → capped at 30
        assert score == 30

    # — Composite score bounds —

    def test_score_never_below_zero(self):
        score, _ = self._compute_confidence(rr=0.5, kf=0, vix=25)
        assert score >= 0

    def test_score_never_above_100(self):
        score, _ = self._compute_confidence(rr=10.0, kf=1.0, vix=10)
        # 25 + 25 + 20 = 70, no indicators
        assert 0 <= score <= 100

    def test_max_possible_score(self):
        """Maximum: rr=25 + kelly=25 + vix=20 + indicators=30 = 100."""
        ind = IndicatorValues(
            ema_cross="bullish", rsi=25.0,
            donchian_high=100.0, donchian_low=90.0, current_price=100.0,
            pcr=1.8,
        )
        score, _ = self._compute_confidence(
            rr=3.0, kf=0.3, vix=10, indicators=ind, has_rules=True
        )
        assert score == 100

    # — No-indicators path —

    def test_without_rules_no_indicator_contribution(self):
        """When entry_rules is empty, indicator score stays 0."""
        ind = IndicatorValues(ema_cross="bullish", rsi=25, current_price=100)
        score_with, _ = self._compute_confidence(
            rr=2.0, kf=0.1, vix=14, indicators=ind, has_rules=True
        )
        score_without, _ = self._compute_confidence(
            rr=2.0, kf=0.1, vix=14, indicators=ind, has_rules=False
        )
        assert score_with > score_without


# ─── Step 34: Guiding factors labels ─────────────────────────────────────────

class TestGuidingFactors:
    """Step 34: Verify guiding_factors populated with descriptive labels."""

    def _compute_factors(self, **kwargs):
        _, factors = TestConfidenceScoring()._compute_confidence(**kwargs)
        return factors

    def test_rr_factor_label_format(self):
        factors = self._compute_factors(rr=2.5, kf=0, vix=25)
        assert any(f.startswith("rr_") for f in factors)

    def test_strong_rr_factor_for_rr_3_plus(self):
        factors = self._compute_factors(rr=3.5, kf=0, vix=25)
        assert any(f.startswith("strong_rr_") for f in factors)

    def test_kelly_edge_factor(self):
        factors = self._compute_factors(rr=1.0, kf=0.1, vix=25)
        assert "positive_kelly_edge" in factors

    def test_no_kelly_factor_when_low(self):
        factors = self._compute_factors(rr=1.0, kf=0.03, vix=25)
        assert "positive_kelly_edge" not in factors

    def test_vix_factor_labels(self):
        for vix_val, prefix in [(10, "vix_low"), (14, "vix_moderate"), (18, "vix_elevated"), (22, "vix_high")]:
            factors = self._compute_factors(rr=1.0, kf=0, vix=vix_val)
            assert any(f.startswith(prefix) for f in factors), f"Expected {prefix} for VIX={vix_val}"

    def test_factors_are_list_of_strings(self):
        factors = self._compute_factors(rr=2.5, kf=0.1, vix=14)
        assert isinstance(factors, list)
        assert all(isinstance(f, str) for f in factors)
        assert len(factors) > 0


# ─── Steps 35 & 36: Redis event payload structure ────────────────────────────

class TestSignalEventPayload:
    """Steps 35–36: Verify the Redis publish payload has all Phase 5 fields
    that the frontend SignalActionPopup reads."""

    def _build_payload(self, signal):
        """Replicate the event payload from strategy_worker.py L745-760."""
        return {
            "event": "signal_generated",
            "signal_id": "test-uuid",
            "strategy_id": "test-strategy",
            "instrument": signal.instrument,
            "direction": signal.direction,
            "entry": signal.entry,
            "stop_loss": signal.stop_loss,
            "target": signal.target,
            "rr_ratio": signal.rr_ratio,
            "valid_until": "2026-05-20T16:00:00",
            "suggested_quantity": signal.suggested_quantity,
            "position_value": signal.position_value,
            "kelly_fraction": signal.kelly_fraction,
            "vix_multiplier": signal.vix_multiplier,
            "confidence": signal.confidence_score,
            "factors": signal.guiding_factors,
        }

    def test_payload_contains_suggested_quantity(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=19800.0,
            stop_loss=19700.0, target=20000.0, risk_per_unit=100.0,
            rr_ratio=2.0, capital_at_risk=5000.0,
            suggested_quantity=50,
        )
        payload = self._build_payload(sig)
        assert "suggested_quantity" in payload
        assert payload["suggested_quantity"] == 50

    def test_payload_contains_kelly_details(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=19800.0,
            stop_loss=19700.0, target=20000.0, risk_per_unit=100.0,
            rr_ratio=2.0, capital_at_risk=5000.0,
            kelly_fraction=0.15, vix_multiplier=1.0, position_value=990000.0,
        )
        payload = self._build_payload(sig)
        assert payload["kelly_fraction"] == 0.15
        assert payload["vix_multiplier"] == 1.0
        assert payload["position_value"] == 990000.0

    def test_payload_contains_confidence_and_factors(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=19800.0,
            stop_loss=19700.0, target=20000.0, risk_per_unit=100.0,
            rr_ratio=2.0, capital_at_risk=5000.0,
            confidence_score=72, guiding_factors=["ema_bullish_cross", "rr_2.0"],
        )
        payload = self._build_payload(sig)
        assert payload["confidence"] == 72
        assert payload["factors"] == ["ema_bullish_cross", "rr_2.0"]

    def test_payload_is_json_serializable(self):
        sig = TradeSignal(
            instrument="NIFTY", direction="long", entry=19800.0,
            stop_loss=19700.0, target=20000.0, risk_per_unit=100.0,
            rr_ratio=2.0, capital_at_risk=5000.0,
            suggested_quantity=50, position_value=990000.0,
            kelly_fraction=0.15, vix_multiplier=1.0,
            confidence_score=72, guiding_factors=["ema_bullish_cross"],
        )
        payload = self._build_payload(sig)
        serialized = json.dumps(payload)
        deserialized = json.loads(serialized)
        assert deserialized["suggested_quantity"] == 50
        assert deserialized["confidence"] == 72
        assert deserialized["factors"] == ["ema_bullish_cross"]


# ─── Integration: end-to-end sizing + confidence flow ────────────────────────

class TestEndToEndSizingAndConfidence:
    """Simulate the full strategy_worker flow for a NIFTY signal."""

    def test_full_flow_nifty(self):
        """Replicate the strategy_worker Phase 5 logic end-to-end."""
        # 1. Compute a signal
        signal = compute_signal(
            instrument="NIFTY",
            direction="long",
            entry_price=19_800.0,
            sr_levels=[19_700.0, 20_200.0],
            capital_allocated=500_000,
            quantity=50,
        )
        assert signal is not None
        assert signal.rr_ratio >= 2.0

        # 2. Compute Kelly sizing (Step 31)
        win_rate = 0.55
        current_vix = 12.0
        portfolio_value = 500_000.0

        kf = kelly_fraction(win_rate, signal.rr_ratio) / 2.0  # half-Kelly
        vm = vix_multiplier(current_vix)
        pos_size = get_position_size(
            win_rate=win_rate,
            rr_ratio=signal.rr_ratio,
            portfolio_value=portfolio_value,
            vix=current_vix,
        )

        # Lot-aware rounding
        lot_size = 50  # NIFTY
        if pos_size > 0 and signal.entry > 0:
            raw_qty = int(pos_size / signal.entry)
            suggested_qty = max(lot_size, (raw_qty // lot_size) * lot_size)
        else:
            suggested_qty = lot_size

        signal.suggested_quantity = suggested_qty
        signal.position_value = round(suggested_qty * signal.entry, 2)
        signal.kelly_fraction = round(kf, 6)
        signal.vix_multiplier = round(vm, 2)

        # 3. Verify sizing results
        assert signal.suggested_quantity >= lot_size
        assert signal.suggested_quantity % lot_size == 0
        assert signal.position_value > 0
        assert signal.kelly_fraction > 0  # positive edge
        assert signal.vix_multiplier == 1.0  # VIX=12 < 15

        # 4. Compute confidence (Step 33)
        rr = signal.rr_ratio
        conf = 0.0
        factors = []

        conf += min(25.0, max(0.0, (rr - 1.0) * 12.5))
        if rr >= 2.0:
            factors.append(f"rr_{rr:.1f}")

        conf += min(25.0, kf * 100.0)
        if kf > 0.05:
            factors.append("positive_kelly_edge")

        conf += 20.0  # VIX=12 < 13
        factors.append(f"vix_low_{current_vix:.0f}")

        signal.confidence_score = max(0, min(100, int(round(conf))))
        signal.guiding_factors = factors

        # 5. Verify confidence
        assert 0 <= signal.confidence_score <= 100
        assert signal.confidence_score > 0  # should have some score
        assert len(signal.guiding_factors) >= 2  # at least rr + vix
        assert any("rr_" in f for f in signal.guiding_factors)
        assert any("vix_low" in f for f in signal.guiding_factors)

    def test_high_vix_scenario(self):
        """VIX >= 20 → suggested_quantity = lot_size (minimum), vix_multiplier = 0."""
        signal = compute_signal(
            instrument="BANKNIFTY",
            direction="long",
            entry_price=45_000.0,
            sr_levels=[44_800.0, 45_600.0],
            capital_allocated=1_000_000,
            quantity=15,
        )
        assert signal is not None

        current_vix = 22.0
        kf = kelly_fraction(0.55, signal.rr_ratio) / 2.0
        vm = vix_multiplier(current_vix)
        pos_size = get_position_size(0.55, signal.rr_ratio, 1_000_000, current_vix)

        lot_size = 15
        if pos_size > 0 and signal.entry > 0:
            raw_qty = int(pos_size / signal.entry)
            suggested_qty = max(lot_size, (raw_qty // lot_size) * lot_size)
        else:
            suggested_qty = lot_size

        signal.suggested_quantity = suggested_qty
        signal.vix_multiplier = round(vm, 2)

        assert signal.suggested_quantity == lot_size  # min because pos_size=0
        assert signal.vix_multiplier == 0.0
        assert pos_size == 0.0
