/**
 * StrategyConfigEditor — structured form for strategy configuration.
 * Replaces raw JSON textarea with sections for indicators, rules, position sizing, risk, instruments, and schedule.
 */
import React, { useState, useEffect } from 'react'
import { InstrumentSearch } from './InstrumentSearch'

interface StrategyConfig {
  // Strategy Type
  strategy_type: string
  // Indicators
  ema_fast_period: number
  ema_slow_period: number
  rsi_period: number
  rsi_overbought: number
  rsi_oversold: number
  donchian_length: number
  atr_period: number
  atr_sl_multiplier: number
  // Advanced Rules
  vwap_enabled: boolean
  orb_minutes: number
  mtf_higher_tf: string
  mtf_ema_period: number
  max_vix: number
  min_vix: number
  // Position Sizing
  position_sizing_method: 'kelly' | 'half_kelly' | 'fixed'
  fixed_fraction: number
  max_per_trade_pct: number
  max_per_instrument_pct: number
  // Risk
  stop_loss_method: 'atr' | 'fixed_pct' | 'support'
  rr_ratio: number
  max_daily_sl_count: number
  // Instruments
  instruments: string[]
  // Schedule
  trading_hours_start: string
  trading_hours_end: string
  trading_days: number[]
}

const DEFAULT_CONFIG: StrategyConfig = {
  strategy_type: 'ema_cross',
  ema_fast_period: 9,
  ema_slow_period: 21,
  rsi_period: 14,
  rsi_overbought: 70,
  rsi_oversold: 30,
  donchian_length: 20,
  atr_period: 14,
  atr_sl_multiplier: 1.5,
  vwap_enabled: false,
  orb_minutes: 15,
  mtf_higher_tf: '1D',
  mtf_ema_period: 21,
  max_vix: 25,
  min_vix: 0,
  position_sizing_method: 'half_kelly',
  fixed_fraction: 0.02,
  max_per_trade_pct: 5,
  max_per_instrument_pct: 20,
  stop_loss_method: 'atr',
  rr_ratio: 2,
  max_daily_sl_count: 3,
  instruments: ['NIFTY', 'RELIANCE'],
  trading_hours_start: '09:30',
  trading_hours_end: '15:15',
  trading_days: [1, 2, 3, 4, 5],
}

interface Props {
  value: Record<string, unknown>
  onChange: (config: Record<string, unknown>) => void
  automationMode?: string
  /** If strategy belongs to a portfolio, these are the inherited instruments (shown read-only) */
  portfolioInstruments?: string[]
}

