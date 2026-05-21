import React, { useEffect, useState, useCallback } from 'react'
import { dataSourcesApi } from '@/api'
import toast from 'react-hot-toast'

interface CryptoInstrument {
  symbol: string
  price: number
  open: number
  high: number | null
  low: number | null
  volume: number | null
  change: number
  change_pct: number
  funding_rate: number | null
}

interface CryptoPosition {
  symbol: string
  size: number
  side: string
  entry_price: number
  mark_price: number
  unrealized_pnl: number
  margin: number
}

interface CryptoDashboardData {
  instruments: CryptoInstrument[]
  positions: CryptoPosition[]
  balance: Record<string, unknown>
  fetched_at: string
}

export const CryptoPage: React.FC = () => {
  const [data, setData] = useState<CryptoDashboardData | null>(null)
  const [loading, setLoading] = useState(true)
  const [lastUpdated, setLastUpdated] = useState('')

  const fetchDashboard = useCallback(async () => {
    try {
      const { data: resp } = await dataSourcesApi.getCryptoDashboard()
      setData(resp)
      setLastUpdated(new Date().toLocaleTimeString())
    } catch {
      toast.error('Failed to load crypto dashboard')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchDashboard()
    const interval = setInterval(fetchDashboard, 30_000)
    return () => clearInterval(interval)
  }, [fetchDashboard])

  if (loading) {
    return <div style={{ padding: 40, color: '#9ca3af', textAlign: 'center' }}>Loading crypto dashboard…</div>
  }

  if (!data) {
    return (
      <div style={{ padding: 40, color: '#fbbf24', textAlign: 'center' }}>
        No crypto data available. Ensure Delta Exchange is configured and active in Data Sources.
      </div>
    )
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
        <h2 style={{ margin: 0 }}>Crypto Markets</h2>
        <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
          <span style={{ fontSize: 11, color: '#6b7280' }}>Source: Delta Exchange</span>
          {lastUpdated && <span style={{ fontSize: 11, color: '#6b7280' }}>Last updated: {lastUpdated}</span>}
          <button
            onClick={() => { setLoading(true); fetchDashboard() }}
            style={{ background: '#1f2937', border: '1px solid #374151', color: '#e5e7eb', borderRadius: 4, padding: '4px 12px', cursor: 'pointer', fontSize: 12 }}
          >
            ↻ Refresh
          </button>
        </div>
      </div>

      {/* Price Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12, marginBottom: 24 }}>
        {data.instruments.map((inst) => (
          <div
            key={inst.symbol}
            style={{
              background: '#1a1a2e',
              border: '1px solid #2d2d4a',
              borderRadius: 8,
              padding: 16,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span style={{ fontWeight: 700, fontSize: 15, color: '#e5e7eb' }}>{inst.symbol}</span>
              <span style={{
                fontSize: 12,
                fontWeight: 600,
                padding: '2px 8px',
                borderRadius: 4,
                background: inst.change >= 0 ? '#064e3b' : '#7f1d1d',
                color: inst.change >= 0 ? '#34d399' : '#fca5a5',
              }}>
                {inst.change >= 0 ? '+' : ''}{inst.change_pct.toFixed(2)}%
              </span>
            </div>
            <div style={{ fontSize: 22, fontWeight: 700, color: '#fff', marginBottom: 8 }}>
              ${inst.price.toLocaleString('en-US', { maximumFractionDigits: 2 })}
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4, fontSize: 11, color: '#9ca3af' }}>
              {inst.high != null && <span>High: ${inst.high.toLocaleString('en-US', { maximumFractionDigits: 2 })}</span>}
              {inst.low != null && <span>Low: ${inst.low.toLocaleString('en-US', { maximumFractionDigits: 2 })}</span>}
              {inst.volume != null && <span>Vol: {inst.volume.toLocaleString('en-US', { maximumFractionDigits: 0 })}</span>}
              {inst.funding_rate != null && (
                <span style={{ color: inst.funding_rate >= 0 ? '#34d399' : '#f87171' }}>
                  FR: {(inst.funding_rate * 100).toFixed(4)}%
                </span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Open Positions */}
      <div style={{ background: '#1a1a2e', border: '1px solid #2d2d4a', borderRadius: 8, padding: 20, marginBottom: 24 }}>
        <h3 style={{ margin: '0 0 16px', color: '#fff' }}>Open Positions</h3>
        {data.positions.length === 0 ? (
          <div style={{ color: '#6b7280', fontSize: 13, textAlign: 'center', padding: 20 }}>
            No open positions on Delta Exchange
          </div>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #374151', color: '#9ca3af' }}>
                <th style={{ textAlign: 'left', padding: '8px 12px' }}>Symbol</th>
                <th style={{ textAlign: 'left', padding: '8px 12px' }}>Side</th>
                <th style={{ textAlign: 'right', padding: '8px 12px' }}>Size</th>
                <th style={{ textAlign: 'right', padding: '8px 12px' }}>Entry Price</th>
                <th style={{ textAlign: 'right', padding: '8px 12px' }}>Mark Price</th>
                <th style={{ textAlign: 'right', padding: '8px 12px' }}>Unrealized PnL</th>
              </tr>
            </thead>
            <tbody>
              {data.positions.map((pos, idx) => (
                <tr key={idx} style={{ borderBottom: '1px solid #1f2937' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 600 }}>{pos.symbol}</td>
                  <td style={{ padding: '8px 12px' }}>
                    <span style={{
                      color: pos.side === 'long' ? '#34d399' : '#f87171',
                      fontWeight: 600,
                      textTransform: 'uppercase',
                    }}>
                      {pos.side}
                    </span>
                  </td>
                  <td style={{ padding: '8px 12px', textAlign: 'right' }}>{Math.abs(pos.size)}</td>
                  <td style={{ padding: '8px 12px', textAlign: 'right' }}>${pos.entry_price.toLocaleString('en-US', { maximumFractionDigits: 2 })}</td>
                  <td style={{ padding: '8px 12px', textAlign: 'right' }}>${pos.mark_price.toLocaleString('en-US', { maximumFractionDigits: 2 })}</td>
                  <td style={{
                    padding: '8px 12px',
                    textAlign: 'right',
                    fontWeight: 600,
                    color: pos.unrealized_pnl >= 0 ? '#34d399' : '#f87171',
                  }}>
                    {pos.unrealized_pnl >= 0 ? '+' : ''}${pos.unrealized_pnl.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Funding Rates Summary */}
      <div style={{ background: '#1a1a2e', border: '1px solid #2d2d4a', borderRadius: 8, padding: 20 }}>
        <h3 style={{ margin: '0 0 16px', color: '#fff' }}>Funding Rates (8h)</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 8 }}>
          {data.instruments
            .filter((i) => i.funding_rate != null)
            .map((inst) => (
              <div key={inst.symbol} style={{
                background: '#111827',
                border: '1px solid #374151',
                borderRadius: 6,
                padding: '10px 12px',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}>
                <span style={{ fontSize: 12, color: '#e5e7eb', fontWeight: 500 }}>{inst.symbol}</span>
                <span style={{
                  fontSize: 13,
                  fontWeight: 700,
                  color: inst.funding_rate! >= 0 ? '#34d399' : '#f87171',
                }}>
                  {inst.funding_rate! >= 0 ? '+' : ''}{(inst.funding_rate! * 100).toFixed(4)}%
                </span>
              </div>
            ))
          }
        </div>
        <div style={{ marginTop: 12, fontSize: 11, color: '#6b7280' }}>
          Positive = longs pay shorts • Negative = shorts pay longs • Updated every 8 hours
        </div>
      </div>
    </div>
  )
}
