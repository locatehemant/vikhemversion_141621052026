/**
 * MultiLegBuilder — visual builder for options spreads and combinations.
 * Phase A: template-based builds with real market data.
 * Phase B: custom leg construction, strike chain picker, Greeks summary,
 *          multi-timeframe payoff chart.
 */
import React, { useState, useCallback, useEffect, useRef } from 'react'
import {
  Area, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine, Legend, Line, ComposedChart,
} from 'recharts'
import { multiLegApi } from '@/api'
import { GreeksSummary } from './GreeksSummary'
import { StrikeChainPicker } from './StrikeChainPicker'
import toast from 'react-hot-toast'

type StrategyTemplate = 'bull_call_spread' | 'bear_put_spread' | 'iron_condor' | 'straddle' | 'strangle'
type BuildMode = 'template' | 'custom'

interface LegDetail {
  action: string
  option_type: string
  strike: number
  premium: number
  expiry: string
  greeks: Record<string, number>
  iv: number
}

interface GreeksAgg {
  net_delta: number
  net_gamma: number
  net_theta: number
  net_vega: number
}

interface BuildResult {
  strategy_type: string
  legs: LegDetail[]
  net_premium: number
  max_profit: number
  max_loss: number
  upper_breakeven: number | null
  lower_breakeven: number | null
  lot_size: number
  greeks_aggregate: GreeksAgg
  payoff_curve: Array<{ spot: number; pnl: number }>
}

interface CustomLeg {
  action: 'buy' | 'sell'
  option_type: 'call' | 'put'
  strike: number
  premium: number
  quantity: number
}

interface ChainItem {
  strike_price: number
  option_type: string
  premium?: number
  greeks?: Record<string, number>
  iv?: number
  oi?: number
}

interface PayoffResult {
  at_expiry: Array<{ spot: number; pnl: number }>
  at_t_minus_3: Array<{ spot: number; pnl: number }>
  at_t_minus_7: Array<{ spot: number; pnl: number }>
  breakevens: number[]
  max_profit: number
  max_loss: number
  probability_of_profit: number | null
}

const UNDERLYINGS = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'RELIANCE', 'SENSEX', 'BTCUSDT']
const TEMPLATES: StrategyTemplate[] = ['bull_call_spread', 'bear_put_spread', 'iron_condor', 'straddle', 'strangle']

