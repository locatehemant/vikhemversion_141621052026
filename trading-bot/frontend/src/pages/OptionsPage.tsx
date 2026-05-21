import React, { useEffect, useState, useRef, useCallback } from 'react'
import { OptionsChainPanel } from '@/components/OptionsChainPanel'
import { dataSourcesApi, instrumentsApi } from '@/api'
import toast from 'react-hot-toast'

interface OptionSide {
  oi: number
  oi_lots: number
  change_oi: number
  volume: number
  iv: number
  ltp: number
  bid: number
  ask: number
  delta: number
  gamma: number
  theta: number
  vega: number
  rho: number
  intrinsic_value: number
  time_value: number
  breakeven_pct: number
  pop: number
}

interface OptionRow {
  strike: number
  moneyness: string
  call: OptionSide | null
  put: OptionSide | null
}

interface InstrumentOption {
  symbol: string
  name: string
  exchange: string
  type: string
}

const DEFAULT_INSTRUMENTS = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX', 'BANKEX']

export const OptionsPage: React.FC = () => {
  const [underlying, setUnderlying] = useState('NIFTY')
  const [rows, setRows] = useState<OptionRow[]>([])
  const [spotPrice, setSpotPrice] = useState(0)
  const [maxPain, setMaxPain] = useState(0)
  const [lotSize, setLotSize] = useState(1)
  const [loading, setLoading] = useState(true)
  const [source, setSource] = useState('')
  const [lastUpdated, setLastUpdated] = useState<string>('')
  const [dataTimestamp, setDataTimestamp] = useState<string>('')
  const [optionsSupported, setOptionsSupported] = useState<boolean | null>(null)

  // PCR state
  const [pcr, setPcr] = useState(0)
  const [pcrSignal, setPcrSignal] = useState('')
  const [totalCallOi, setTotalCallOi] = useState(0)
  const [totalPutOi, setTotalPutOi] = useState(0)

  // Expiry state
  const [expiryDates, setExpiryDates] = useState<string[]>([])
  const [selectedExpiry, setSelectedExpiry] = useState<string>('')

  // Instrument search state
  const [instrumentQuery, setInstrumentQuery] = useState('')
  const [instrumentResults, setInstrumentResults] = useState<InstrumentOption[]>([])
  const [showSearch, setShowSearch] = useState(false)
  const [searchLoading, setSearchLoading] = useState(false)
  const searchRef = useRef<HTMLDivElement>(null)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const expiryInitRef = useRef(false)

  const searchInstruments = useCallback(async (q: string) => {
    if (!q.trim()) { setInstrumentResults([]); return }
    setSearchLoading(true)
    try {
      const { data } = await instrumentsApi.search(q, { limit: 10 })
      setInstrumentResults(data)
    } catch {
      setInstrumentResults([])
    } finally {
      setSearchLoading(false)
    }
  }, [])

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    if (!instrumentQuery.trim()) { setInstrumentResults([]); return }
    debounceRef.current = setTimeout(() => searchInstruments(instrumentQuery), 300)
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current) }
  }, [instrumentQuery, searchInstruments])

  // Close search dropdown on outside click
  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setShowSearch(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [])

  // Reset expiry when underlying changes
  useEffect(() => {
    setSelectedExpiry('')
    setExpiryDates([])
  }, [underlying])

  // Fetch chain data
  useEffect(() => {
    // Skip re-fetch when expiry was just auto-set from API response (data already loaded)
    if (expiryInitRef.current) {
      expiryInitRef.current = false
      return
    }
    let cancelled = false
    const fetchChain = async () => {
      setLoading(true)
      setOptionsSupported(null)
      try {
        // Check if instrument supports options
        const { data: info } = await instrumentsApi.getInfo(underlying)
        if (cancelled) return
        if (!info.has_options) {
          setOptionsSupported(false)
          setRows([])
          setLoading(false)
          return
        }
        setOptionsSupported(true)

        const { data } = await dataSourcesApi.getOptionsChain(underlying, selectedExpiry || undefined)
        if (cancelled) return

        const chain: any[] = data.chain || []
        setSource(data.source || '')
        setMaxPain(data.max_pain_strike || 0)
        setLotSize(data.lot_size || 1)
        setDataTimestamp(data.timestamp || '')
        setLastUpdated(new Date().toLocaleTimeString())

        // PCR
        setPcr(data.pcr || 0)
        setPcrSignal(data.pcr_signal || '')
        setTotalCallOi(data.total_call_oi || 0)
        setTotalPutOi(data.total_put_oi || 0)

        // Expiry dates from response
        if (data.expiry_dates?.length) {
          setExpiryDates(data.expiry_dates)
          if (!selectedExpiry && data.selected_expiry) {
            expiryInitRef.current = true
            setSelectedExpiry(data.selected_expiry)
          }
        }

        // Group by strike → build OptionRow[]
        const strikeMap: Record<number, { call: any | null; put: any | null; moneyness: string }> = {}
        let spot = 0
        for (const item of chain) {
          const strike = item.strike_price
          spot = item.underlying_price || spot
          if (!strikeMap[strike]) strikeMap[strike] = { call: null, put: null, moneyness: item.moneyness || '' }
          if (item.option_type === 'CE') strikeMap[strike].call = item
          else strikeMap[strike].put = item
          if (item.moneyness === 'ATM') strikeMap[strike].moneyness = 'ATM'
        }
        setSpotPrice(spot)

        const buildSide = (item: any): OptionSide | null => {
          if (!item) return null
          const g = item.greeks || {}
          return {
            oi: item.oi || 0,
            oi_lots: item.oi_lots ?? (item.oi || 0),
            change_oi: item.change_oi || 0,
            volume: item.volume || 0,
            iv: g.iv || item.iv || 0,
            ltp: item.ltp || 0,
            bid: item.bid || 0,
            ask: item.ask || 0,
            delta: g.delta || 0,
            gamma: g.gamma || 0,
            theta: g.theta || 0,
            vega: g.vega || 0,
            rho: g.rho || 0,
            intrinsic_value: g.intrinsic_value || 0,
            time_value: g.time_value || 0,
            breakeven_pct: item.breakeven_pct || 0,
            pop: item.pop || 0,
          }
        }

        const sorted = Object.keys(strikeMap).map(Number).sort((a, b) => a - b)
        const mapped: OptionRow[] = sorted.map((strike) => {
          const entry = strikeMap[strike]
          // Determine moneyness: ATM already set; for non-ATM, derive from call side
          let moneyness = entry.moneyness
          if (!moneyness && entry.call?.moneyness) moneyness = entry.call.moneyness
          if (!moneyness && entry.put?.moneyness) {
            // Flip: ITM call = OTM put at same strike
            moneyness = entry.put.moneyness
          }
          return {
            strike,
            moneyness: moneyness || '',
            call: buildSide(entry.call),
            put: buildSide(entry.put),
          }
        })
        setRows(mapped)
      } catch {
        toast.error(`Failed to load options chain for ${underlying}`)
        setRows([])
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void fetchChain()
    return () => { cancelled = true }
  }, [underlying, selectedExpiry])

  const pcrColor = pcrSignal === 'bullish_extreme' ? '#34d399' : pcrSignal === 'bearish_extreme' ? '#f87171' : '#9ca3af'

  return (
    <div>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 8, flexWrap: 'wrap' }}>
        <label style={{ color: '#9ca3af', fontSize: 13 }}>Underlying:</label>

        {/* Dropdown with common instruments + search for custom */}
        <div ref={searchRef} style={{ position: 'relative' }}>
          <div style={{ display: 'flex', gap: 0 }}>
            <select
              value={underlying}
              onChange={(e) => {
                if (e.target.value !== '__custom__') {
                  setUnderlying(e.target.value)
                  setShowSearch(false)
                } else {
                  setShowSearch(true)
                }
              }}
              style={{ background: '#1f2937', color: '#e5e7eb', border: '1px solid #374151', borderRadius: '4px 0 0 4px', padding: '4px 8px' }}
            >
              {DEFAULT_INSTRUMENTS.map((i) => <option key={i} value={i}>{i}</option>)}
              {!DEFAULT_INSTRUMENTS.includes(underlying) && (
                <option value={underlying}>{underlying}</option>
              )}
              <option value="__custom__">+ Other instrument...</option>
            </select>
            <button
              onClick={() => setShowSearch(!showSearch)}
              style={{ background: '#1f2937', color: '#60a5fa', border: '1px solid #374151', borderLeft: 'none', borderRadius: '0 4px 4px 0', padding: '4px 8px', cursor: 'pointer', fontSize: 13 }}
              title="Search for any instrument"
            >
              🔍
            </button>
          </div>

          {/* Search dropdown */}
          {showSearch && (
            <div style={{
              position: 'absolute', top: '100%', left: 0, marginTop: 4,
              background: '#111827', border: '1px solid #374151', borderRadius: 6,
              width: 300, zIndex: 50, padding: 8,
            }}>
              <input
                type="text"
                value={instrumentQuery}
                onChange={(e) => setInstrumentQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && instrumentQuery.trim()) {
                    setUnderlying(instrumentQuery.trim().toUpperCase())
                    setShowSearch(false)
                    setInstrumentQuery('')
                  }
                }}
                placeholder="Search or type any symbol..."
                autoFocus
                style={{
                  width: '100%', padding: '6px 10px', borderRadius: 4,
                  border: '1px solid #374151', background: '#1a1a2e', color: '#e5e7eb',
                  fontSize: 12, boxSizing: 'border-box', marginBottom: 4,
                }}
              />
              {searchLoading && <div style={{ padding: '6px 8px', fontSize: 11, color: '#9ca3af' }}>Searching...</div>}
              {instrumentResults.map((instr) => (
                <div
                  key={instr.symbol}
                  onClick={() => {
                    setUnderlying(instr.symbol)
                    setShowSearch(false)
                    setInstrumentQuery('')
                  }}
                  style={{
                    padding: '6px 8px', cursor: 'pointer', fontSize: 12, borderRadius: 4,
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = '#1e293b')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
                >
                  <span style={{ color: '#e5e7eb', fontWeight: 500 }}>{instr.symbol}</span>
                  <span style={{ color: '#6b7280', fontSize: 10 }}>{instr.exchange}</span>
                </div>
              ))}
              {!searchLoading && instrumentQuery.trim().length >= 2 && instrumentResults.length === 0 && (
                <div
                  onClick={() => {
                    setUnderlying(instrumentQuery.trim().toUpperCase())
                    setShowSearch(false)
                    setInstrumentQuery('')
                  }}
                  style={{
                    padding: '6px 8px', cursor: 'pointer', fontSize: 12, color: '#60a5fa',
                    borderTop: '1px solid #374151', marginTop: 4, paddingTop: 8,
                  }}
                >
                  + Use "{instrumentQuery.trim().toUpperCase()}" as instrument
                </div>
              )}
            </div>
          )}
        </div>

        {/* Expiry selector */}
        {expiryDates.length > 0 && (
          <>
            <label style={{ color: '#9ca3af', fontSize: 13 }}>Expiry:</label>
            <select
              value={selectedExpiry}
              onChange={(e) => setSelectedExpiry(e.target.value)}
              style={{ background: '#1f2937', color: '#e5e7eb', border: '1px solid #374151', borderRadius: 4, padding: '4px 8px', fontSize: 12 }}
            >
              {expiryDates.map((exp) => <option key={exp} value={exp}>{exp}</option>)}
            </select>
          </>
        )}

        {spotPrice > 0 && <span style={{ fontSize: 13, color: '#60a5fa', fontWeight: 600 }}>Spot: ₹{spotPrice.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</span>}
        {maxPain > 0 && <span style={{ fontSize: 12, color: '#fbbf24' }}>Max Pain: ₹{maxPain.toLocaleString('en-IN', { maximumFractionDigits: 0 })}</span>}

        {/* PCR display */}
        {pcr > 0 && (
          <span style={{ fontSize: 12, color: pcrColor, fontWeight: 600 }}>
            PCR: {pcr.toFixed(2)}
            <span style={{ fontSize: 10, marginLeft: 4, fontWeight: 400 }}>
              ({pcrSignal === 'bullish_extreme' ? '↑ Bullish' : pcrSignal === 'bearish_extreme' ? '↓ Bearish' : 'Neutral'})
            </span>
          </span>
        )}

        {source && <span style={{ fontSize: 11, color: '#6b7280' }}>Source: {source}</span>}
      </div>

      {/* OI summary + timestamp bar */}
      <div style={{ display: 'flex', gap: 16, marginBottom: 16, fontSize: 11, color: '#6b7280', flexWrap: 'wrap' }}>
        <span>📅 {new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}</span>
        {dataTimestamp && <span>🕐 Data: {new Date(dataTimestamp).toLocaleTimeString()}</span>}
        {lastUpdated && <span>🔄 Last refreshed: {lastUpdated}</span>}
        {totalCallOi > 0 && <span style={{ color: '#34d399' }}>Call OI: {totalCallOi.toLocaleString()}</span>}
        {totalPutOi > 0 && <span style={{ color: '#f87171' }}>Put OI: {totalPutOi.toLocaleString()}</span>}
        {lotSize > 1 && <span>Lot: {lotSize}</span>}
      </div>
      {loading ? (
        <div style={{ color: '#9ca3af', padding: 40, textAlign: 'center' }}>Loading options chain…</div>
      ) : optionsSupported === false ? (
        <div style={{ padding: 40, textAlign: 'center' }}>
          <div style={{ color: '#f87171', fontSize: 16, fontWeight: 600, marginBottom: 8 }}>
            Options not available for {underlying}
          </div>
          <div style={{ color: '#9ca3af', fontSize: 13 }}>
            This instrument does not support options trading. Try an index (NIFTY, BANKNIFTY) or an F&amp;O equity (RELIANCE, TCS, etc.)
          </div>
        </div>
      ) : rows.length === 0 ? (
        <div style={{ color: '#fbbf24', padding: 40, textAlign: 'center' }}>
          No options chain data available. Ensure Dhan API or NSE Live is active.
        </div>
      ) : (
        <OptionsChainPanel rows={rows} maxPainStrike={maxPain} spotPrice={spotPrice} lotSize={lotSize} />
      )}
    </div>
  )
}