export const StrategyConfigEditor: React.FC<Props> = ({ value, onChange, automationMode, portfolioInstruments }) => {
  const [config, setConfig] = useState<StrategyConfig>({ ...DEFAULT_CONFIG, ...value as any })
  const [overrideInstruments, setOverrideInstruments] = useState(false)

  useEffect(() => {
    onChange(config as unknown as Record<string, unknown>)
  }, [config])

  const update = <K extends keyof StrategyConfig>(key: K, val: StrategyConfig[K]) => {
    setConfig((c) => ({ ...c, [key]: val }))
  }

  const showIndicators = automationMode !== 'manual'

  const sectionStyle: React.CSSProperties = { marginBottom: 24, padding: 16, background: '#111827', borderRadius: 8 }
  const labelStyle: React.CSSProperties = { fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }
  const inputStyle: React.CSSProperties = { padding: '6px 10px', borderRadius: 4, border: '1px solid #555', background: '#1a1a2e', color: '#fff', width: 80 }
  const rowStyle: React.CSSProperties = { display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 12 }

  return (
    <div>
      {/* Strategy Type */}
      <div style={sectionStyle}>
        <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Strategy Type</h4>
        <div style={rowStyle}>
          <div>
            <label style={labelStyle}>Type</label>
            <select value={config.strategy_type} onChange={(e) => update('strategy_type', e.target.value)}
              style={{ ...inputStyle, width: 180 }}>
              <option value="ema_cross">EMA Crossover</option>
              <option value="rsi">RSI Mean-Reversion</option>
              <option value="breakout">Donchian Breakout</option>
              <option value="options_selling">Options Selling</option>
              <option value="momentum">Momentum</option>
              <option value="macd">MACD</option>
              <option value="orb_vwap_oi">ORB + VWAP + OI</option>
              <option value="trend_continuation_mtf">Trend Continuation MTF</option>
              <option value="expiry_day_momentum">Expiry Day Momentum</option>
              <option value="vwap_pullback">VWAP Pullback</option>
            </select>
          </div>
        </div>
      </div>

      {/* Indicators */}
      {showIndicators && (
        <div style={sectionStyle}>
          <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Indicators</h4>
          <div style={rowStyle}>
            <div>
              <label style={labelStyle}>EMA Fast</label>
              <input type="number" value={config.ema_fast_period} onChange={(e) => update('ema_fast_period', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>EMA Slow</label>
              <input type="number" value={config.ema_slow_period} onChange={(e) => update('ema_slow_period', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>RSI Period</label>
              <input type="number" value={config.rsi_period} onChange={(e) => update('rsi_period', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>RSI Overbought</label>
              <input type="number" value={config.rsi_overbought} onChange={(e) => update('rsi_overbought', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>RSI Oversold</label>
              <input type="number" value={config.rsi_oversold} onChange={(e) => update('rsi_oversold', +e.target.value)} style={inputStyle} />
            </div>
          </div>
          <div style={rowStyle}>
            <div>
              <label style={labelStyle}>Donchian Length</label>
              <input type="number" value={config.donchian_length} onChange={(e) => update('donchian_length', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>ATR Period</label>
              <input type="number" value={config.atr_period} onChange={(e) => update('atr_period', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>ATR SL Multiplier</label>
              <input type="number" step="0.1" value={config.atr_sl_multiplier} onChange={(e) => update('atr_sl_multiplier', +e.target.value)} style={inputStyle} />
            </div>
          </div>
        </div>
      )}

      {/* Advanced Rules (VWAP, ORB, MTF, VIX) */}
      {showIndicators && (
        <div style={sectionStyle}>
          <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Advanced Rules</h4>
          <div style={rowStyle}>
            <div>
              <label style={labelStyle}>
                <input type="checkbox" checked={config.vwap_enabled} onChange={(e) => update('vwap_enabled', e.target.checked)} style={{ marginRight: 6 }} />
                Enable VWAP
              </label>
            </div>
          </div>
          <div style={rowStyle}>
            <div>
              <label style={labelStyle}>ORB Minutes</label>
              <input type="number" value={config.orb_minutes} onChange={(e) => update('orb_minutes', +e.target.value)} style={inputStyle} min={5} max={60} />
            </div>
            <div>
              <label style={labelStyle}>MTF Timeframe</label>
              <select value={config.mtf_higher_tf} onChange={(e) => update('mtf_higher_tf', e.target.value)} style={{ ...inputStyle, width: 100 }}>
                <option value="4H">4 Hour</option>
                <option value="1D">Daily</option>
              </select>
            </div>
            <div>
              <label style={labelStyle}>MTF EMA Period</label>
              <input type="number" value={config.mtf_ema_period} onChange={(e) => update('mtf_ema_period', +e.target.value)} style={inputStyle} />
            </div>
          </div>
          <div style={rowStyle}>
            <div>
              <label style={labelStyle}>Min VIX</label>
              <input type="number" step="0.5" value={config.min_vix} onChange={(e) => update('min_vix', +e.target.value)} style={inputStyle} />
            </div>
            <div>
              <label style={labelStyle}>Max VIX</label>
              <input type="number" step="0.5" value={config.max_vix} onChange={(e) => update('max_vix', +e.target.value)} style={inputStyle} />
            </div>
          </div>
        </div>
      )}

      {/* Position Sizing */}
      <div style={sectionStyle}>
        <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Position Sizing</h4>
        <div style={rowStyle}>
          <div>
            <label style={labelStyle}>Method</label>
            <select value={config.position_sizing_method} onChange={(e) => update('position_sizing_method', e.target.value as any)}
              style={{ ...inputStyle, width: 120 }}>
              <option value="kelly">Kelly</option>
              <option value="half_kelly">Half Kelly</option>
              <option value="fixed">Fixed</option>
            </select>
          </div>
          <div>
            <label style={labelStyle}>Fixed Fraction</label>
            <input type="number" step="0.01" value={config.fixed_fraction} onChange={(e) => update('fixed_fraction', +e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Max/Trade %</label>
            <input type="number" value={config.max_per_trade_pct} onChange={(e) => update('max_per_trade_pct', +e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Max/Instrument %</label>
            <input type="number" value={config.max_per_instrument_pct} onChange={(e) => update('max_per_instrument_pct', +e.target.value)} style={inputStyle} />
          </div>
        </div>
      </div>

      {/* Risk */}
      <div style={sectionStyle}>
        <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Risk Management</h4>
        <div style={rowStyle}>
          <div>
            <label style={labelStyle}>Stop-Loss Method</label>
            <select value={config.stop_loss_method} onChange={(e) => update('stop_loss_method', e.target.value as any)}
              style={{ ...inputStyle, width: 120 }}>
              <option value="atr">ATR-Based</option>
              <option value="fixed_pct">Fixed %</option>
              <option value="support">Support Level</option>
            </select>
          </div>
          <div>
            <label style={labelStyle}>R:R Ratio</label>
            <input type="number" step="0.5" value={config.rr_ratio} onChange={(e) => update('rr_ratio', +e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Max Daily SL</label>
            <input type="number" value={config.max_daily_sl_count} onChange={(e) => update('max_daily_sl_count', +e.target.value)} style={inputStyle} />
          </div>
        </div>
      </div>

      {/* Instruments */}
      <div style={sectionStyle}>
        <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Instruments</h4>

        {portfolioInstruments && portfolioInstruments.length > 0 && !overrideInstruments ? (
          <>
            <div style={{ fontSize: 12, color: '#9ca3af', marginBottom: 8 }}>
              Inherited from portfolio:
            </div>
            <InstrumentSearch selected={portfolioInstruments} onChange={() => {}} disabled />
            <button
              onClick={() => setOverrideInstruments(true)}
              style={{ marginTop: 8, background: 'none', border: '1px dashed #374151', color: '#60a5fa', borderRadius: 4, padding: '4px 10px', cursor: 'pointer', fontSize: 11 }}
            >
              Override with custom instruments
            </button>
          </>
        ) : (
          <>
            {portfolioInstruments && portfolioInstruments.length > 0 && (
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <span style={{ fontSize: 11, color: '#fbbf24' }}>⚠ Overriding portfolio instruments</span>
                <button
                  onClick={() => { setOverrideInstruments(false); update('instruments', portfolioInstruments) }}
                  style={{ background: 'none', border: 'none', color: '#60a5fa', cursor: 'pointer', fontSize: 11 }}
                >
                  Reset to inherited
                </button>
              </div>
            )}
            <InstrumentSearch
              selected={config.instruments}
              onChange={(instruments) => update('instruments', instruments)}
              placeholder="Search instruments to add..."
            />
          </>
        )}
      </div>

      {/* Schedule */}
      <div style={sectionStyle}>
        <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>Trading Schedule</h4>
        <div style={rowStyle}>
          <div>
            <label style={labelStyle}>Start Time</label>
            <input type="time" value={config.trading_hours_start} onChange={(e) => update('trading_hours_start', e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>End Time</label>
            <input type="time" value={config.trading_hours_end} onChange={(e) => update('trading_hours_end', e.target.value)} style={inputStyle} />
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((day, idx) => (
            <button
              key={day}
              onClick={() => {
                const dayNum = idx + 1
                const days = config.trading_days.includes(dayNum)
                  ? config.trading_days.filter((d) => d !== dayNum)
                  : [...config.trading_days, dayNum].sort()
                update('trading_days', days)
              }}
              style={{
                padding: '4px 10px', borderRadius: 4, border: 'none', fontSize: 12, cursor: 'pointer',
                background: config.trading_days.includes(idx + 1) ? '#3b82f6' : '#374151',
                color: '#fff',
              }}
            >
              {day}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
