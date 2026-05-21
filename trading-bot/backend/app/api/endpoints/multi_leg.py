"""
Multi-leg options builder API endpoints.

Provides:
  - POST /options/multi-leg/build   — build from template with real market data
  - POST /options/multi-leg/payoff  — compute payoff curve for custom legs
  - POST /options/multi-leg/analyze — full position analysis
  - GET  /options/multi-leg/chain   — fetch options chain for strike picker
"""
import json
import logging
import math
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from scipy.stats import norm

from app.api.deps import CurrentUser, RedisClient
from app.core.config import get_settings
from app.engines.greeks_engine import black_scholes_greeks
from app.engines.multi_leg_builder import (
    Leg,
    MultiLegStrategy,
    bull_call_spread,
    bear_put_spread,
    iron_condor,
    straddle,
    strangle,
    payoff_at_expiry,
)
from app.schemas.multi_leg import (
    MultiLegBuildRequest,
    MultiLegBuildResponse,
    PayoffCurveRequest,
    PayoffCurveResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    LegDetail,
    GreeksAggregate,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/options", tags=["options"])
settings = get_settings()


def _normalize_chain(chain: list[dict], spot: float) -> list[dict]:
    """
    Normalize option chain items to ensure 'premium' and 'greeks' fields exist.

    NSE Live returns 'ltp' for premium and no greeks; the synthetic generator
    already provides both. This function fills in missing fields using
    Black-Scholes pricing when IV and spot are available.
    """
    from app.engines.greeks_engine import compute_greeks, GreeksInput

    normalized = []
    for item in chain:
        entry = dict(item)

        # Map 'ltp' → 'premium' if premium is missing
        if entry.get("premium") is None and entry.get("ltp") is not None:
            entry["premium"] = float(entry["ltp"])

        # Compute Greeks if missing and we have enough data
        if entry.get("greeks") is None and spot > 0:
            iv = float(entry.get("iv", 0))
            strike = float(entry.get("strike_price", 0))
            opt_type = entry.get("option_type", "CE")

            if iv > 0 and strike > 0:
                # NSE returns IV as percentage (e.g. 18.5 means 18.5%), convert to decimal
                iv_decimal = iv / 100.0 if iv > 1 else iv
                try:
                    g = compute_greeks(GreeksInput(
                        option_type=opt_type,
                        spot=spot,
                        strike=strike,
                        expiry_days=max(int(entry.get("days_to_expiry", 7)), 1),
                        iv=iv_decimal,
                    ))
                    entry["greeks"] = {
                        "delta": round(g.delta, 4),
                        "gamma": round(g.gamma, 6),
                        "theta": round(g.theta, 2),
                        "vega": round(g.vega, 2),
                    }
                    # Also fill premium from BS if still missing
                    if entry.get("premium") is None:
                        entry["premium"] = round(g.intrinsic_value + g.time_value, 2)
                except Exception:
                    pass

        normalized.append(entry)
    return normalized


async def _get_chain_data(underlying: str, redis: RedisClient) -> dict:
    """Fetch options chain from Redis cache or generate synthetic."""
    from app.data.source_manager import _is_crypto

    cache_key = f"options_chain:{underlying.upper()}"
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        # Normalize: ensure each item has 'premium' and 'greeks' fields
        data["chain"] = _normalize_chain(data.get("chain", []), data.get("spot", 0))
        return data

    settings = get_settings()

    # Crypto underlyings → Delta Exchange
    if _is_crypto(underlying):
        base = underlying.upper().replace("USDT", "").replace("USDC", "").replace("-PERP", "")
        if settings.delta_api_key:
            try:
                from app.brokers.delta_adapter import DeltaAdapter
                delta = DeltaAdapter()
                chain = await delta.get_option_chain(base)
                if chain:
                    chain = _normalize_chain(chain, 0)
                    return {
                        "chain": chain,
                        "spot": 0,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "source": "delta",
                    }
            except Exception:
                pass
        raise HTTPException(404, f"No crypto options chain for {underlying}. Configure DELTA_API_KEY.")

    # Try Dhan first (primary data source)
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            expiries = await dhan.get_expiry_list(underlying)
            if expiries:
                oc = await dhan.get_option_chain(underlying, expiries[0])
                if oc and oc.get("chain"):
                    spot = oc.get("spot", 0)
                    chain = _normalize_chain(oc["chain"], spot)
                    return {
                        "chain": chain,
                        "spot": spot,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
        except Exception:
            pass

    # Fallback: NSE Live option chain (jugaad-data)
    try:
        from app.data.nse_data import get_option_chain
        oc = get_option_chain(underlying)
        if oc and oc.get("chain"):
            spot = oc.get("spot", 0)
            chain = _normalize_chain(oc["chain"], spot)
            return {
                "chain": chain,
                "spot": spot,
                "timestamp": oc.get("timestamp"),
            }
    except Exception:
        pass

    # Last resort: Generate synthetic chain from spot price
    spot_price = None

    # Try Dhan for spot price
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            ltp_map = await dhan.get_ltp([underlying])
            ltp = ltp_map.get(underlying)
            if ltp and ltp > 0:
                spot_price = ltp
        except Exception:
            pass

    # Fallback: NSE for spot price
    if spot_price is None:
        from app.data.nse_data import get_realtime_price
        price_data = get_realtime_price(underlying)
        if price_data and price_data.get("close"):
            spot_price = price_data["close"]

    if not spot_price:
        raise HTTPException(404, f"No price data for {underlying}")

    from app.engines.greeks_engine import compute_greeks, GreeksInput

    spot = spot_price
    step = round(spot * 0.01, -1) or 50
    strikes = [spot + (i - 7) * step for i in range(15)]
    chain = []
    for strike_price in strikes:
        for opt_type in ["CE", "PE"]:
            inp = GreeksInput(
                option_type=opt_type,
                spot=spot,
                strike=strike_price,
                expiry_days=7,
                iv=0.18,
            )
            g = compute_greeks(inp)
            premium = g.intrinsic_value + g.time_value
            chain.append({
                "strike_price": strike_price,
                "option_type": opt_type,
                "underlying_price": spot,
                "premium": round(premium, 2),
                "days_to_expiry": 7,
                "iv": 0.18,
                "greeks": {
                    "delta": g.delta,
                    "gamma": g.gamma,
                    "theta": g.theta,
                    "vega": g.vega,
                },
            })
    return {
        "chain": chain,
        "spot": spot,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }



def _find_atm_strike(chain: list[dict], spot: float) -> float:
    """Find the strike closest to current spot."""
    strikes = sorted(set(item["strike_price"] for item in chain))
    return min(strikes, key=lambda s: abs(s - spot))


def _get_premium(chain: list[dict], strike: float, opt_type: str) -> float:
    """Get premium for a specific strike and option type from chain."""
    for item in chain:
        if item["strike_price"] == strike and item["option_type"] == opt_type:
            return item.get("premium", 0.0)
    return 0.0


def _get_greeks(chain: list[dict], strike: float, opt_type: str) -> dict:
    """Get greeks dict for a specific strike and option type."""
    for item in chain:
        if item["strike_price"] == strike and item["option_type"] == opt_type:
            return item.get("greeks", {})
    return {}


def _compute_payoff_curve(strategy: MultiLegStrategy, spot: float, range_pct: float = 10.0) -> list[dict]:
    """Generate payoff curve points."""
    points = []
    low = spot * (1 - range_pct / 100)
    high = spot * (1 + range_pct / 100)
    num_points = 80
    step = (high - low) / num_points
    s = low
    while s <= high:
        pnl = payoff_at_expiry(strategy, s)
        points.append({"spot": round(s, 2), "pnl": round(pnl, 2)})
        s += step
    return points


def _aggregate_greeks(legs_greeks: list[tuple[str, dict]]) -> GreeksAggregate:
    """Aggregate greeks across legs. legs_greeks = [(action, greeks_dict), ...]"""
    net_delta = net_gamma = net_theta = net_vega = 0.0
    for action, g in legs_greeks:
        sign = 1.0 if action == "buy" else -1.0
        net_delta += sign * g.get("delta", 0.0)
        net_gamma += sign * g.get("gamma", 0.0)
        net_theta += sign * g.get("theta", 0.0)
        net_vega += sign * g.get("vega", 0.0)
    return GreeksAggregate(
        net_delta=round(net_delta, 4),
        net_gamma=round(net_gamma, 6),
        net_theta=round(net_theta, 2),
        net_vega=round(net_vega, 2),
    )


def _compute_theoretical_payoff(
    legs: list[Leg],
    spot: float,
    days_to_expiry: int,
    iv: float,
    lot_size: int,
    range_pct: float = 10.0,
) -> list[dict]:
    """Compute theoretical P&L curve at a given DTE using Black-Scholes pricing."""
    points = []
    low = spot * (1 - range_pct / 100)
    high = spot * (1 + range_pct / 100)
    num_points = 80
    step = (high - low) / num_points
    t = max(days_to_expiry, 1) / 365.0

    s = low
    while s <= high:
        total = 0.0
        for leg in legs:
            flag = "c" if leg.option_type == "call" else "p"
            g = black_scholes_greeks(flag=flag, S=s, K=leg.strike, t=t, r=0.065, sigma=iv)
            theo_price = g.intrinsic_value + g.time_value
            if leg.action == "buy":
                total += (theo_price - leg.premium) * lot_size
            else:
                total += (leg.premium - theo_price) * lot_size
        points.append({"spot": round(s, 2), "pnl": round(total, 2)})
        s += step
    return points


def _compute_pop(
    payoff_curve: list[dict],
    spot: float,
    days_to_expiry: int,
    iv: float,
) -> float | None:
    """Estimate probability of profit from the payoff curve using lognormal distribution."""
    if not payoff_curve or iv <= 0 or days_to_expiry <= 0:
        return None

    t = days_to_expiry / 365.0
    sigma_sqrt_t = iv * math.sqrt(t)
    if sigma_sqrt_t == 0:
        return None

    # Count probability mass where P&L > 0
    total_prob = 0.0
    profit_prob = 0.0
    for i in range(len(payoff_curve)):
        s = payoff_curve[i]["spot"]
        if s <= 0:
            continue
        # Lognormal probability density
        d = (math.log(s / spot) - (-0.5 * iv**2) * t) / sigma_sqrt_t
        pdf_val = norm.pdf(d) / (s * sigma_sqrt_t)
        total_prob += pdf_val
        if payoff_curve[i]["pnl"] > 0:
            profit_prob += pdf_val

    return round(profit_prob / total_prob, 4) if total_prob > 0 else None


@router.get("/multi-leg/chain")
async def get_options_chain_for_builder(
    underlying: str,
    user: CurrentUser,
    redis: RedisClient,
) -> dict:
    """Fetch options chain data for the strike chain picker UI."""
    data = await _get_chain_data(underlying, redis)
    chain = data.get("chain", [])
    spot = data.get("spot", 0)

    # Organize by strike for the picker
    strikes_set = sorted(set(item["strike_price"] for item in chain))
    atm = _find_atm_strike(chain, spot) if chain else spot

    return {
        "underlying": underlying,
        "spot": spot,
        "atm_strike": atm,
        "strikes": strikes_set,
        "chain": chain,
        "timestamp": data.get("timestamp"),
    }


@router.post("/multi-leg/build", response_model=MultiLegBuildResponse)
async def build_strategy(
    request: MultiLegBuildRequest,
    user: CurrentUser,
    redis: RedisClient,
) -> MultiLegBuildResponse:
    """Build a multi-leg strategy from a template using real market data."""
    data = await _get_chain_data(request.underlying, redis)
    chain = data.get("chain", [])
    spot = data.get("spot", 0)

    if not chain or not spot:
        raise HTTPException(404, "No options chain data available")

    atm = _find_atm_strike(chain, spot)
    strikes = sorted(set(item["strike_price"] for item in chain))
    atm_idx = strikes.index(atm) if atm in strikes else len(strikes) // 2

    # Apply ATM offset
    atm_idx = max(0, min(len(strikes) - 1, atm_idx + request.atm_offset))
    atm = strikes[atm_idx]

    expiry = request.expiry or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lot_size = request.lot_size
    wing = request.wing_width

    try:
        if request.template == "bull_call_spread":
            lower = atm
            upper_idx = min(atm_idx + wing, len(strikes) - 1)
            upper = strikes[upper_idx]
            result = bull_call_spread(
                lower, upper,
                _get_premium(chain, lower, "CE"),
                _get_premium(chain, upper, "CE"),
                expiry, lot_size,
            )
        elif request.template == "bear_put_spread":
            upper = atm
            lower_idx = max(atm_idx - wing, 0)
            lower = strikes[lower_idx]
            result = bear_put_spread(
                upper, lower,
                _get_premium(chain, upper, "PE"),
                _get_premium(chain, lower, "PE"),
                expiry, lot_size,
            )
        elif request.template == "iron_condor":
            put_short_idx = max(atm_idx - wing, 0)
            put_long_idx = max(atm_idx - wing * 2, 0)
            call_short_idx = min(atm_idx + wing, len(strikes) - 1)
            call_long_idx = min(atm_idx + wing * 2, len(strikes) - 1)
            result = iron_condor(
                strikes[put_long_idx], strikes[put_short_idx],
                strikes[call_short_idx], strikes[call_long_idx],
                _get_premium(chain, strikes[put_long_idx], "PE"),
                _get_premium(chain, strikes[put_short_idx], "PE"),
                _get_premium(chain, strikes[call_short_idx], "CE"),
                _get_premium(chain, strikes[call_long_idx], "CE"),
                expiry, lot_size,
            )
        elif request.template == "straddle":
            result = straddle(
                atm,
                _get_premium(chain, atm, "CE"),
                _get_premium(chain, atm, "PE"),
                expiry, lot_size,
            )
        elif request.template == "strangle":
            call_idx = min(atm_idx + wing, len(strikes) - 1)
            put_idx = max(atm_idx - wing, 0)
            result = strangle(
                strikes[call_idx], strikes[put_idx],
                _get_premium(chain, strikes[call_idx], "CE"),
                _get_premium(chain, strikes[put_idx], "PE"),
                expiry, lot_size,
            )
        else:
            raise HTTPException(400, f"Unknown template: {request.template}")
    except Exception as e:
        logger.exception("Failed to build multi-leg strategy")
        raise HTTPException(500, f"Strategy build failed: {str(e)}")

    # Build leg details with greeks
    legs_detail = []
    legs_greeks = []
    for leg in result.legs:
        opt_code = "CE" if leg.option_type == "call" else "PE"
        greeks = _get_greeks(chain, leg.strike, opt_code)
        legs_detail.append(LegDetail(
            action=leg.action,
            option_type=leg.option_type,
            strike=leg.strike,
            premium=leg.premium,
            expiry=leg.expiry,
            greeks=greeks,
            iv=greeks.get("iv", 0.18),
        ))
        legs_greeks.append((leg.action, greeks))

    payoff_curve = _compute_payoff_curve(result, spot)
    greeks_agg = _aggregate_greeks(legs_greeks)

    return MultiLegBuildResponse(
        strategy_type=result.strategy_type,
        legs=legs_detail,
        net_premium=round(result.net_premium, 2),
        max_profit=round(result.max_profit, 2) if result.max_profit != float("inf") else 999999.0,
        max_loss=round(result.max_loss, 2),
        upper_breakeven=round(result.upper_breakeven, 2) if result.upper_breakeven else None,
        lower_breakeven=round(result.lower_breakeven, 2) if result.lower_breakeven else None,
        lot_size=lot_size,
        greeks_aggregate=greeks_agg,
        payoff_curve=payoff_curve,
    )


@router.post("/multi-leg/payoff", response_model=PayoffCurveResponse)
async def get_payoff_curve(
    request: PayoffCurveRequest,
    user: CurrentUser,
) -> PayoffCurveResponse:
    """Compute payoff curve for custom legs — at expiry + theoretical at T-3, T-7."""
    legs = [
        Leg(
            action=l.action,
            option_type=l.option_type,
            strike=l.strike,
            premium=l.premium,
            expiry="custom",
        )
        for l in request.legs
    ]
    strategy = MultiLegStrategy(
        strategy_type="custom",
        legs=legs,
        net_premium=sum(l.premium * (1 if l.action == "buy" else -1) for l in legs),
        max_profit=0,
        max_loss=0,
        upper_breakeven=None,
        lower_breakeven=None,
        lot_size=request.lot_size,
    )

    payoff_curve = _compute_payoff_curve(strategy, request.spot, request.spot_range_pct)

    # Multi-timeframe theoretical curves
    dte = request.days_to_expiry
    at_t_minus_3 = _compute_theoretical_payoff(
        legs, request.spot, max(dte - 3, 1), request.iv, request.lot_size, request.spot_range_pct,
    ) if dte > 3 else []
    at_t_minus_7 = _compute_theoretical_payoff(
        legs, request.spot, dte, request.iv, request.lot_size, request.spot_range_pct,
    )

    # Derive max profit/loss and breakevens from curve
    pnls = [p["pnl"] for p in payoff_curve]
    max_profit = max(pnls) if pnls else 0
    max_loss = abs(min(pnls)) if pnls else 0

    breakevens = []
    for i in range(1, len(payoff_curve)):
        prev = payoff_curve[i - 1]["pnl"]
        curr = payoff_curve[i]["pnl"]
        if (prev <= 0 <= curr) or (curr <= 0 <= prev):
            prev_spot = payoff_curve[i - 1]["spot"]
            curr_spot = payoff_curve[i]["spot"]
            if curr - prev != 0:
                be = prev_spot + (0 - prev) * (curr_spot - prev_spot) / (curr - prev)
                breakevens.append(round(be, 2))

    pop = _compute_pop(payoff_curve, request.spot, dte, request.iv)

    return PayoffCurveResponse(
        at_expiry=payoff_curve,
        at_t_minus_3=at_t_minus_3,
        at_t_minus_7=at_t_minus_7,
        breakevens=breakevens,
        max_profit=round(max_profit, 2),
        max_loss=round(max_loss, 2),
        probability_of_profit=pop,
    )


@router.post("/multi-leg/analyze", response_model=AnalyzeResponse)
async def analyze_position(
    request: AnalyzeRequest,
    user: CurrentUser,
    redis: RedisClient,
) -> AnalyzeResponse:
    """Full position analysis with greeks."""
    # Get spot price
    spot = request.spot
    if not spot:
        data = await _get_chain_data(request.underlying, redis)
        spot = data.get("spot", 0)
        if not spot:
            raise HTTPException(404, "Cannot determine spot price")

    legs = [
        Leg(
            action=l.action,
            option_type=l.option_type,
            strike=l.strike,
            premium=l.premium,
            expiry="custom",
        )
        for l in request.legs
    ]
    strategy = MultiLegStrategy(
        strategy_type="custom",
        legs=legs,
        net_premium=sum(l.premium * (1 if l.action == "buy" else -1) for l in legs),
        max_profit=0,
        max_loss=0,
        upper_breakeven=None,
        lower_breakeven=None,
        lot_size=request.lot_size,
    )

    payoff_curve = _compute_payoff_curve(strategy, spot)
    pnls = [p["pnl"] for p in payoff_curve]
    max_profit = max(pnls) if pnls else 0
    max_loss = abs(min(pnls)) if pnls else 0

    # Breakevens
    breakevens = []
    for i in range(1, len(payoff_curve)):
        prev = payoff_curve[i - 1]["pnl"]
        curr = payoff_curve[i]["pnl"]
        if (prev <= 0 <= curr) or (curr <= 0 <= prev):
            prev_spot = payoff_curve[i - 1]["spot"]
            curr_spot = payoff_curve[i]["spot"]
            if curr - prev != 0:
                be = prev_spot + (0 - prev) * (curr_spot - prev_spot) / (curr - prev)
                breakevens.append(round(be, 2))

    upper_be = max(breakevens) if breakevens else None
    lower_be = min(breakevens) if breakevens else None

    # Greeks — try to get from chain
    greeks_data = []
    try:
        chain_data = await _get_chain_data(request.underlying, redis)
        chain = chain_data.get("chain", [])
        for l in request.legs:
            opt_code = "CE" if l.option_type == "call" else "PE"
            g = _get_greeks(chain, l.strike, opt_code)
            greeks_data.append((l.action, g))
    except Exception:
        greeks_data = [(l.action, {}) for l in request.legs]

    greeks_agg = _aggregate_greeks(greeks_data)

    return AnalyzeResponse(
        net_premium=round(strategy.net_premium, 2),
        max_profit=round(max_profit, 2),
        max_loss=round(max_loss, 2),
        upper_breakeven=upper_be,
        lower_breakeven=lower_be,
        greeks_aggregate=greeks_agg,
        payoff_curve=payoff_curve,
    )
