/**
 * DataSourceHealthBar — compact bar showing health of all data sources + market status.
 * Fetches from /api/data/source-health and displays colored badges.
 */
import React, { useEffect, useState } from 'react'
import { dataSourcesApi } from '@/api'

interface SourceStatus {
  name: string
  is_healthy: boolean
  consecutive_failures: number
  last_error: string
  uptime_pct: number
}

interface MarketStatus {
  is_open: boolean
  exchange: string
  reason?: string
  current_time_ist: string
  market_hours: string
  opens_at?: string
  closes_at?: string
  next_open?: string
}

const SOURCE_ROLE: Record<string, string> = {
  dhan: 'Primary',
  nse_live: 'Fallback',
  delta: 'Crypto',
  kite: 'Execution',
}

export const DataSourceHealthBar: React.FC = () => {
  const [sources, setSources] = useState<SourceStatus[]>([])
  const [marketStatus, setMarketStatus] = useState<MarketStatus | null>(null)

  useEffect(() => {
    const fetchHealth = async () => {
      try {
        const { data } = await dataSourcesApi.getSourceHealth()
        setSources(data?.sources ?? [])
        setMarketStatus(data?.market_status ?? null)
      } catch {
        // Endpoint may not exist yet — degrade gracefully
      }
    }
    fetchHealth()
    const interval = setInterval(fetchHealth, 30_000)
    return () => clearInterval(interval)
  }, [])

  if (sources.length === 0 && !marketStatus) return null

  return (
    <div style={{
      display: 'flex',
      gap: 12,
      padding: '8px 16px',
      background: '#111827',
      borderRadius: 8,
      alignItems: 'center',
      flexWrap: 'wrap',
    }}>
      {/* Market Status Badge */}
      {marketStatus && (
        <div
          title={marketStatus.is_open
            ? `Market open — closes at ${marketStatus.closes_at}`
            : `${marketStatus.reason} — ${marketStatus.next_open || marketStatus.opens_at || ''}`
          }
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '3px 10px',
            borderRadius: 4,
            background: marketStatus.is_open ? '#064e3b' : '#78350f',
            fontSize: 11,
            color: marketStatus.is_open ? '#34d399' : '#fbbf24',
            fontWeight: 600,
            borderRight: '1px solid #374151',
            paddingRight: 16,
            marginRight: 4,
          }}
        >
          <span style={{
            width: 6,
            height: 6,
            borderRadius: '50%',
            background: marketStatus.is_open ? '#34d399' : '#fbbf24',
            display: 'inline-block',
            animation: marketStatus.is_open ? 'pulse 2s infinite' : 'none',
          }} />
          {marketStatus.exchange} {marketStatus.is_open ? 'OPEN' : 'CLOSED'}
          {!marketStatus.is_open && marketStatus.reason && (
            <span style={{ fontSize: 9, opacity: 0.8 }}>({marketStatus.reason})</span>
          )}
        </div>
      )}

      {/* Data Source Badges */}
      <span style={{ fontSize: 11, color: '#9ca3af', fontWeight: 600 }}>Sources:</span>
      {sources.map((s) => (
        <div
          key={s.name}
          title={
            s.is_healthy
              ? `${s.name.toUpperCase()} [${SOURCE_ROLE[s.name] || ''}] — ${s.uptime_pct}% uptime`
              : `${s.name.toUpperCase()} [${SOURCE_ROLE[s.name] || ''}] — Error: ${s.last_error}`
          }
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '3px 10px',
            borderRadius: 4,
            background: s.is_healthy ? '#064e3b' : '#7f1d1d',
            fontSize: 11,
            color: s.is_healthy ? '#34d399' : '#fca5a5',
            fontWeight: 500,
          }}
        >
          <span style={{
            width: 6,
            height: 6,
            borderRadius: '50%',
            background: s.is_healthy ? '#34d399' : '#f87171',
            display: 'inline-block',
          }} />
          {s.name.toUpperCase()}
          <span style={{ fontSize: 9, opacity: 0.7 }}>{SOURCE_ROLE[s.name] || ''}</span>
          {!s.is_healthy && s.consecutive_failures > 0 && (
            <span style={{ fontSize: 9, opacity: 0.8 }}>({s.consecutive_failures} failures)</span>
          )}
        </div>
      ))}
    </div>
  )
}
