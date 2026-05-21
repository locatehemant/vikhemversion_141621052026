/**
 * BacktestPanel — run backtests on strategies with configurable parameters.
 * Displays KPI cards, equity curve, max drawdown, win/loss distribution,
 * monthly returns table, and sortable trade log.
 */
import React, { useState, useMemo } from 'react'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  BarChart, Bar, Cell, AreaChart, Area, ReferenceLine,
} from 'recharts'
import { strategiesApi } from '@/api'
import { useStrategyStore } from '@/stores/strategyStore'
import toast from 'react-hot-toast'

interface BacktestResult {
  win_rate: number
  sharpe_ratio: number
  max_drawdown_pct: number
  profit_factor: number
  expectancy: number
  total_trades: number
  winning_trades: number
  losing_trades: number
  total_return_pct: number
  avg_win: number
  avg_loss: number
  avg_trade_duration_bars: number
  equity_curve: Array<{ date: string; equity: number }>
  trade_log: Array<{ entry_date: string; exit_date: string; instrument: string; direction: string; pnl: number; entry_price: number; exit_price: number }>
}

type SortField = 'entry_date' | 'exit_date' | 'pnl' | 'instrument' | 'direction'
type SortDir = 'asc' | 'desc'

export const BacktestPanel: React.FC = () => {
  const strategies = useStrategyStore((s) => s.strategies)
  const [selectedStrategyId, setSelectedStrategyId] = useState('')
  const [dateRange, setDateRange] = useState({ start: '2025-01-01', end: '2026-01-01' })
  const [initialCapital, setInitialCapital] = useState(100000)
  const [isRunning, setIsRunning] = useState(false)
  const [result, setResult] = useState<BacktestResult | null>(null)
  const [sortField, setSortField] = useState<SortField>('entry_date')
  const [sortDir, setSortDir] = useState<SortDir>('desc')

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortField(field)
      setSortDir('desc')
    }
  }

  const getSortedTradeLog = () => {
    if (!result?.trade_log) return []
    return [...result.trade_log].sort((a, b) => {
      let cmp = 0
      if (sortField === 'pnl') {
        cmp = (a.pnl ?? 0) - (b.pnl ?? 0)
      } else if (sortField === 'entry_date' || sortField === 'exit_date') {
        cmp = (a[sortField] || '').localeCompare(b[sortField] || '')
      } else {
        cmp = (a[sortField] || '').localeCompare(b[sortField] || '')
      }
      return sortDir === 'asc' ? cmp : -cmp
    })
  }

  const handleRunBacktest = async () => {
    if (!selectedStrategyId) {
      toast.error('Select a strategy')
      return
    }
    setIsRunning(true)
    setResult(null)
    try {
      const strategy = strategies.find((s) => s.id === selectedStrategyId)
      const rawType = strategy?.config?.strategy_type as string || 'ema_cross'
      const typeMap: Record<string, string> = {
        ema_crossover: 'ema_cross',
        rsi_mean_reversion: 'rsi',
        donchian_breakout: 'breakout',
      }
      const normalizedType = typeMap[rawType] || rawType
      const { data } = await strategiesApi.backtest(selectedStrategyId, {
        strategy_type: normalizedType,
        strategy_params: strategy?.config || {},
        history: [],
        period: '6mo',
        interval: '1d',
        initial_cash: initialCapital,
        commission_pct: 0.001,
        risk_free_rate: 0.05,
        backtest_engine: 'vectorbt',
      })
      setResult(data)
      toast.success('Backtest complete')
    } catch (err: any) {
      const detail = err?.response?.data?.detail || err?.message || 'Backtest failed — unknown error'
      toast.error(`Backtest failed: ${detail}`)
    } finally {
      setIsRunning(false)
    }
  }

  return (
    <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 24 }}>
      <h2 style={{ marginTop: 0 }}>Backtest</h2>

      {/* Form */}
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 20, alignItems: 'flex-end' }}>
        <div>
          <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Strategy</label>
          <select
            value={selectedStrategyId}
            onChange={(e) => setSelectedStrategyId(e.target.value)}
            style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff', minWidth: 180 }}
          >
            <option value="">Select...</option>
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Start Date</label>
          <input type="date" value={dateRange.start} onChange={(e) => setDateRange((d) => ({ ...d, start: e.target.value }))}
            style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff' }} />
        </div>
        <div>
          <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>End Date</label>
          <input type="date" value={dateRange.end} onChange={(e) => setDateRange((d) => ({ ...d, end: e.target.value }))}
            style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff' }} />
        </div>
        <div>
          <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Initial Capital (₹)</label>
          <input type="number" value={initialCapital} onChange={(e) => setInitialCapital(Number(e.target.value))}
            style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff', width: 120 }} />
        </div>
        <button
          onClick={handleRunBacktest}
          disabled={isRunning}
          style={{ padding: '8px 20px', borderRadius: 4, border: 'none', background: isRunning ? '#555' : '#3b82f6', color: '#fff', cursor: isRunning ? 'not-allowed' : 'pointer', fontWeight: 500 }}
        >
          {isRunning ? 'Running...' : 'Run Backtest'}
        </button>
      </div>

      {/* Results */}
      {result && (
        <>
          {/* KPI Cards */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 24 }}>
            <KpiCard label="Win Rate" value={`${(result.win_rate * 100).toFixed(1)}%`} />
            <KpiCard label="Sharpe Ratio" value={result.sharpe_ratio.toFixed(2)} />
            <KpiCard label="Max Drawdown" value={`${result.max_drawdown_pct.toFixed(1)}%`} />
            <KpiCard label="Profit Factor" value={result.profit_factor.toFixed(2)} />
            <KpiCard label="Expectancy" value={`₹${result.expectancy.toFixed(0)}`} />
            <KpiCard label="Total Trades" value={String(result.total_trades)} />
            <KpiCard label="Total Return" value={`${result.total_return_pct.toFixed(2)}%`} />
            <KpiCard label="Avg Duration" value={`${result.avg_trade_duration_bars?.toFixed(1) ?? '—'} bars`} />
          </div>

          {/* Equity Curve */}
          {result.equity_curve?.length > 0 && (
            <div style={{ marginBottom: 24 }}>
              <h3>Equity Curve</h3>
              <ResponsiveContainer width="100%" height={250}>
                <LineChart data={result.equity_curve}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
                  <XAxis dataKey="date" stroke="#6b7280" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
                  <Tooltip contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }} />
                  <Line type="monotone" dataKey="equity" stroke="#10b981" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Max Drawdown Chart */}
          <DrawdownChart equityCurve={result.equity_curve} />

          {/* Win/Loss Distribution */}
          <WinLossDistribution tradeLog={result.trade_log} winCount={result.winning_trades} lossCount={result.losing_trades} avgWin={result.avg_win} avgLoss={result.avg_loss} />

          {/* Monthly Returns Table */}
          <MonthlyReturnsTable equityCurve={result.equity_curve} />

          {/* Trade Log */}
          {result.trade_log?.length > 0 && (
            <div>
              <h3>Trade Log ({result.trade_log.length} trades)</h3>
              <div style={{ maxHeight: 250, overflowY: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid #333' }}>
                      <SortableHeader field="entry_date" label="Entry" currentField={sortField} dir={sortDir} onSort={handleSort} />
                      <SortableHeader field="exit_date" label="Exit" currentField={sortField} dir={sortDir} onSort={handleSort} />
                      <SortableHeader field="instrument" label="Instrument" currentField={sortField} dir={sortDir} onSort={handleSort} />
                      <SortableHeader field="direction" label="Direction" currentField={sortField} dir={sortDir} onSort={handleSort} />
                      <th style={{ padding: 8, textAlign: 'left' }}>Entry ₹</th>
                      <th style={{ padding: 8, textAlign: 'left' }}>Exit ₹</th>
                      <SortableHeader field="pnl" label="P&L" currentField={sortField} dir={sortDir} onSort={handleSort} />
                    </tr>
                  </thead>
                  <tbody>
                    {getSortedTradeLog().map((t, i) => (
                      <tr key={i} style={{ borderBottom: '1px solid #1a1a2e' }}>
                        <td style={{ padding: 8 }}>{t.entry_date}</td>
                        <td>{t.exit_date}</td>
                        <td>{t.instrument}</td>
                        <td style={{ color: t.direction === 'long' ? '#34d399' : '#f87171' }}>{t.direction}</td>
                        <td>{t.entry_price?.toFixed(2)}</td>
                        <td>{t.exit_price?.toFixed(2)}</td>
                        <td style={{ color: t.pnl >= 0 ? '#34d399' : '#f87171' }}>₹{t.pnl?.toFixed(0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

const KpiCard: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div style={{ background: '#111827', borderRadius: 6, padding: '14px 16px', textAlign: 'center' }}>
    <div style={{ fontSize: 11, color: '#9ca3af', marginBottom: 4 }}>{label}</div>
    <div style={{ fontSize: 18, fontWeight: 600, color: '#e5e7eb' }}>{value}</div>
  </div>
)

/** Drawdown chart — shows underwater equity as a negative area chart. */
const DrawdownChart: React.FC<{ equityCurve: Array<{ date: string; equity: number }> }> = ({ equityCurve }) => {
  const data = useMemo(() => {
    if (!equityCurve?.length) return []
    let peak = 0
    return equityCurve.map((p) => {
      peak = Math.max(peak, p.equity)
      const dd = peak > 0 ? ((p.equity - peak) / peak) * 100 : 0
      return { date: p.date, drawdown: Math.round(dd * 100) / 100 }
    })
  }, [equityCurve])

  if (!data.length) return null
  return (
    <div style={{ marginBottom: 24 }}>
      <h3>Drawdown</h3>
      <ResponsiveContainer width="100%" height={180}>
        <AreaChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
          <XAxis dataKey="date" stroke="#6b7280" tick={{ fontSize: 10 }} />
          <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} unit="%" />
          <Tooltip contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }} formatter={(v: number) => `${v.toFixed(2)}%`} />
          <ReferenceLine y={0} stroke="#555" />
          <Area type="monotone" dataKey="drawdown" stroke="#ef4444" fill="#ef444433" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Win/loss distribution bar chart. */
const WinLossDistribution: React.FC<{
  tradeLog: Array<{ pnl: number }>
  winCount: number
  lossCount: number
  avgWin: number
  avgLoss: number
}> = ({ tradeLog, winCount, lossCount, avgWin, avgLoss }) => {
  const bucketData = useMemo(() => {
    if (!tradeLog?.length) return []
    const pnls = tradeLog.map((t) => t.pnl).filter((p) => p != null)
    if (!pnls.length) return []
    const min = Math.min(...pnls)
    const max = Math.max(...pnls)
    const range = max - min
    if (range === 0) return [{ bucket: `₹${Math.round(min)}`, count: pnls.length, color: min >= 0 ? '#10b981' : '#ef4444' }]
    const bucketCount = Math.min(12, Math.max(4, Math.ceil(pnls.length / 3)))
    const step = range / bucketCount
    const buckets: Array<{ bucket: string; count: number; color: string }> = []
    for (let i = 0; i < bucketCount; i++) {
      const lo = min + step * i
      const hi = lo + step
      const count = pnls.filter((p) => p >= lo && (i === bucketCount - 1 ? p <= hi : p < hi)).length
      const midpoint = (lo + hi) / 2
      buckets.push({ bucket: `₹${Math.round(lo)}`, count, color: midpoint >= 0 ? '#10b981' : '#ef4444' })
    }
    return buckets
  }, [tradeLog])

  if (!tradeLog?.length) return null
  return (
    <div style={{ marginBottom: 24 }}>
      <h3>Win/Loss Distribution</h3>
      <div style={{ display: 'flex', gap: 24, marginBottom: 12, fontSize: 13, color: '#9ca3af' }}>
        <span>Wins: <strong style={{ color: '#10b981' }}>{winCount}</strong></span>
        <span>Losses: <strong style={{ color: '#ef4444' }}>{lossCount}</strong></span>
        <span>Avg Win: <strong style={{ color: '#10b981' }}>₹{avgWin?.toFixed(0) ?? '—'}</strong></span>
        <span>Avg Loss: <strong style={{ color: '#ef4444' }}>₹{avgLoss?.toFixed(0) ?? '—'}</strong></span>
      </div>
      {bucketData.length > 0 && (
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={bucketData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
            <XAxis dataKey="bucket" stroke="#6b7280" tick={{ fontSize: 10 }} />
            <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
            <Tooltip contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }} />
            <Bar dataKey="count" name="Trades">
              {bucketData.map((entry, i) => (
                <Cell key={i} fill={entry.color} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}

/** Monthly returns table derived from the equity curve. */
const MonthlyReturnsTable: React.FC<{ equityCurve: Array<{ date: string; equity: number }> }> = ({ equityCurve }) => {
  const months = useMemo(() => {
    if (!equityCurve?.length) return []
    // Group equity by year-month, take first and last of each month
    const byMonth: Record<string, { first: number; last: number }> = {}
    for (const p of equityCurve) {
      const ym = p.date?.substring(0, 7) // YYYY-MM
      if (!ym || ym.length < 7) continue
      if (!byMonth[ym]) byMonth[ym] = { first: p.equity, last: p.equity }
      byMonth[ym].last = p.equity
    }
    const sortedKeys = Object.keys(byMonth).sort()
    return sortedKeys.map((ym, i) => {
      const prev = i > 0 ? byMonth[sortedKeys[i - 1]].last : byMonth[ym].first
      const ret = prev > 0 ? ((byMonth[ym].last - prev) / prev) * 100 : 0
      return { month: ym, return_pct: Math.round(ret * 100) / 100 }
    })
  }, [equityCurve])

  if (!months.length) return null
  return (
    <div style={{ marginBottom: 24 }}>
      <h3>Monthly Returns</h3>
      <div style={{ maxHeight: 200, overflowY: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid #333' }}>
              <th style={{ padding: 8, textAlign: 'left' }}>Month</th>
              <th style={{ padding: 8, textAlign: 'right' }}>Return %</th>
            </tr>
          </thead>
          <tbody>
            {months.map((m) => (
              <tr key={m.month} style={{ borderBottom: '1px solid #1a1a2e' }}>
                <td style={{ padding: 8 }}>{m.month}</td>
                <td style={{ padding: 8, textAlign: 'right', color: m.return_pct >= 0 ? '#10b981' : '#ef4444' }}>
                  {m.return_pct >= 0 ? '+' : ''}{m.return_pct.toFixed(2)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const SortableHeader: React.FC<{
  field: SortField
  label: string
  currentField: SortField
  dir: SortDir
  onSort: (field: SortField) => void
}> = ({ field, label, currentField, dir, onSort }) => (
  <th
    style={{ padding: 8, textAlign: 'left', cursor: 'pointer', userSelect: 'none' }}
    onClick={() => onSort(field)}
  >
    {label} {currentField === field ? (dir === 'asc' ? '↑' : '↓') : ''}
  </th>
)