export const MultiLegBuilder: React.FC = () => {
  const [mode, setMode] = useState<BuildMode>('template')
  const [underlying, setUnderlying] = useState('NIFTY')
  const [template, setTemplate] = useState<StrategyTemplate>('iron_condor')
  const [lotSize, setLotSize] = useState(1)
  const [wingWidth, setWingWidth] = useState(1)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<BuildResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Custom leg state
  const [customLegs, setCustomLegs] = useState<CustomLeg[]>([])
  const [customPayoff, setCustomPayoff] = useState<PayoffResult | null>(null)
  const [customGreeks, setCustomGreeks] = useState<GreeksAgg | null>(null)
  const [analyzingCustom, setAnalyzingCustom] = useState(false)

  // Chain state
  const [chain, setChain] = useState<ChainItem[]>([])
  const [spot, setSpot] = useState(0)
  const [atmStrike, setAtmStrike] = useState(0)
  const [chainLoading, setChainLoading] = useState(false)
  const [showChainPicker, setShowChainPicker] = useState(false)

  // Debounce ref for custom leg analysis
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Fetch chain when underlying changes (for custom mode)
  const fetchChain = useCallback(async () => {
    setChainLoading(true)
    try {
      const { data } = await multiLegApi.getChain(underlying)
      setChain(data.chain || [])
      setSpot(data.spot || 0)
      setAtmStrike(data.atm_strike || 0)
    } catch {
      toast.error('Failed to load options chain')
    } finally {
      setChainLoading(false)
    }
  }, [underlying])

  useEffect(() => {
    if (mode === 'custom') {
      fetchChain()
    }
  }, [mode, underlying, fetchChain])

  // Auto-analyze custom legs (debounced)
  useEffect(() => {
    if (mode !== 'custom' || customLegs.length === 0 || !spot) return

    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(async () => {
      setAnalyzingCustom(true)
      try {
        const [payoffRes, analyzeRes] = await Promise.all([
          multiLegApi.getPayoffCurve({
            legs: customLegs.map((l) => ({
              action: l.action, option_type: l.option_type,
              strike: l.strike, premium: l.premium, quantity: l.quantity,
            })),
            lot_size: lotSize,
            spot,
            days_to_expiry: 7,
            iv: 0.18,
          }),
          multiLegApi.analyzePosition({
            legs: customLegs.map((l) => ({
              action: l.action, option_type: l.option_type,
              strike: l.strike, premium: l.premium, quantity: l.quantity,
            })),
            underlying,
            lot_size: lotSize,
            spot,
          }),
        ])
        setCustomPayoff(payoffRes.data)
        setCustomGreeks(analyzeRes.data.greeks_aggregate)
      } catch {
        // silent — user is still editing
      } finally {
        setAnalyzingCustom(false)
      }
    }, 300)

    return () => { if (debounceRef.current) clearTimeout(debounceRef.current) }
  }, [customLegs, lotSize, spot, underlying, mode])

  const handleBuild = useCallback(async (t?: StrategyTemplate) => {
    const tpl = t || template
    setTemplate(tpl)
    setMode('template')
    setLoading(true)
    setError(null)
    try {
      const { data } = await multiLegApi.buildStrategy({
        underlying,
        template: tpl,
        lot_size: lotSize,
        wing_width: wingWidth,
      })
      setResult(data)
    } catch (err: any) {
      const msg = err?.response?.data?.detail || 'Failed to build strategy'
      setError(msg)
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }, [underlying, template, lotSize, wingWidth])

  // Custom leg management
  const addCustomLeg = useCallback((leg?: Partial<CustomLeg>) => {
    setCustomLegs((prev) => [
      ...prev,
      {
        action: leg?.action ?? 'buy',
        option_type: leg?.option_type ?? 'call',
        strike: leg?.strike ?? atmStrike,
        premium: leg?.premium ?? 0,
        quantity: 1,
      },
    ])
  }, [atmStrike])

  const removeCustomLeg = (idx: number) => {
    setCustomLegs((prev) => prev.filter((_, i) => i !== idx))
  }

  const updateCustomLeg = (idx: number, field: keyof CustomLeg, value: any) => {
    setCustomLegs((prev) => {
      const next = [...prev]
      next[idx] = { ...next[idx], [field]: value }
      // Auto-fill premium from chain when strike or option_type changes
      if (field === 'strike' || field === 'option_type') {
        const optCode = next[idx].option_type === 'call' ? 'CE' : 'PE'
        const match = chain.find(
          (c) => c.strike_price === next[idx].strike && c.option_type === optCode,
        )
        if (match?.premium != null) {
          next[idx].premium = match.premium
        }
      }
      return next
    })
  }

  // Chain picker integration
  const handleChainAddLeg = (leg: { action: 'buy' | 'sell'; option_type: 'call' | 'put'; strike: number; premium: number }) => {
    setMode('custom')
    setCustomLegs((prev) => [...prev, { ...leg, quantity: 1 }])
  }

  const handleChainRemoveLeg = (strike: number, optionType: 'call' | 'put') => {
    setCustomLegs((prev) =>
      prev.filter((l) => !(l.strike === strike && l.option_type === optionType)),
    )
  }

  // Toggle B/S on a selected chain leg
  const toggleLegAction = (idx: number) => {
    setCustomLegs((prev) => {
      const next = [...prev]
      next[idx] = { ...next[idx], action: next[idx].action === 'buy' ? 'sell' : 'buy' }
      return next
    })
  }

  const strikes = [...new Set(chain.map((c) => c.strike_price))].sort((a, b) => a - b)

  // Compute net premium for custom legs
  const customNetPremium = customLegs.reduce((sum, l) => {
    const sign = l.action === 'buy' ? -1 : 1
    return sum + sign * l.premium * l.quantity
  }, 0)

  const greeks = mode === 'template' ? result?.greeks_aggregate : customGreeks

  // Build merged chart data for multi-timeframe
  const chartData = (() => {
    if (mode === 'template' && result) {
      return result.payoff_curve.map((p) => ({ spot: p.spot, pnl: p.pnl }))
    }
    if (mode === 'custom' && customPayoff) {
      const merged: Record<number, any> = {}
      for (const p of customPayoff.at_expiry) {
        merged[p.spot] = { spot: p.spot, pnl: p.pnl }
      }
      for (const p of customPayoff.at_t_minus_3) {
        if (merged[p.spot]) merged[p.spot].pnl_t3 = p.pnl
        else merged[p.spot] = { spot: p.spot, pnl_t3: p.pnl }
      }
      for (const p of customPayoff.at_t_minus_7) {
        if (merged[p.spot]) merged[p.spot].pnl_t7 = p.pnl
        else merged[p.spot] = { spot: p.spot, pnl_t7: p.pnl }
      }
      return Object.values(merged).sort((a, b) => a.spot - b.spot)
    }
    return []
  })()

  const breakevens = mode === 'custom' ? (customPayoff?.breakevens ?? []) : [result?.lower_breakeven, result?.upper_breakeven].filter(Boolean) as number[]

  return (
    <div>
      <h2 style={{ marginTop: 0 }}>Multi-Leg Options Builder</h2>

      {/* Controls row */}
      <div style={{ display: 'flex', gap: 12, marginBottom: 16, alignItems: 'center', flexWrap: 'wrap' }}>
        <label style={{ fontSize: 13 }}>
          Underlying:&nbsp;
          <select
            value={underlying}
            onChange={(e) => setUnderlying(e.target.value)}
            style={{ padding: '4px 8px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff', fontSize: 13 }}
          >
            {UNDERLYINGS.map((u) => (
              <option key={u} value={u}>{u}</option>
            ))}
          </select>
        </label>

        <label style={{ fontSize: 13 }}>
          Lot Size:&nbsp;
          <input
            type="number"
            min={1}
            value={lotSize}
            onChange={(e) => setLotSize(Math.max(1, Number(e.target.value)))}
            style={{ width: 60, padding: '4px 8px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff' }}
          />
        </label>

        <label style={{ fontSize: 13 }}>
          Wing Width:&nbsp;
          <input
            type="number"
            min={1}
            max={5}
            value={wingWidth}
            onChange={(e) => setWingWidth(Math.max(1, Math.min(5, Number(e.target.value))))}
            style={{ width: 50, padding: '4px 8px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff' }}
          />
        </label>

        {/* Mode toggle */}
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 4 }}>
          <button
            onClick={() => setMode('template')}
            style={{
              background: mode === 'template' ? '#3b82f6' : '#374151',
              color: '#fff', border: 'none', borderRadius: '4px 0 0 4px',
              padding: '6px 14px', cursor: 'pointer', fontSize: 12,
            }}
          >
            Templates
          </button>
          <button
            onClick={() => { setMode('custom'); fetchChain() }}
            style={{
              background: mode === 'custom' ? '#3b82f6' : '#374151',
              color: '#fff', border: 'none', borderRadius: '0 4px 4px 0',
              padding: '6px 14px', cursor: 'pointer', fontSize: 12,
            }}
          >
            Custom
          </button>
        </div>
      </div>

      {/* Template buttons */}
      {mode === 'template' && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 20, flexWrap: 'wrap' }}>
          {TEMPLATES.map((t) => (
            <button
              key={t}
              onClick={() => handleBuild(t)}
              disabled={loading}
              style={{
                background: template === t && result ? '#3b82f6' : '#374151',
                color: '#fff', border: 'none', borderRadius: 4,
                padding: '8px 16px', cursor: loading ? 'wait' : 'pointer', fontSize: 13,
                opacity: loading ? 0.6 : 1,
              }}
            >
              {t.replace(/_/g, ' ')}
            </button>
          ))}
        </div>
      )}

      {/* Custom leg builder */}
      {mode === 'custom' && (
        <div style={{ marginBottom: 20 }}>
          {/* Action buttons */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center' }}>
            <button
              onClick={() => addCustomLeg()}
              style={{
                background: '#065f46', color: '#fff', border: 'none', borderRadius: 4,
                padding: '6px 14px', cursor: 'pointer', fontSize: 12,
              }}
            >
              + Add Leg
            </button>
            <button
              onClick={() => setShowChainPicker((v) => !v)}
              disabled={chainLoading}
              style={{
                background: showChainPicker ? '#3b82f6' : '#374151', color: '#fff',
                border: 'none', borderRadius: 4, padding: '6px 14px', cursor: 'pointer', fontSize: 12,
              }}
            >
              {showChainPicker ? 'Hide Chain' : 'Strike Chain'}
            </button>
            {customLegs.length > 0 && (
              <span style={{ fontSize: 12, color: customNetPremium >= 0 ? '#34d399' : '#f87171', marginLeft: 8 }}>
                Net: ₹{customNetPremium.toFixed(2)} {customNetPremium >= 0 ? 'credit' : 'debit'}
              </span>
            )}
            {analyzingCustom && (
              <span style={{ fontSize: 11, color: '#9ca3af', marginLeft: 8 }}>analyzing…</span>
            )}
          </div>

          {/* Chain picker */}
          {showChainPicker && chain.length > 0 && (
            <div style={{ marginBottom: 16 }}>
              <StrikeChainPicker
                chain={chain}
                spot={spot}
                atmStrike={atmStrike}
                selectedLegs={customLegs}
                onAddLeg={handleChainAddLeg}
                onRemoveLeg={handleChainRemoveLeg}
              />
              <div style={{ fontSize: 11, color: '#6b7280', marginTop: 4 }}>
                Click a premium cell to add/remove legs. Spot: ₹{spot.toFixed(0)} | ATM: ₹{atmStrike.toFixed(0)}
              </div>
            </div>
          )}

          {/* Custom legs table */}
          {customLegs.length > 0 && (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, marginBottom: 12 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #374151' }}>
                  <th style={{ padding: 6, textAlign: 'left', width: 70 }}>B/S</th>
                  <th style={{ padding: 6, textAlign: 'left' }}>Type</th>
                  <th style={{ padding: 6, textAlign: 'right' }}>Strike</th>
                  <th style={{ padding: 6, textAlign: 'right' }}>Premium</th>
                  <th style={{ padding: 6, textAlign: 'right', width: 60 }}>Qty</th>
                  <th style={{ padding: 6, textAlign: 'center', width: 40 }}></th>
                </tr>
              </thead>
              <tbody>
                {customLegs.map((leg, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid #1f2937' }}>
                    <td style={{ padding: 6 }}>
                      <button
                        onClick={() => toggleLegAction(i)}
                        style={{
                          padding: '2px 10px', borderRadius: 3, fontSize: 11, fontWeight: 600,
                          background: leg.action === 'buy' ? '#065f46' : '#7f1d1d',
                          color: '#fff', border: 'none', cursor: 'pointer',
                        }}
                      >
                        {leg.action.toUpperCase()}
                      </button>
                    </td>
                    <td style={{ padding: 6 }}>
                      <select
                        value={leg.option_type}
                        onChange={(e) => updateCustomLeg(i, 'option_type', e.target.value)}
                        style={{ background: '#111', color: '#fff', border: '1px solid #555', borderRadius: 3, padding: '2px 6px', fontSize: 12 }}
                      >
                        <option value="call">CALL</option>
                        <option value="put">PUT</option>
                      </select>
                    </td>
                    <td style={{ padding: 6, textAlign: 'right' }}>
                      <select
                        value={leg.strike}
                        onChange={(e) => updateCustomLeg(i, 'strike', Number(e.target.value))}
                        style={{ background: '#111', color: '#fff', border: '1px solid #555', borderRadius: 3, padding: '2px 6px', fontSize: 12, width: 90 }}
                      >
                        {strikes.length > 0 ? (
                          strikes.map((s) => (
                            <option key={s} value={s}>₹{s.toFixed(0)}</option>
                          ))
                        ) : (
                          <option value={leg.strike}>₹{leg.strike.toFixed(0)}</option>
                        )}
                      </select>
                    </td>
                    <td style={{ padding: 6, textAlign: 'right' }}>
                      <input
                        type="number"
                        value={leg.premium}
                        onChange={(e) => updateCustomLeg(i, 'premium', Number(e.target.value))}
                        style={{ width: 70, background: '#111', color: '#fff', border: '1px solid #555', borderRadius: 3, padding: '2px 6px', fontSize: 12, textAlign: 'right' }}
                      />
                    </td>
                    <td style={{ padding: 6, textAlign: 'right' }}>
                      <input
                        type="number"
                        min={1}
                        value={leg.quantity}
                        onChange={(e) => updateCustomLeg(i, 'quantity', Math.max(1, Number(e.target.value)))}
                        style={{ width: 40, background: '#111', color: '#fff', border: '1px solid #555', borderRadius: 3, padding: '2px 6px', fontSize: 12, textAlign: 'right' }}
                      />
                    </td>
                    <td style={{ padding: 6, textAlign: 'center' }}>
                      <button
                        onClick={() => removeCustomLeg(i)}
                        style={{ background: 'none', border: 'none', color: '#6b7280', cursor: 'pointer', fontSize: 14 }}
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {/* Custom analytics summary */}
          {customPayoff && customLegs.length > 0 && (
            <div style={{
              display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
              gap: 10, marginBottom: 16,
            }}>
              {[
                { label: 'Net Premium', value: `₹${customNetPremium.toFixed(2)}`, color: customNetPremium >= 0 ? '#34d399' : '#f87171' },
                { label: 'Max Profit', value: `₹${customPayoff.max_profit.toFixed(2)}`, color: '#34d399' },
                { label: 'Max Loss', value: `₹${customPayoff.max_loss.toFixed(2)}`, color: '#f87171' },
                ...(customPayoff.probability_of_profit != null
                  ? [{ label: 'PoP', value: `${(customPayoff.probability_of_profit * 100).toFixed(1)}%`, color: '#fbbf24' }]
                  : []),
                ...customPayoff.breakevens.map((be, i) => ({
                  label: `BE ${i + 1}`, value: `₹${be.toFixed(0)}`, color: '#fbbf24',
                })),
              ].map((item) => (
                <div key={item.label} style={{
                  background: '#1f2937', borderRadius: 6, padding: '8px 12px',
                  border: '1px solid #374151',
                }}>
                  <div style={{ fontSize: 10, color: '#9ca3af' }}>{item.label}</div>
                  <div style={{ fontSize: 15, fontWeight: 600, color: item.color }}>{item.value}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {loading && <div style={{ color: '#9ca3af', marginBottom: 16 }}>Building strategy…</div>}
      {error && <div style={{ color: '#f87171', marginBottom: 16 }}>{error}</div>}

      {/* Template result — analytics + legs table */}
      {mode === 'template' && result && (
        <>
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
            gap: 12, marginBottom: 20,
          }}>
            {[
              { label: 'Net Premium', value: `₹${result.net_premium.toFixed(2)}`, color: result.net_premium < 0 ? '#34d399' : '#f87171' },
              { label: 'Max Profit', value: result.max_profit >= 999999 ? 'Unlimited' : `₹${result.max_profit.toFixed(2)}`, color: '#34d399' },
              { label: 'Max Loss', value: `₹${result.max_loss.toFixed(2)}`, color: '#f87171' },
              { label: 'Upper BE', value: result.upper_breakeven ? `₹${result.upper_breakeven.toFixed(0)}` : '—', color: '#fbbf24' },
              { label: 'Lower BE', value: result.lower_breakeven ? `₹${result.lower_breakeven.toFixed(0)}` : '—', color: '#fbbf24' },
              { label: 'Lot Size', value: String(result.lot_size), color: '#9ca3af' },
            ].map((item) => (
              <div key={item.label} style={{
                background: '#1f2937', borderRadius: 6, padding: '10px 14px',
                border: '1px solid #374151',
              }}>
                <div style={{ fontSize: 11, color: '#9ca3af', marginBottom: 2 }}>{item.label}</div>
                <div style={{ fontSize: 16, fontWeight: 600, color: item.color }}>{item.value}</div>
              </div>
            ))}
          </div>

          {/* Legs table */}
          <div style={{ marginBottom: 20 }}>
            <h3 style={{ fontSize: 14, marginBottom: 8 }}>Legs</h3>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #374151' }}>
                  <th style={{ padding: 8, textAlign: 'left' }}>Action</th>
                  <th style={{ padding: 8, textAlign: 'left' }}>Type</th>
                  <th style={{ padding: 8, textAlign: 'right' }}>Strike</th>
                  <th style={{ padding: 8, textAlign: 'right' }}>Premium</th>
                  <th style={{ padding: 8, textAlign: 'right' }}>Delta</th>
                  <th style={{ padding: 8, textAlign: 'right' }}>Theta</th>
                </tr>
              </thead>
              <tbody>
                {result.legs.map((leg, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid #1f2937' }}>
                    <td style={{ padding: 8 }}>
                      <span style={{
                        padding: '2px 8px', borderRadius: 3, fontSize: 11, fontWeight: 600,
                        background: leg.action === 'buy' ? '#065f46' : '#7f1d1d',
                        color: '#fff',
                      }}>
                        {leg.action.toUpperCase()}
                      </span>
                    </td>
                    <td style={{ padding: 8 }}>{leg.option_type.toUpperCase()}</td>
                    <td style={{ padding: 8, textAlign: 'right' }}>₹{leg.strike.toFixed(0)}</td>
                    <td style={{ padding: 8, textAlign: 'right' }}>₹{leg.premium.toFixed(2)}</td>
                    <td style={{ padding: 8, textAlign: 'right', color: '#60a5fa' }}>{(leg.greeks.delta ?? 0).toFixed(4)}</td>
                    <td style={{ padding: 8, textAlign: 'right', color: '#f59e0b' }}>{(leg.greeks.theta ?? 0).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Greeks Summary — shared between modes */}
      {greeks && (
        <div style={{ marginBottom: 20 }}>
          <GreeksSummary greeks={greeks} />
        </div>
      )}

      {/* Payoff chart */}
      {chartData.length > 0 && (
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
          <h3 style={{ marginTop: 0, fontSize: 14 }}>
            Payoff — {mode === 'template' ? result?.strategy_type.replace(/_/g, ' ') : 'Custom Position'}
          </h3>
          <ResponsiveContainer width="100%" height={320}>
            <ComposedChart data={chartData}>
              <defs>
                <linearGradient id="pnlGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
              <XAxis dataKey="spot" stroke="#6b7280" tick={{ fontSize: 11 }} />
              <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }}
                formatter={(val: number, name: string) => {
                  const labels: Record<string, string> = { pnl: 'At Expiry', pnl_t3: 'T-3 days', pnl_t7: 'Today' }
                  return [`₹${val}`, labels[name] || name]
                }}
              />
              <ReferenceLine y={0} stroke="#6b7280" strokeDasharray="4" />
              {breakevens.map((be, i) => (
                <ReferenceLine
                  key={i}
                  x={be}
                  stroke="#fbbf24"
                  strokeDasharray="4"
                  label={{ value: `BE ₹${be.toFixed(0)}`, fill: '#fbbf24', fontSize: 10, position: 'top' }}
                />
              ))}
              <Area type="monotone" dataKey="pnl" stroke="#3b82f6" fill="url(#pnlGrad)" strokeWidth={2} name="pnl" />
              {mode === 'custom' && customPayoff?.at_t_minus_3?.length ? (
                <Line type="monotone" dataKey="pnl_t3" stroke="#a78bfa" strokeWidth={1.5} strokeDasharray="6 3" dot={false} name="pnl_t3" />
              ) : null}
              {mode === 'custom' && customPayoff?.at_t_minus_7?.length ? (
                <Line type="monotone" dataKey="pnl_t7" stroke="#34d399" strokeWidth={1.5} strokeDasharray="3 3" dot={false} name="pnl_t7" />
              ) : null}
              {(mode === 'custom' && (customPayoff?.at_t_minus_3?.length || customPayoff?.at_t_minus_7?.length)) && (
                <Legend
                  formatter={(value: string) => {
                    const labels: Record<string, string> = { pnl: 'At Expiry', pnl_t3: 'T-3 days', pnl_t7: 'Today' }
                    return <span style={{ color: '#9ca3af', fontSize: 11 }}>{labels[value] || value}</span>
                  }}
                />
              )}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
