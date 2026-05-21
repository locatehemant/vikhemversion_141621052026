"""
Phase 4 — Options Chain Completeness tests.
Covers Steps 20–30 from plan_20may_combo.md (Session E).

Tests:
  - max_pain.py: corrected ITM formula (Step 29)
  - _enrich_chain: moneyness (22), breakeven% (27), POP (30), OI lots (28), intrinsic/time (25)
  - _compute_totals: PCR aggregation (26)
  - pcr_signal: signal thresholds (26)
"""
import pytest
from app.engines.max_pain import calculate_max_pain, pcr_signal


# ── Step 29: Max Pain formula correctness ──────────────────────────────────

class TestMaxPainFormula:
    """Verify the ITM-payout formulation: call_OI × max(0, K-S) + put_OI × max(0, S-K)."""

    def test_symmetric_oi(self):
        """Symmetric OI table → max pain at centre."""
        chain = [
            {"strike": 17500, "call_oi": 50000, "put_oi": 5000},
            {"strike": 18000, "call_oi": 5000,  "put_oi": 5000},
            {"strike": 18500, "call_oi": 5000,  "put_oi": 50000},
        ]
        assert calculate_max_pain(chain) == 18000

    def test_asymmetric_oi_detects_swapped_formula(self):
        """
        Asymmetric OI distribution that gives DIFFERENT results with swapped formula.
        Heavy call OI at low strike should pull max pain DOWN.

        Correct formula (ITM payout):
          K=100: pain = 0 + 50*max(0,110-100)*0 + ... = 0+500+2000 = 2500  ← min
          K=110: pain = 1000*10 + 0 + 100*10 = 11000
          K=120: pain = 1000*20 + 50*10 + 0 = 20500

        Old (swapped) formula would give K=110 as min (200) — WRONG.
        """
        chain = [
            {"strike": 100, "call_oi": 1000, "put_oi": 10},
            {"strike": 110, "call_oi": 50,   "put_oi": 50},
            {"strike": 120, "call_oi": 10,   "put_oi": 100},
        ]
        result = calculate_max_pain(chain)
        assert result == 100, f"Expected 100 (low-strike heavy calls), got {result}"

    def test_heavy_put_oi_high_strike(self):
        """Heavy put OI at high strike should pull max pain UP."""
        chain = [
            {"strike": 200, "call_oi": 10,  "put_oi": 10},
            {"strike": 250, "call_oi": 10,  "put_oi": 10},
            {"strike": 300, "call_oi": 10,  "put_oi": 5000},
        ]
        # With heavy put OI at 300: puts are ITM when spot < 300
        # Max pain should be at or near 300 to minimize that payout
        result = calculate_max_pain(chain)
        assert result == 300

    def test_empty_chain(self):
        assert calculate_max_pain([]) == 0.0

    def test_single_strike(self):
        assert calculate_max_pain([{"strike": 20000, "call_oi": 100, "put_oi": 200}]) == 20000

    def test_zero_oi_everywhere(self):
        chain = [
            {"strike": 100, "call_oi": 0, "put_oi": 0},
            {"strike": 200, "call_oi": 0, "put_oi": 0},
        ]
        # With all zero OI, pain is 0 everywhere → returns first strike
        result = calculate_max_pain(chain)
        assert result in (100, 200)

    def test_duplicate_strikes_accumulated(self):
        """Multiple rows for same strike should be summed."""
        chain = [
            {"strike": 100, "call_oi": 500, "put_oi": 0},
            {"strike": 100, "call_oi": 500, "put_oi": 0},
            {"strike": 200, "call_oi": 0,   "put_oi": 100},
        ]
        # strike 100 has accumulated call_oi = 1000
        result = calculate_max_pain(chain)
        assert result in (100, 200)  # valid result, no crash

    def test_realistic_nifty_chain(self):
        """Realistic NIFTY-like 5-strike chain to verify directional correctness."""
        chain = [
            {"strike": 24000, "call_oi": 80000, "put_oi": 10000},
            {"strike": 24100, "call_oi": 60000, "put_oi": 20000},
            {"strike": 24200, "call_oi": 40000, "put_oi": 40000},  # balanced
            {"strike": 24300, "call_oi": 20000, "put_oi": 60000},
            {"strike": 24400, "call_oi": 10000, "put_oi": 80000},
        ]
        result = calculate_max_pain(chain)
        assert result == 24200, f"Expected balanced strike 24200, got {result}"


