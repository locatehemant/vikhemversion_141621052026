/**
 * InstrumentSearch — typeahead autocomplete with debounce + removable chip selection.
 * Searches the backend /instruments/search endpoint.
 * Allows adding custom instruments not in the registry.
 */
import React, { useState, useRef, useEffect, useCallback } from 'react'
import api from '@/api/client'

interface Instrument {
  symbol: string
  name: string
  exchange: string
  type: string
}

interface Props {
  selected: string[]
  onChange: (instruments: string[]) => void
  placeholder?: string
  disabled?: boolean
  allowCustom?: boolean
}

export const InstrumentSearch: React.FC<Props> = ({ selected, onChange, placeholder = 'Search instruments...', disabled, allowCustom = true }) => {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Instrument[]>([])
  const [isOpen, setIsOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [addingCustom, setAddingCustom] = useState(false)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const containerRef = useRef<HTMLDivElement>(null)

  const search = useCallback(async (q: string) => {
    if (!q.trim()) { setResults([]); return }
    setLoading(true)
    try {
      const { data } = await api.get('/instruments/search', { params: { q, limit: 15 } })
      setResults(data.filter((i: Instrument) => !selected.includes(i.symbol)))
    } catch {
      setResults([])
    } finally {
      setLoading(false)
    }
  }, [selected])

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    if (!query.trim()) { setResults([]); return }
    debounceRef.current = setTimeout(() => search(query), 300)
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current) }
  }, [query, search])

  // Close dropdown on outside click
  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [])

  const addInstrument = (symbol: string) => {
    if (!selected.includes(symbol)) {
      onChange([...selected, symbol])
    }
    setQuery('')
    setResults([])
    setIsOpen(false)
  }

  const removeInstrument = (symbol: string) => {
    onChange(selected.filter(s => s !== symbol))
  }

  const handleAddCustom = async () => {
    const symbol = query.trim().toUpperCase()
    if (!symbol || selected.includes(symbol)) return
    setAddingCustom(true)
    try {
      await api.post('/instruments/custom', { symbol, name: symbol, exchange: 'CUSTOM', instrument_type: 'equity' })
    } catch {
      // If 409 (already exists), that's fine — just add it to selection
    }
    addInstrument(symbol)
    setAddingCustom(false)
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && query.trim() && results.length === 0 && allowCustom && !loading) {
      e.preventDefault()
      handleAddCustom()
    }
  }

  const showNoResults = isOpen && !loading && query.trim().length >= 2 && results.length === 0

  return (
    <div ref={containerRef} style={{ position: 'relative' }}>
      {/* Selected chips */}
      {selected.length > 0 && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          {selected.map(sym => (
            <span key={sym} style={{
              background: '#374151', borderRadius: 16, padding: '3px 10px',
              fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4, color: '#e5e7eb',
            }}>
              {sym}
              {!disabled && (
                <button
                  onClick={() => removeInstrument(sym)}
                  style={{ background: 'none', border: 'none', color: '#f87171', cursor: 'pointer', fontSize: 14, lineHeight: 1, padding: 0 }}
                >×</button>
              )}
            </span>
          ))}
        </div>
      )}

      {/* Search input */}
      {!disabled && (
        <input
          type="text"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setIsOpen(true) }}
          onFocus={() => setIsOpen(true)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          style={{
            width: '100%', padding: '7px 10px', borderRadius: 4,
            border: '1px solid #374151', background: '#1a1a2e', color: '#e5e7eb',
            fontSize: 13, boxSizing: 'border-box',
          }}
        />
      )}

      {/* Dropdown results */}
      {isOpen && (results.length > 0 || loading || showNoResults) && (
        <div style={{
          position: 'absolute', top: '100%', left: 0, right: 0, marginTop: 4,
          background: '#111827', border: '1px solid #374151', borderRadius: 6,
          maxHeight: 240, overflowY: 'auto', zIndex: 50,
        }}>
          {loading && <div style={{ padding: '8px 12px', fontSize: 12, color: '#9ca3af' }}>Searching...</div>}
          {results.map(instr => (
            <div
              key={instr.symbol}
              onClick={() => addInstrument(instr.symbol)}
              style={{
                padding: '8px 12px', cursor: 'pointer', fontSize: 12,
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                borderBottom: '1px solid #1f2937',
              }}
              onMouseEnter={(e) => (e.currentTarget.style.background = '#1e293b')}
              onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
            >
              <div>
                <span style={{ color: '#e5e7eb', fontWeight: 500 }}>{instr.symbol}</span>
                <span style={{ color: '#6b7280', marginLeft: 8 }}>{instr.name}</span>
              </div>
              <span style={{ color: '#6b7280', fontSize: 10 }}>{instr.exchange} · {instr.type}</span>
            </div>
          ))}

          {/* Add custom instrument option */}
          {showNoResults && allowCustom && (
            <div style={{ padding: '8px 12px', borderTop: results.length > 0 ? '1px solid #374151' : 'none' }}>
              <div style={{ fontSize: 11, color: '#9ca3af', marginBottom: 6 }}>
                No matching instruments found
              </div>
              <button
                onClick={handleAddCustom}
                disabled={addingCustom}
                style={{
                  width: '100%', padding: '6px 10px', borderRadius: 4,
                  border: '1px dashed #4b5563', background: '#1f2937', color: '#60a5fa',
                  fontSize: 12, cursor: 'pointer', textAlign: 'left',
                }}
              >
                {addingCustom ? 'Adding...' : `+ Add "${query.trim().toUpperCase()}" as custom instrument`}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
