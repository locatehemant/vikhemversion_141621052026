import React, { useEffect, useState, useCallback } from 'react'
import { dataSourcesApi } from '@/api'
import type { DataSourceStatus } from '@/types'
import toast from 'react-hot-toast'

interface DataSourcePanelProps {
  compact?: boolean
}

const SOURCE_LABELS: Record<string, string> = {
  nse_live: 'NSE Live',
  kite: 'Zerodha Kite',
  delta: 'Delta Exchange',
  dhan: 'Dhan',
}

const SOURCE_DESCRIPTIONS: Record<string, string> = {
  dhan: 'Primary — NSE equities & F&O via Dhan API (requires DHAN_CLIENT_ID)',
  nse_live: 'Fallback — NSE data via jugaad-data (no API key needed). Sole source for India VIX & market breadth',
  kite: 'Execution only — Order placement via Kite Connect API (not used for market data)',
  delta: 'Crypto — Perpetuals & options via Delta Exchange API',
}

export const DataSourcePanel: React.FC<DataSourcePanelProps> = ({ compact = false }) => {
  const [sources, setSources] = useState<DataSourceStatus[]>([])
  const [, setActiveSources] = useState<string[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [selectedSources, setSelectedSources] = useState<Set<string>>(new Set())
  const [showLogs, setShowLogs] = useState(false)
  const [logs, setLogs] = useState<Array<Record<string, unknown>>>([])

  const fetchSources = useCallback(async () => {
    setIsLoading(true)
    try {
      const { data } = await dataSourcesApi.getSources()
      setSources(data.sources)
      setActiveSources(data.active_sources)
      setSelectedSources(new Set(data.active_sources))
    } catch {
      toast.error('Failed to load data sources')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => { void fetchSources() }, [fetchSources])

  const handleToggleSource = async (name: string) => {
    const newSelected = new Set(selectedSources)
    if (newSelected.has(name)) {
      newSelected.delete(name)
    } else {
      newSelected.add(name)
    }
    setSelectedSources(newSelected)

    try {
      const { data } = await dataSourcesApi.updateActiveSources([...newSelected])
      setSources(data.sources)
      setSelectedSources(new Set(data.active_sources))
      toast.success(`Data sources updated`)
    } catch {
      toast.error('Failed to save data source preferences')
      setSelectedSources(selectedSources)
    }
  }

  const handleSelectAll = async () => {
    const allEnabled = sources.filter(s => s.enabled).map(s => s.name)
    setSelectedSources(new Set(allEnabled))

    try {
      const { data } = await dataSourcesApi.updateActiveSources(allEnabled)
      setSources(data.sources)
      setSelectedSources(new Set(data.active_sources))
      toast.success(`All data sources enabled`)
    } catch {
      toast.error('Failed to save data source preferences')
      setSelectedSources(selectedSources)
    }
  }

  const handleDeselectAll = async () => {
    setSelectedSources(new Set())

    try {
      const { data } = await dataSourcesApi.updateActiveSources([])
      setSources(data.sources)
      setSelectedSources(new Set(data.active_sources))
      toast.success(`All data sources disabled`)
    } catch {
      toast.error('Failed to save data source preferences')
      setSelectedSources(selectedSources)
    }
  }

  const fetchLogs = async () => {
    try {
      const { data } = await dataSourcesApi.getLogs({ limit: 20 })
      setLogs(data.logs || [])
      setShowLogs(true)
    } catch {
      toast.error('Failed to load data logs')
    }
  }

  if (isLoading) return <div style={{ color: '#9ca3af', fontSize: 13 }}>Loading data sources…</div>

  if (compact) {
    return (
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 12 }}>
        <span style={{ color: '#9ca3af' }}>Data:</span>
        {sources.map((s) => (
          <span
            key={s.name}
            style={{
              padding: '2px 8px',
              borderRadius: 4,
              fontSize: 11,
              fontWeight: 500,
              background: s.connected ? '#064e3b' : '#7f1d1d',
              color: s.connected ? '#34d399' : '#fca5a5',
              cursor: 'pointer',
              border: selectedSources.has(s.name) ? '1px solid #34d399' : '1px solid transparent',
            }}
            onClick={() => handleToggleSource(s.name)}
            title={`${SOURCE_LABELS[s.name] || s.name}: ${s.connected ? 'Connected' : 'Disconnected'}${s.error ? ` — ${s.error}` : ''}`}
          >
            {s.connected ? '●' : '○'} {SOURCE_LABELS[s.name] || s.name}
          </span>
        ))}
      </div>
    )
  }

  return (
    <div style={{ background: '#1a1a2e', border: '1px solid #2d2d4a', borderRadius: 8, padding: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <h3 style={{ margin: 0, color: '#fff' }}>Data Sources & Brokers</h3>
        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={handleSelectAll} style={btnStyle('#374151')}>Select All</button>
          <button onClick={handleDeselectAll} style={btnStyle('#374151')}>Deselect All</button>
          <button onClick={fetchLogs} style={btnStyle('#1e3a5f')}>View Logs</button>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
        {sources.map((source) => (
          <div
            key={source.name}
            style={{
              background: selectedSources.has(source.name) ? '#0f2b1a' : '#111827',
              border: `1px solid ${selectedSources.has(source.name) ? '#34d399' : '#374151'}`,
              borderRadius: 8,
              padding: 16,
              cursor: source.enabled ? 'pointer' : 'not-allowed',
              opacity: source.enabled ? 1 : 0.5,
              transition: 'all 0.2s',
            }}
            onClick={() => source.enabled && handleToggleSource(source.name)}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span style={{ fontWeight: 600, color: '#e5e7eb', fontSize: 14 }}>
                {SOURCE_LABELS[source.name] || source.name}
              </span>
              <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <span style={{
                  width: 8, height: 8, borderRadius: '50%',
                  background: source.connected ? '#34d399' : source.enabled ? '#fbbf24' : '#6b7280',
                  display: 'inline-block',
                }} />
                {/* Toggle switch */}
                <div style={{
                  width: 36, height: 20, borderRadius: 10,
                  background: selectedSources.has(source.name) ? '#10b981' : '#374151',
                  position: 'relative', transition: 'background 0.2s',
                }}>
                  <div style={{
                    width: 16, height: 16, borderRadius: '50%',
                    background: '#fff', position: 'absolute', top: 2,
                    left: selectedSources.has(source.name) ? 18 : 2,
                    transition: 'left 0.2s',
                  }} />
                </div>
              </div>
            </div>
            <p style={{ margin: 0, fontSize: 12, color: '#9ca3af' }}>
              {SOURCE_DESCRIPTIONS[source.name] || ''}
            </p>
            <div style={{ marginTop: 8, fontSize: 11, color: '#6b7280' }}>
              {source.connected ? '✓ Connected' : source.enabled ? '⚠ Disconnected' : '✗ Not configured'}
              {source.last_fetch && ` · Last: ${new Date(source.last_fetch).toLocaleTimeString()}`}
            </div>
            {source.error && (
              <div style={{ marginTop: 6, fontSize: 11, color: '#f87171', background: '#450a0a', padding: '4px 8px', borderRadius: 4 }}>
                Error: {source.error}
                <a href="/api/data/logs" target="_blank" rel="noopener noreferrer"
                  style={{ marginLeft: 8, color: '#60a5fa', textDecoration: 'underline' }}>
                  View Logs
                </a>
              </div>
            )}
          </div>
        ))}
      </div>

      {showLogs && (
        <div style={{ marginTop: 16, background: '#111827', border: '1px solid #374151', borderRadius: 8, padding: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <h4 style={{ margin: 0, color: '#e5e7eb' }}>Recent Data Logs</h4>
            <button onClick={() => setShowLogs(false)} style={{ background: 'none', border: 'none', color: '#9ca3af', cursor: 'pointer', fontSize: 18 }}>×</button>
          </div>
          {logs.length === 0 ? (
            <p style={{ color: '#6b7280', fontSize: 13 }}>No recent logs found.</p>
          ) : (
            <div style={{ maxHeight: 300, overflowY: 'auto' }}>
              {logs.map((log, i) => (
                <div key={i} style={{
                  padding: '6px 10px', borderBottom: '1px solid #1f2937', fontSize: 12,
                  color: (log.status as string) === 'error' ? '#f87171' : '#34d399',
                }}>
                  <span style={{ color: '#6b7280' }}>{String(log.timestamp || '').split('T')[1]?.slice(0, 8)}</span>
                  {' '}<span style={{ color: '#9ca3af' }}>[{String(log.source)}]</span>
                  {' '}{String(log.instrument)} — {String(log.status)}
                  {log.error ? <span style={{ color: '#f87171' }}> — {String(log.error)}</span> : null}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

const btnStyle = (bg: string): React.CSSProperties => ({
  background: bg, color: '#e5e7eb', border: 'none', borderRadius: 4,
  padding: '6px 12px', cursor: 'pointer', fontSize: 12, fontWeight: 500,
})
