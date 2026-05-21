/**
 * MarketTicker — scrolling horizontal ticker showing live market index prices.
 * Toggleable via a button; preference stored in localStorage.
 * Auto-refreshes every 60 seconds.
 */
import React, { useEffect, useState } from 'react'
import { dataSourcesApi } from '@/api'

interface TickerItem {
  instrument: string
  price: number
  high: number | null
  low: number | null
  change: number
  change_pct: number
  source: string
}

interface TickerData {
  tickers: TickerItem[]
  india_vix: number | null
  market_breadth: { advances: number; declines: number; unchanged: number } | null
  fetched_at: string
  market_date: string
  market_time: string
}

const STORAGE_KEY = 'market_ticker_visible'

export const MarketTicker: React.FC = () => {
  const [visible, setVisible] = useState(() => {
    const stored = localStorage.getItem(STORAGE_KEY)
    return stored !== 'false' // default visible
  })
  const [data, setData] = useState<TickerData | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string>('')

  const fetchTicker = async () => {
    try {
      const { data: resp } = await dataSourcesApi.getMarketTicker()
      setData(resp)
      setLastUpdated(new Date().toLocaleTimeString())
    } catch {
      // silently fail — ticker is non-critical
    }
  }

  useEffect(() => {
    if (!visible) return
    fetchTicker()
    const interval = setInterval(fetchTicker, 60_000)
    return () => clearInterval(interval)
  }, [visible])

  const toggleVisible = () => {
    const next = !visible
    setVisible(next)
    localStorage.setItem(STORAGE_KEY, String(next))
  }

  return (
    <div>
      {/* Toggle button */}
      <div style={{ display: 'flex', justifyContent: 'flex-end', padding: '2px 24px 0' }}>
        <button
          onClick={toggleVisible}
          style={{
            background: 'none',
            border: 'none',
            color: '#6b7280',
            fontSize: 11,
            cursor: 'pointer',
            padding: '2px 6px',
          }}
          title={visible ? 'Hide market ticker' : 'Show market ticker'}
        >
          {visible ? '▲ Hide Ticker' : '▼ Show Ticker'}
        </button>
      </div>

      {/* Ticker bar */}
      {visible && data && data.tickers.length > 0 && (
        <div
          style={{
            background: '#111827',
            borderBottom: '1px solid #1f2937',
            padding: '6px 0',
            overflow: 'hidden',
            position: 'relative',
          }}
        >
          {/* Date & time info */}
          <div style={{ display: 'flex', justifyContent: 'space-between', padding: '0 24px 4px', fontSize: 10, color: '#6b7280' }}>
            <span>{data.market_date} • {data.market_time}</span>
            <span>Last updated: {lastUpdated}</span>
          </div>

          {/* Scrolling content */}
          <div
            style={{
              display: 'flex',
              gap: 32,
              padding: '0 24px',
              animation: 'ticker-scroll 30s linear infinite',
              whiteSpace: 'nowrap',
            }}
          >
            {/* Duplicate items for seamless loop */}
            {[...data.tickers, ...data.tickers].map((t, i) => (
              <div key={`${t.instrument}-${i}`} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ color: '#e5e7eb', fontWeight: 600, fontSize: 12 }}>
                  {t.instrument}
                </span>
                <span style={{ color: '#fff', fontSize: 13, fontWeight: 700 }}>
                  {t.price.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                </span>
                <span style={{
                  fontSize: 11,
                  fontWeight: 600,
                  color: t.change >= 0 ? '#34d399' : '#f87171',
                }}>
                  {t.change >= 0 ? '▲' : '▼'} {Math.abs(t.change).toFixed(2)} ({Math.abs(t.change_pct).toFixed(2)}%)
                </span>
                {t.high != null && t.low != null && (
                  <span style={{ fontSize: 10, color: '#6b7280' }}>
                    H:{t.high.toLocaleString('en-IN', { maximumFractionDigits: 0 })} L:{t.low.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                  </span>
                )}
              </div>
            ))}
          </div>

          {/* VIX + Market Breadth bar */}
          <div style={{ display: 'flex', gap: 24, padding: '4px 24px 0', fontSize: 11, borderTop: '1px solid #1f2937', marginTop: 4 }}>
            {data.india_vix != null && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ color: '#9ca3af' }}>India VIX:</span>
                <span style={{
                  fontWeight: 700,
                  color: data.india_vix > 20 ? '#f87171' : data.india_vix > 15 ? '#fbbf24' : '#34d399',
                }}>
                  {data.india_vix.toFixed(2)}
                </span>
              </div>
            )}
            {data.market_breadth && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ color: '#9ca3af' }}>A/D:</span>
                <span style={{ color: '#34d399', fontWeight: 600 }}>{data.market_breadth.advances}</span>
                <span style={{ color: '#6b7280' }}>/</span>
                <span style={{ color: '#f87171', fontWeight: 600 }}>{data.market_breadth.declines}</span>
                <span style={{ color: '#6b7280' }}>/</span>
                <span style={{ color: '#9ca3af' }}>{data.market_breadth.unchanged}</span>
              </div>
            )}
          </div>
        </div>
      )}

      {/* CSS animation for scrolling */}
      <style>{`
        @keyframes ticker-scroll {
          0% { transform: translateX(0); }
          100% { transform: translateX(-50%); }
        }
      `}</style>
    </div>
  )
}
