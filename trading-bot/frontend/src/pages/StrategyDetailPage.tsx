/**
 * StrategyDetailPage — full performance monitoring page for a single strategy.
 * Shows KPIs, equity curve, open positions, trade history, config, worker health.
 * Data source: GET /api/strategies/{id}/performance
 * Auto-refreshes every 10 seconds.
 */
import React, { useEffect, useState, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import { strategiesApi, tradesApi } from '@/api'
import api from '@/api/client'
import toast from 'react-hot-toast'
import { StrategyConfigEditor } from '@/components/StrategyConfigEditor'

interface TradeInfo {
  id: string
  instrument: string
  direction: string
  entry_price: number
  exit_price: number | null
  stop_loss: number
  target: number
  quantity: number
  status: string
  pnl: number | null
  wallet_type: string
  created_at: string
  closed_at: string | null
}

interface PerformanceData {
  strategy_id: string
  strategy_name: string
  is_active: boolean
  total_trades: number
  winning_trades: number
  losing_trades: number
  win_rate: number
  total_pnl: number
  avg_pnl: number
  max_drawdown_pct: number
  sharpe_ratio: number
  profit_factor: number
  avg_trade_duration_minutes: number
  open_trades: TradeInfo[]
  daily_pnl: Array<{ date: string; cumulative_pnl: number }>
  recent_trades: TradeInfo[]
  last_heartbeat: string | null
  worker_status: string
}

export const StrategyDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [data, setData] = useState<PerformanceData | null>(null)
  const [strategy, setStrategy] = useState<any>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [isEditing, setIsEditing] = useState(false)
  const [editConfig, setEditConfig] = useState<Record<string, unknown>>({})
  const [isSaving, setIsSaving] = useState(false)
  const [signals, setSignals] = useState<any[]>([])
  const [signalsLoading, setSignalsLoading] = useState(false)

  const fetchPerformance = useCallback(async () => {
    if (!id) return
    try {
      const [perfRes, stratRes] = await Promise.all([
        api.get<PerformanceData>(`/strategies/${id}/performance`),
        strategiesApi.get(id),
      ])
      setData(perfRes.data)
      setStrategy(stratRes.data)
      setError(null)
    } catch (err: any) {
      const msg = err?.response?.data?.detail || err?.message || 'Failed to load performance data'
      setError(msg)
    } finally {
      setIsLoading(false)
    }
  }, [id])

  useEffect(() => {
    fetchPerformance()
    const interval = setInterval(fetchPerformance, 10000)
    // Fetch signal history once
    if (id) {
      setSignalsLoading(true)
      tradesApi.listSignals({ strategy_id: id, limit: 50 })
        .then(res => setSignals(res.data))
        .catch(() => {})
        .finally(() => setSignalsLoading(false))
    }
    return () => clearInterval(interval)
  }, [fetchPerformance])

  if (isLoading) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>
        Loading strategy performance...
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ padding: 40 }}>
        <button onClick={() => navigate(-1)} style={backBtnStyle}>← Back to Dashboard</button>
        <p style={{ color: '#f87171', marginTop: 20 }}>{error}</p>
      </div>
    )
  }

  if (!data) return null

  const heartbeatAge = data.last_heartbeat
    ? Math.round((Date.now() - new Date(data.last_heartbeat).getTime()) / 1000)
    : null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <button onClick={() => navigate(-1)} style={backBtnStyle}>← Back</button>
        <h2 style={{ margin: 0 }}>{data.strategy_name}</h2>
        <span style={{ color: data.is_active ? '#34d399' : '#9ca3af', fontSize: 14 }}>
          {data.is_active ? '● Running' : '○ Stopped'}
        </span>
      </div>

      {/* KPI Cards + Equity Curve */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: 20 }}>
        {/* KPI Cards */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <KpiCard label="Total P&L" value={`₹${data.total_pnl.toFixed(0)}`} color={data.total_pnl >= 0 ? '#34d399' : '#f87171'} />
          <KpiCard label="Win Rate" value={`${(data.win_rate * 100).toFixed(1)}%`} />
          <KpiCard label="Sharpe Ratio" value={data.sharpe_ratio.toFixed(2)} />
          <KpiCard label="Max Drawdown" value={`${(data.max_drawdown_pct * 100).toFixed(1)}%`} color="#f87171" />
          <KpiCard label="Profit Factor" value={data.profit_factor.toFixed(2)} />
          <KpiCard label="Total Trades" value={String(data.total_trades)} />
          <KpiCard label="Avg P&L" value={`₹${data.avg_pnl.toFixed(0)}`} color={data.avg_pnl >= 0 ? '#34d399' : '#f87171'} />
          <KpiCard label="Avg Duration" value={`${data.avg_trade_duration_minutes.toFixed(0)}m`} />
        </div>

        {/* Equity Curve */}
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
          <h3 style={{ marginTop: 0, fontSize: 14 }}>Equity Curve</h3>
          {data.daily_pnl.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={data.daily_pnl}>
                <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
                <XAxis dataKey="date" stroke="#6b7280" tick={{ fontSize: 10 }} />
                <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }} />
                <Line type="monotone" dataKey="cumulative_pnl" stroke="#10b981" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <p style={{ color: '#6b7280', fontSize: 13 }}>No P&L data yet</p>
          )}
        </div>
      </div>

      {/* Open Positions */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
        <h3 style={{ marginTop: 0, fontSize: 14 }}>Open Positions ({data.open_trades.length})</h3>
        {data.open_trades.length === 0 ? (
          <p style={{ color: '#6b7280', fontSize: 13 }}>No open positions</p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #333', textAlign: 'left' }}>
                <th style={{ padding: 8 }}>Instrument</th>
                <th>Direction</th>
                <th>Entry</th>
                <th>SL</th>
                <th>Target</th>
                <th>Qty</th>
                <th>Live P&L</th>
                <th>Wallet</th>
              </tr>
            </thead>
            <tbody>
              {data.open_trades.map((t) => {
                // Compute unrealized P&L from latest price
                const livePnl = t.pnl
                return (
                  <tr key={t.id} style={{ borderBottom: '1px solid #222' }}>
                    <td style={{ padding: 8 }}>{t.instrument}</td>
                    <td style={{ color: t.direction === 'long' ? '#34d399' : '#f87171' }}>{t.direction}</td>
                    <td>₹{Number(t.entry_price).toFixed(2)}</td>
                    <td>₹{Number(t.stop_loss).toFixed(2)}</td>
                    <td>₹{Number(t.target).toFixed(2)}</td>
                    <td>{t.quantity}</td>
                    <td style={{ color: (livePnl ?? 0) >= 0 ? '#34d399' : '#f87171', fontWeight: 600 }}>
                      {livePnl != null ? `₹${Number(livePnl).toFixed(0)}` : '—'}
                    </td>
                    <td>{t.wallet_type}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Worker Health */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 16 }}>
        <div style={{ display: 'flex', gap: 24, alignItems: 'center', fontSize: 12 }}>
          <div>
            <span style={{ color: '#9ca3af' }}>Worker Status: </span>
            <span style={{
              color: data.worker_status === 'running' ? '#34d399' : data.worker_status === 'idle' ? '#fbbf24' : '#f87171',
              fontWeight: 600,
            }}>
              {data.worker_status?.toUpperCase() || 'UNKNOWN'}
            </span>
          </div>
          {heartbeatAge != null && (
            <div>
              <span style={{ color: '#9ca3af' }}>Last Heartbeat: </span>
              <span style={{ color: heartbeatAge > 120 ? '#f87171' : '#e5e7eb' }}>
                {heartbeatAge}s ago
              </span>
            </div>
          )}
          <div>
            <span style={{ color: '#9ca3af' }}>Win/Loss: </span>
            <span style={{ color: '#34d399' }}>{data.winning_trades}W</span>
            <span style={{ color: '#9ca3af' }}> / </span>
            <span style={{ color: '#f87171' }}>{data.losing_trades}L</span>
          </div>
        </div>
      </div>

      {/* Trade History */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
        <h3 style={{ marginTop: 0, fontSize: 14 }}>Trade History (Recent 50)</h3>
        {data.recent_trades.length === 0 ? (
          <p style={{ color: '#6b7280', fontSize: 13 }}>No closed trades yet</p>
        ) : (
          <div style={{ maxHeight: 300, overflowY: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #333', textAlign: 'left' }}>
                  <th style={{ padding: 8 }}>Date</th>
                  <th>Instrument</th>
                  <th>Direction</th>
                  <th>Entry</th>
                  <th>Exit</th>
                  <th>Qty</th>
                  <th>P&L</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_trades.map((t) => (
                  <tr key={t.id} style={{ borderBottom: '1px solid #222' }}>
                    <td style={{ padding: 8 }}>{new Date(t.closed_at || t.created_at).toLocaleDateString()}</td>
                    <td>{t.instrument}</td>
                    <td style={{ color: t.direction === 'long' ? '#34d399' : '#f87171' }}>{t.direction}</td>
                    <td>₹{Number(t.entry_price).toFixed(2)}</td>
                    <td>{t.exit_price != null ? `₹${Number(t.exit_price).toFixed(2)}` : '—'}</td>
                    <td>{t.quantity}</td>
                    <td style={{ color: (t.pnl ?? 0) >= 0 ? '#34d399' : '#f87171' }}>
                      {t.pnl != null ? `₹${Number(t.pnl).toFixed(0)}` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Strategy Config */}
      {strategy?.config && (
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 14 }}>Strategy Configuration</h3>
            {!isEditing ? (
              <button
                onClick={() => { setEditConfig(strategy.config); setIsEditing(true) }}
                style={{ background: '#1d4ed8', color: '#fff', border: 'none', borderRadius: 4, padding: '6px 14px', cursor: 'pointer', fontSize: 12, fontWeight: 500 }}
              >
                ✏️ Edit Parameters
              </button>
            ) : (
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  onClick={async () => {
                    if (data?.is_active && !confirm('Strategy is running. Apply changes to live strategy?')) return
                    setIsSaving(true)
                    try {
                      await strategiesApi.update(id!, { config: editConfig })
                      toast.success('Configuration updated')
                      setIsEditing(false)
                      fetchPerformance()
                    } catch (err: any) {
                      toast.error(err?.response?.data?.detail || 'Failed to save config')
                    } finally {
                      setIsSaving(false)
                    }
                  }}
                  disabled={isSaving}
                  style={{ background: '#065f46', color: '#fff', border: 'none', borderRadius: 4, padding: '6px 14px', cursor: isSaving ? 'not-allowed' : 'pointer', fontSize: 12, fontWeight: 500 }}
                >
                  {isSaving ? 'Saving...' : '✓ Save'}
                </button>
                <button
                  onClick={() => setIsEditing(false)}
                  style={{ background: '#374151', color: '#fff', border: 'none', borderRadius: 4, padding: '6px 14px', cursor: 'pointer', fontSize: 12 }}
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
          {isEditing ? (
            <StrategyConfigEditor
              value={editConfig}
              onChange={setEditConfig}
              automationMode={strategy.automation_mode}
            />
          ) : (
            <>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12 }}>
                {Object.entries(strategy.config).map(([key, value]) => (
                  <div key={key} style={{ fontSize: 12 }}>
                    <span style={{ color: '#9ca3af' }}>{key}:</span>{' '}
                    <span style={{ color: '#e5e7eb' }}>
                      {typeof value === 'object' ? JSON.stringify(value) : String(value)}
                    </span>
                  </div>
                ))}
              </div>
              <div style={{ marginTop: 12, fontSize: 12, color: '#9ca3af' }}>
                Mode: <span style={{ color: '#e5e7eb' }}>{strategy.automation_mode}</span> |
                Wallet: <span style={{ color: '#e5e7eb' }}>{strategy.wallet_type}</span> |
                Sizing: <span style={{ color: '#e5e7eb' }}>{strategy.position_sizing_method}</span> |
                Broker: <span style={{ color: '#e5e7eb' }}>{strategy.broker_type}</span>
              </div>
            </>
          )}
        </div>
      )}

      {/* Signal History */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
        <h3 style={{ marginTop: 0, fontSize: 14 }}>Signal History</h3>
        {signalsLoading ? (
          <div style={{ fontSize: 12, color: '#9ca3af' }}>Loading signals...</div>
        ) : signals.length === 0 ? (
          <div style={{ fontSize: 12, color: '#9ca3af' }}>No signals generated yet.</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ color: '#9ca3af', borderBottom: '1px solid #374151' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left' }}>Date</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left' }}>Instrument</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left' }}>Direction</th>
                  <th style={{ padding: '6px 8px', textAlign: 'right' }}>Entry</th>
                  <th style={{ padding: '6px 8px', textAlign: 'right' }}>SL</th>
                  <th style={{ padding: '6px 8px', textAlign: 'right' }}>Target</th>
                  <th style={{ padding: '6px 8px', textAlign: 'right' }}>R:R</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center' }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {signals.map((sig: any) => {
                  const statusColors: Record<string, string> = {
                    pending: '#eab308',
                    executed: '#22c55e',
                    blocked: '#ef4444',
                    expired: '#6b7280',
                  }
                  return (
                    <tr key={sig.id} style={{ borderBottom: '1px solid #1f2937' }}>
                      <td style={{ padding: '6px 8px', color: '#d1d5db' }}>
                        {new Date(sig.created_at).toLocaleDateString()}
                      </td>
                      <td style={{ padding: '6px 8px', color: '#e5e7eb' }}>{sig.instrument}</td>
                      <td style={{ padding: '6px 8px', color: sig.direction === 'long' ? '#34d399' : '#f87171' }}>
                        {sig.direction?.toUpperCase()}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#e5e7eb' }}>
                        {Number(sig.entry).toFixed(2)}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#f87171' }}>
                        {Number(sig.stop_loss).toFixed(2)}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#34d399' }}>
                        {Number(sig.target).toFixed(2)}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#e5e7eb' }}>
                        {sig.rr_ratio ? Number(sig.rr_ratio).toFixed(1) : '—'}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'center' }}>
                        <span style={{ color: statusColors[sig.status] || '#9ca3af' }}>
                          {sig.status}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Worker Health */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
        <h3 style={{ marginTop: 0, fontSize: 14 }}>Worker Health</h3>
        <div style={{ display: 'flex', gap: 24, fontSize: 13 }}>
          <div>
            <span style={{ color: '#9ca3af' }}>Status: </span>
            <span style={{ color: data.worker_status === 'running' ? '#34d399' : data.worker_status === 'error' ? '#f87171' : '#fbbf24' }}>
              {data.worker_status}
            </span>
          </div>
          <div>
            <span style={{ color: '#9ca3af' }}>Last Heartbeat: </span>
            <span style={{ color: '#e5e7eb' }}>
              {heartbeatAge !== null ? `${heartbeatAge}s ago` : 'N/A'}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}

const KpiCard: React.FC<{ label: string; value: string; color?: string }> = ({ label, value, color }) => (
  <div style={{ background: '#111827', borderRadius: 6, padding: '14px 16px', textAlign: 'center' }}>
    <div style={{ fontSize: 11, color: '#9ca3af', marginBottom: 4 }}>{label}</div>
    <div style={{ fontSize: 18, fontWeight: 600, color: color || '#e5e7eb' }}>{value}</div>
  </div>
)

const backBtnStyle: React.CSSProperties = {
  background: '#374151',
  color: '#e5e7eb',
  border: 'none',
  borderRadius: 4,
  padding: '6px 14px',
  cursor: 'pointer',
  fontSize: 13,
}
