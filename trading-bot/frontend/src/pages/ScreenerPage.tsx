import React, { useState, useCallback, useEffect } from 'react'
import toast from 'react-hot-toast'
import { Layout } from '@/components/Layout'
import api from '@/api/client'

interface ScreenerFilter {
  name: string
  label: string
  description: string
}

interface ScreenerResultItem {
  symbol: string
  name: string
  exchange: string
  type: string
  lot_size: number
  ltp: number
  change_pct: number
  volume: number
  avg_volume: number
  volume_ratio: number
  oi: number
  oi_change: number
  rsi: number | null
  pcr: number | null
  pcr_signal: string
  near_support: boolean
  near_resistance: boolean
  composite_score: number
  triggered_filters: string[]
}

const FILTER_COLORS: Record<string, string> = {
  volume_spike: '#f59e0b',
  oi_buildup: '#3b82f6',
  rsi_extreme: '#ef4444',
  pcr_extreme: '#8b5cf6',
  near_support_resistance: '#10b981',
}

const FILTER_LABELS: Record<string, string> = {
  volume_spike: 'Vol Spike',
  oi_buildup: 'OI Buildup',
  rsi_extreme: 'RSI',
  pcr_extreme: 'PCR',
  near_support_resistance: 'S/R',
}

export const ScreenerPage: React.FC = () => {
  const [results, setResults] = useState<ScreenerResultItem[]>([])
  const [loading, setLoading] = useState(false)
  const [lastScan, setLastScan] = useState<string | null>(null)
  const [filters, setFilters] = useState<ScreenerFilter[]>([])
  const [selectedFilters, setSelectedFilters] = useState<Set<string>>(new Set())
  const [instrumentType, setInstrumentType] = useState<string>('')
  const [sortField, setSortField] = useState<string>('composite_score')
  const [sortAsc, setSortAsc] = useState(false)

  // Fetch available filters on mount
  useEffect(() => {
    api.get('/screener/filters').then(res => {
      setFilters(res.data.filters || [])
    }).catch(() => {})
  }, [])

  const toggleFilter = (name: string) => {
    setSelectedFilters(prev => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  }

  const runScan = useCallback(async () => {
    setLoading(true)
    try {
      const params: Record<string, string> = {}
      if (selectedFilters.size > 0) {
        params.filters = Array.from(selectedFilters).join(',')
      }
      if (instrumentType) {
        params.type = instrumentType
      }
      const res = await api.get('/screener/scan', { params })
      setResults(res.data.results || [])
      setLastScan(new Date().toLocaleTimeString())
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Screener scan failed')
    } finally {
      setLoading(false)
    }
  }, [selectedFilters, instrumentType])

  const handleSort = (field: string) => {
    if (sortField === field) {
      setSortAsc(!sortAsc)
    } else {
      setSortField(field)
      setSortAsc(false)
    }
  }

  const sortedResults = [...results].sort((a, b) => {
    const aVal = (a as any)[sortField] ?? 0
    const bVal = (b as any)[sortField] ?? 0
    return sortAsc ? (aVal > bVal ? 1 : -1) : (aVal < bVal ? 1 : -1)
  })

  const SortIcon = ({ field }: { field: string }) => (
    <span style={{ opacity: sortField === field ? 1 : 0.3, marginLeft: 4 }}>
      {sortField === field ? (sortAsc ? '▲' : '▼') : '⇅'}
    </span>
  )

  return (
    <Layout>
      <div style={{ maxWidth: 1400, margin: '0 auto' }}>
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
          <div>
            <h1 style={{ margin: 0, fontSize: 24, color: '#f0f0f0' }}>India Market Screener</h1>
            <p style={{ margin: '4px 0 0', fontSize: 13, color: '#9ca3af' }}>
              Scan F&O instruments for trading opportunities
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {lastScan && <span style={{ fontSize: 12, color: '#6b7280' }}>Last scan: {lastScan}</span>}
            <button
              onClick={runScan}
              disabled={loading}
              style={{
                background: loading ? '#374151' : '#2563eb',
                color: '#fff',
                border: 'none',
                borderRadius: 6,
                padding: '10px 24px',
                fontWeight: 600,
                cursor: loading ? 'not-allowed' : 'pointer',
                fontSize: 14,
              }}
            >
              {loading ? 'Scanning…' : 'Run Scan'}
            </button>
          </div>
        </div>

        {/* Filter Panel */}
        <div style={{
          background: '#1a1a2e',
          border: '1px solid #2d2d4a',
          borderRadius: 8,
          padding: 16,
          marginBottom: 20,
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          gap: 12,
        }}>
          <span style={{ fontSize: 13, color: '#9ca3af', fontWeight: 600 }}>Filters:</span>
          {filters.map(f => (
            <button
              key={f.name}
              onClick={() => toggleFilter(f.name)}
              title={f.description}
              style={{
                background: selectedFilters.has(f.name) ? FILTER_COLORS[f.name] || '#4b5563' : '#2d2d4a',
                color: selectedFilters.has(f.name) ? '#fff' : '#d1d5db',
                border: `1px solid ${selectedFilters.has(f.name) ? 'transparent' : '#4b5563'}`,
                borderRadius: 20,
                padding: '6px 14px',
                fontSize: 13,
                cursor: 'pointer',
                transition: 'all 0.15s',
              }}
            >
              {f.label}
            </button>
          ))}

          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 13, color: '#9ca3af' }}>Type:</span>
            <select
              value={instrumentType}
              onChange={e => setInstrumentType(e.target.value)}
              style={{
                background: '#2d2d4a',
                color: '#e5e7eb',
                border: '1px solid #4b5563',
                borderRadius: 6,
                padding: '6px 10px',
                fontSize: 13,
              }}
            >
              <option value="">All F&O</option>
              <option value="index">Indices</option>
              <option value="equity">Equities</option>
            </select>
          </div>
        </div>

        {/* Results Table */}
        {!loading && results.length === 0 && !lastScan && (
          <div style={{
            textAlign: 'center',
            padding: 60,
            color: '#6b7280',
            background: '#1a1a2e',
            borderRadius: 8,
            border: '1px solid #2d2d4a',
          }}>
            <div style={{ fontSize: 40, marginBottom: 12 }}>🔍</div>
            <div style={{ fontSize: 16 }}>Click "Run Scan" to screen F&O instruments</div>
            <div style={{ fontSize: 13, marginTop: 8 }}>
              Select filters to narrow results, or scan without filters to see all instruments ranked by score
            </div>
          </div>
        )}

        {!loading && results.length === 0 && lastScan && (
          <div style={{
            textAlign: 'center',
            padding: 40,
            color: '#6b7280',
            background: '#1a1a2e',
            borderRadius: 8,
            border: '1px solid #2d2d4a',
          }}>
            No instruments match the selected filters. Try removing some filters.
          </div>
        )}

        {loading && (
          <div style={{
            textAlign: 'center',
            padding: 60,
            color: '#9ca3af',
            background: '#1a1a2e',
            borderRadius: 8,
            border: '1px solid #2d2d4a',
          }}>
            <div style={{ fontSize: 18, marginBottom: 8 }}>Scanning instruments…</div>
            <div style={{ fontSize: 13 }}>This may take a moment as we fetch live data for each instrument</div>
          </div>
        )}

        {!loading && results.length > 0 && (
          <div style={{
            background: '#1a1a2e',
            border: '1px solid #2d2d4a',
            borderRadius: 8,
            overflow: 'auto',
          }}>
            <div style={{ padding: '12px 16px', borderBottom: '1px solid #2d2d4a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: 14, color: '#9ca3af' }}>{results.length} results</span>
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #2d2d4a' }}>
                  <th style={thStyle} onClick={() => handleSort('symbol')}>Symbol<SortIcon field="symbol" /></th>
                  <th style={thStyle} onClick={() => handleSort('ltp')}>LTP<SortIcon field="ltp" /></th>
                  <th style={thStyle} onClick={() => handleSort('change_pct')}>Chg%<SortIcon field="change_pct" /></th>
                  <th style={thStyle} onClick={() => handleSort('volume')}>Volume<SortIcon field="volume" /></th>
                  <th style={thStyle} onClick={() => handleSort('volume_ratio')}>Vol Ratio<SortIcon field="volume_ratio" /></th>
                  <th style={thStyle} onClick={() => handleSort('oi')}>OI<SortIcon field="oi" /></th>
                  <th style={thStyle} onClick={() => handleSort('oi_change')}>OI Chg<SortIcon field="oi_change" /></th>
                  <th style={thStyle} onClick={() => handleSort('rsi')}>RSI<SortIcon field="rsi" /></th>
                  <th style={thStyle} onClick={() => handleSort('pcr')}>PCR<SortIcon field="pcr" /></th>
                  <th style={thStyle}>S/R</th>
                  <th style={thStyle}>Signals</th>
                  <th style={{ ...thStyle, minWidth: 90 }} onClick={() => handleSort('composite_score')}>Score<SortIcon field="composite_score" /></th>
                </tr>
              </thead>
              <tbody>
                {sortedResults.map(r => (
                  <tr key={r.symbol} style={{ borderBottom: '1px solid #1e1e36' }}>
                    <td style={tdStyle}>
                      <div style={{ fontWeight: 600, color: '#f0f0f0' }}>{r.symbol}</div>
                      <div style={{ fontSize: 11, color: '#6b7280' }}>{r.name}</div>
                    </td>
                    <td style={{ ...tdStyle, fontFamily: 'monospace' }}>
                      {r.ltp.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                    </td>
                    <td style={{ ...tdStyle, color: r.change_pct >= 0 ? '#34d399' : '#fca5a5', fontFamily: 'monospace' }}>
                      {r.change_pct >= 0 ? '+' : ''}{r.change_pct.toFixed(2)}%
                    </td>
                    <td style={{ ...tdStyle, fontFamily: 'monospace' }}>{formatNumber(r.volume)}</td>
                    <td style={{
                      ...tdStyle,
                      fontFamily: 'monospace',
                      color: r.volume_ratio >= 2 ? '#f59e0b' : r.volume_ratio >= 1.5 ? '#fbbf24' : '#9ca3af',
                    }}>
                      {r.volume_ratio.toFixed(1)}×
                    </td>
                    <td style={{ ...tdStyle, fontFamily: 'monospace' }}>{formatNumber(r.oi)}</td>
                    <td style={{
                      ...tdStyle,
                      fontFamily: 'monospace',
                      color: r.oi_change > 0 ? '#34d399' : r.oi_change < 0 ? '#fca5a5' : '#9ca3af',
                    }}>
                      {r.oi_change > 0 ? '+' : ''}{formatNumber(r.oi_change)}
                    </td>
                    <td style={{
                      ...tdStyle,
                      fontFamily: 'monospace',
                      color: r.rsi !== null ? (r.rsi <= 30 ? '#34d399' : r.rsi >= 70 ? '#fca5a5' : '#9ca3af') : '#4b5563',
                    }}>
                      {r.rsi !== null ? r.rsi.toFixed(1) : '—'}
                    </td>
                    <td style={{
                      ...tdStyle,
                      fontFamily: 'monospace',
                      color: r.pcr !== null ? (r.pcr > 1.3 ? '#34d399' : r.pcr < 0.7 ? '#fca5a5' : '#9ca3af') : '#4b5563',
                    }}>
                      {r.pcr !== null ? r.pcr.toFixed(2) : '—'}
                    </td>
                    <td style={tdStyle}>
                      {r.near_support && <span style={{ color: '#34d399', fontSize: 11, marginRight: 4 }}>SUP</span>}
                      {r.near_resistance && <span style={{ color: '#fca5a5', fontSize: 11 }}>RES</span>}
                      {!r.near_support && !r.near_resistance && <span style={{ color: '#4b5563' }}>—</span>}
                    </td>
                    <td style={tdStyle}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
                        {r.triggered_filters.map(f => (
                          <span key={f} style={{
                            background: FILTER_COLORS[f] || '#4b5563',
                            color: '#fff',
                            padding: '1px 6px',
                            borderRadius: 10,
                            fontSize: 10,
                            fontWeight: 600,
                          }}>
                            {FILTER_LABELS[f] || f}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td style={tdStyle}>
                      <ScoreBar score={r.composite_score} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Layout>
  )
}

const ScoreBar: React.FC<{ score: number }> = ({ score }) => {
  const color = score >= 60 ? '#34d399' : score >= 35 ? '#f59e0b' : '#6b7280'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <div style={{ width: 50, height: 6, background: '#2d2d4a', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ width: `${Math.min(score, 100)}%`, height: '100%', background: color, borderRadius: 3 }} />
      </div>
      <span style={{ fontFamily: 'monospace', fontSize: 12, color, fontWeight: 600 }}>{score.toFixed(0)}</span>
    </div>
  )
}

function formatNumber(n: number): string {
  if (Math.abs(n) >= 10_000_000) return (n / 10_000_000).toFixed(1) + 'Cr'
  if (Math.abs(n) >= 100_000) return (n / 100_000).toFixed(1) + 'L'
  if (Math.abs(n) >= 1_000) return (n / 1_000).toFixed(1) + 'K'
  return n.toString()
}

const thStyle: React.CSSProperties = {
  textAlign: 'left',
  padding: '10px 12px',
  color: '#9ca3af',
  fontWeight: 600,
  fontSize: 12,
  cursor: 'pointer',
  userSelect: 'none',
  whiteSpace: 'nowrap',
}

const tdStyle: React.CSSProperties = {
  padding: '10px 12px',
  color: '#d1d5db',
  whiteSpace: 'nowrap',
}