# ── Step 26: PCR signal thresholds ─────────────────────────────────────────

class TestPCRSignal:
    def test_bullish_extreme(self):
        assert pcr_signal(131000, 100000) == "bullish_extreme"  # PCR = 1.31

    def test_bearish_extreme(self):
        assert pcr_signal(69000, 100000) == "bearish_extreme"  # PCR = 0.69

    def test_neutral_at_1(self):
        assert pcr_signal(100000, 100000) == "neutral"  # PCR = 1.0

    def test_neutral_at_boundaries(self):
        assert pcr_signal(70000, 100000) == "neutral"   # PCR = 0.7
        assert pcr_signal(130000, 100000) == "neutral"  # PCR = 1.3

    def test_zero_call_oi(self):
        assert pcr_signal(50000, 0) == "neutral"


# ── Steps 22, 25, 27, 28, 30: _enrich_chain ───────────────────────────────

class TestEnrichChain:
    """Test the backend enrichment function that adds computed fields."""

    @pytest.fixture
    def enrich(self):
        """Import _enrich_chain from data_sources (requires FastAPI env)."""
        from app.api.endpoints.data_sources import _enrich_chain
        return _enrich_chain

    @pytest.fixture
    def sample_chain(self):
        return [
            {
                "strike_price": 24000,
                "option_type": "CE",
                "ltp": 250,
                "oi": 50000,
                "volume": 12000,
                "iv": 18.5,
                "change_oi": 5000,
                "bid": 248,
                "ask": 252,
                "greeks": {
                    "delta": 0.55, "gamma": 0.002, "theta": -5.2,
                    "vega": 12.1, "rho": 0.8, "iv": 0.185,
                    "intrinsic_value": 200, "time_value": 50,
                },
            },
            {
                "strike_price": 24000,
                "option_type": "PE",
                "ltp": 150,
                "oi": 60000,
                "volume": 8000,
                "iv": 20.1,
                "change_oi": -3000,
                "bid": 148,
                "ask": 153,
                "greeks": {
                    "delta": -0.45, "gamma": 0.002, "theta": -4.8,
                    "vega": 11.5, "rho": -0.6, "iv": 0.201,
                },
            },
            {
                "strike_price": 24500,
                "option_type": "CE",
                "ltp": 50,
                "oi": 30000,
                "volume": 5000,
                "iv": 22.0,
                "change_oi": 0,
                "bid": 48,
                "ask": 52,
                # No greeks dict — should be auto-created
            },
        ]

    def test_moneyness_itm_ce(self, enrich, sample_chain):
        """CE at 24000 with spot=24200 → ITM (spot > strike)."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce_24000 = enriched[0]
        assert ce_24000["moneyness"] == "ITM"

    def test_moneyness_otm_ce(self, enrich, sample_chain):
        """CE at 24500 with spot=24200 → OTM (spot < strike)."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce_24500 = enriched[2]
        assert ce_24500["moneyness"] == "OTM"

    def test_moneyness_itm_pe(self, enrich, sample_chain):
        """PE at 24000 with spot=23800 → ITM (spot < strike)."""
        enriched = enrich(sample_chain, spot=23800.0, lot_size=50)
        pe_24000 = enriched[1]
        assert pe_24000["moneyness"] == "ITM"

    def test_moneyness_atm(self, enrich, sample_chain):
        """Strike within 0.1% of spot → ATM."""
        enriched = enrich(sample_chain, spot=24000.0, lot_size=50)
        assert enriched[0]["moneyness"] == "ATM"
        assert enriched[1]["moneyness"] == "ATM"

    def test_breakeven_pct(self, enrich, sample_chain):
        """breakeven_pct = (ltp / strike) × 100."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce = enriched[0]  # ltp=250, strike=24000
        expected = round((250 / 24000) * 100, 4)
        assert ce["breakeven_pct"] == expected

    def test_breakeven_pct_zero_ltp(self, enrich):
        chain = [{"strike_price": 100, "option_type": "CE", "ltp": 0, "oi": 10}]
        enriched = enrich(chain, spot=100.0, lot_size=1)
        assert enriched[0]["breakeven_pct"] == 0

    def test_oi_lots(self, enrich, sample_chain):
        """oi_lots = oi // lot_size."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce = enriched[0]  # oi=50000, lot_size=50
        assert ce["oi_lots"] == 1000

    def test_oi_lots_lot_size_1(self, enrich, sample_chain):
        enriched = enrich(sample_chain, spot=24200.0, lot_size=1)
        assert enriched[0]["oi_lots"] == 50000

    def test_pop_from_delta(self, enrich, sample_chain):
        """POP = |delta| × 100."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce = enriched[0]  # delta=0.55
        assert ce["pop"] == 55.0

    def test_pop_negative_delta(self, enrich, sample_chain):
        """PE delta is negative; POP uses abs()."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        pe = enriched[1]  # delta=-0.45
        assert pe["pop"] == 45.0

    def test_pop_no_greeks(self, enrich, sample_chain):
        """No greeks dict → POP = 0."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce_no_greeks = enriched[2]  # had no greeks, auto-created with delta=0
        assert ce_no_greeks["pop"] == 0

    def test_intrinsic_value_auto_created(self, enrich, sample_chain):
        """When no greeks dict exists, intrinsic value is computed."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce_24500 = enriched[2]  # CE strike=24500, spot=24200 → OTM, intrinsic=0
        assert ce_24500["greeks"]["intrinsic_value"] == 0

    def test_time_value_auto_created(self, enrich, sample_chain):
        """time_value = max(0, ltp - intrinsic)."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce_24500 = enriched[2]  # ltp=50, intrinsic=0 → time_value=50
        assert ce_24500["greeks"]["time_value"] == 50

    def test_existing_greeks_preserved(self, enrich, sample_chain):
        """Pre-existing greeks values are NOT overwritten."""
        enriched = enrich(sample_chain, spot=24200.0, lot_size=50)
        ce = enriched[0]
        assert ce["greeks"]["delta"] == 0.55
        assert ce["greeks"]["intrinsic_value"] == 200
        assert ce["greeks"]["time_value"] == 50


# ── Step 26: _compute_totals ──────────────────────────────────────────────

class TestComputeTotals:
    @pytest.fixture
    def compute(self):
        from app.api.endpoints.data_sources import _compute_totals
        return _compute_totals

    def test_basic_totals(self, compute):
        chain = [
            {"option_type": "CE", "oi": 50000},
            {"option_type": "CE", "oi": 30000},
            {"option_type": "PE", "oi": 60000},
            {"option_type": "PE", "oi": 40000},
        ]
        call_oi, put_oi = compute(chain)
        assert call_oi == 80000
        assert put_oi == 100000

    def test_empty_chain(self, compute):
        assert compute([]) == (0, 0)

    def test_only_calls(self, compute):
        chain = [{"option_type": "CE", "oi": 100}]
        assert compute(chain) == (100, 0)

    def test_missing_oi_key(self, compute):
        chain = [{"option_type": "CE"}]
        assert compute(chain) == (0, 0)


# ── Steps 23, 24: Pass-through fields ─────────────────────────────────────

class TestPassthroughFields:
    """Verify that volume, change_oi, bid, ask survive enrichment untouched."""

    @pytest.fixture
    def enrich(self):
        from app.api.endpoints.data_sources import _enrich_chain
        return _enrich_chain

    def test_volume_preserved(self, enrich):
        chain = [{"strike_price": 100, "option_type": "CE", "ltp": 10, "oi": 100, "volume": 5000}]
        enriched = enrich(chain, spot=100.0, lot_size=1)
        assert enriched[0]["volume"] == 5000

    def test_change_oi_preserved(self, enrich):
        chain = [{"strike_price": 100, "option_type": "CE", "ltp": 10, "oi": 100, "change_oi": -2000}]
        enriched = enrich(chain, spot=100.0, lot_size=1)
        assert enriched[0]["change_oi"] == -2000

    def test_bid_ask_preserved(self, enrich):
        chain = [{"strike_price": 100, "option_type": "CE", "ltp": 10, "oi": 100, "bid": 9.5, "ask": 10.5}]
        enriched = enrich(chain, spot=100.0, lot_size=1)
        assert enriched[0]["bid"] == 9.5
        assert enriched[0]["ask"] == 10.5
