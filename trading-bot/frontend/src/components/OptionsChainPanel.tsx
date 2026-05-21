/**
 * OptionsChainPanel
 * Full options chain with all Greeks, volume, OI, bid/ask, LTP, moneyness,
 * intrinsic/time value, breakeven %, OI in lots, and POP.
 * Max Pain strike highlighted in amber. ATM strike highlighted in blue.
 */
import React from 'react'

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

interface OptionsChainPanelProps {
  rows: OptionRow[]
  maxPainStrike: number
  spotPrice: number
  lotSize: number
}

const th = { padding: '6px 8px', fontSize: 11, whiteSpace: 'nowrap' as const, borderBottom: '1px solid #333' }
const td = { padding: '5px 7px', fontSize: 12, textAlign: 'right' as const, whiteSpace: 'nowrap' as const }

const fmt = (v: number | undefined, d: number) => v != null && v !== 0 ? v.toFixed(d) : '-'
const fmtInt = (v: number | undefined) => v != null ? v.toLocaleString() : '-'
const fmtPct = (v: number | undefined) => v != null && v !== 0 ? `${v.toFixed(2)}%` : '-'

const MoneynessTag: React.FC<{ m: string }> = ({ m }) => {
  const color = m === 'ITM' ? '#34d399' : m === 'OTM' ? '#f87171' : '#fbbf24'
  return <span style={{ fontSize: 9, fontWeight: 600, color, marginLeft: 4 }}>{m}</span>
}

export const OptionsChainPanel: React.FC<OptionsChainPanelProps> = ({ rows, maxPainStrike }) => {
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ background: '#111827' }}>
            {/* Call side headers */}
            <th colSpan={14} style={{ ...th, textAlign: 'center', color: '#34d399', borderRight: '2px solid #374151' }}>CALLS</th>
            <th colSpan={3} style={{ ...th, textAlign: 'center', color: '#e5e7eb', background: '#1e3a5f' }}>STRIKE</th>
            {/* Put side headers */}
            <th colSpan={14} style={{ ...th, textAlign: 'center', color: '#f87171', borderLeft: '2px solid #374151' }}>PUTS</th>
          </tr>
          <tr style={{ background: '#0f172a' }}>
            {/* Call columns */}
            <th style={{ ...th, color: '#9ca3af' }}>OI</th>
            <th style={{ ...th, color: '#9ca3af' }}>OI Lots</th>
            <th style={{ ...th, color: '#9ca3af' }}>OI Chg</th>
            <th style={{ ...th, color: '#9ca3af' }}>Vol</th>
            <th style={{ ...th, color: '#9ca3af' }}>IV%</th>
            <th style={{ ...th, color: '#9ca3af' }}>LTP</th>
            <th style={{ ...th, color: '#9ca3af' }}>Bid</th>
            <th style={{ ...th, color: '#9ca3af' }}>Ask</th>
            <th style={{ ...th, color: '#60a5fa' }}>Δ</th>
            <th style={{ ...th, color: '#a78bfa' }}>Γ</th>
            <th style={{ ...th, color: '#f87171' }}>θ</th>
            <th style={{ ...th, color: '#fbbf24' }}>V</th>
            <th style={{ ...th, color: '#9ca3af' }}>Intr</th>
            <th style={{ ...th, color: '#9ca3af', borderRight: '2px solid #374151' }}>Time</th>
            {/* Strike */}
            <th style={{ ...th, textAlign: 'center', background: '#1e3a5f', color: '#e5e7eb' }}>Strike</th>
            <th style={{ ...th, textAlign: 'center', background: '#1e3a5f', color: '#9ca3af', fontSize: 9 }}>BE%</th>
            <th style={{ ...th, textAlign: 'center', background: '#1e3a5f', color: '#9ca3af', fontSize: 9 }}>POP</th>
            {/* Put columns */}
            <th style={{ ...th, color: '#9ca3af', borderLeft: '2px solid #374151' }}>Time</th>
            <th style={{ ...th, color: '#9ca3af' }}>Intr</th>
            <th style={{ ...th, color: '#fbbf24' }}>V</th>
            <th style={{ ...th, color: '#f87171' }}>θ</th>
            <th style={{ ...th, color: '#a78bfa' }}>Γ</th>
            <th style={{ ...th, color: '#60a5fa' }}>Δ</th>
            <th style={{ ...th, color: '#9ca3af' }}>Ask</th>
            <th style={{ ...th, color: '#9ca3af' }}>Bid</th>
            <th style={{ ...th, color: '#9ca3af' }}>LTP</th>
            <th style={{ ...th, color: '#9ca3af' }}>IV%</th>
            <th style={{ ...th, color: '#9ca3af' }}>Vol</th>
            <th style={{ ...th, color: '#9ca3af' }}>OI Chg</th>
            <th style={{ ...th, color: '#9ca3af' }}>OI Lots</th>
            <th style={{ ...th, color: '#9ca3af' }}>OI</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const isMaxPain = row.strike === maxPainStrike
            const isATM = row.moneyness === 'ATM'
            const c = row.call
            const p = row.put
            const bgColor = isMaxPain ? '#451a03' : isATM ? '#1e3a5f22' : undefined
            const callBg = c && row.moneyness === 'ITM' && row.call ? '#052e1611' : undefined
            const putBg = p && row.moneyness === 'ITM' && row.put ? '#052e1611' : undefined

            return (
              <tr key={row.strike} style={{ borderBottom: '1px solid #1a1a2e', background: bgColor }}>
                {/* Call side */}
                <td style={{ ...td, background: callBg }}>{fmtInt(c?.oi)}</td>
                <td style={{ ...td, background: callBg, color: '#6b7280' }}>{fmtInt(c?.oi_lots)}</td>
                <td style={{ ...td, background: callBg, color: (c?.change_oi ?? 0) > 0 ? '#34d399' : (c?.change_oi ?? 0) < 0 ? '#f87171' : '#6b7280' }}>{fmtInt(c?.change_oi)}</td>
                <td style={{ ...td, background: callBg, color: '#9ca3af' }}>{fmtInt(c?.volume)}</td>
                <td style={{ ...td, background: callBg, color: '#fbbf24' }}>{fmt(c?.iv, 1)}</td>
                <td style={{ ...td, background: callBg, fontWeight: 600 }}>{fmt(c?.ltp, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#6b7280' }}>{fmt(c?.bid, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#6b7280' }}>{fmt(c?.ask, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#60a5fa' }}>{fmt(c?.delta, 3)}</td>
                <td style={{ ...td, background: callBg, color: '#a78bfa' }}>{fmt(c?.gamma, 4)}</td>
                <td style={{ ...td, background: callBg, color: '#f87171' }}>{fmt(c?.theta, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#fbbf24' }}>{fmt(c?.vega, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#9ca3af' }}>{fmt(c?.intrinsic_value, 2)}</td>
                <td style={{ ...td, background: callBg, color: '#9ca3af', borderRight: '2px solid #374151' }}>{fmt(c?.time_value, 2)}</td>
                {/* Strike */}
                <td style={{ padding: '5px 10px', textAlign: 'center', fontWeight: 700, background: '#1e3a5f', color: isMaxPain ? '#fbbf24' : '#e5e7eb' }}>
                  {row.strike.toLocaleString()}
                  {isMaxPain && ' ★'}
                  <MoneynessTag m={row.moneyness} />
                </td>
                <td style={{ ...td, textAlign: 'center', background: '#1e3a5f', color: '#6b7280', fontSize: 10 }}>{fmtPct(c?.breakeven_pct)}</td>
                <td style={{ ...td, textAlign: 'center', background: '#1e3a5f', color: '#9ca3af', fontSize: 10 }}>
                  {c?.pop ? `${c.pop}%` : '-'}
                </td>
                {/* Put side */}
                <td style={{ ...td, background: putBg, color: '#9ca3af', borderLeft: '2px solid #374151' }}>{fmt(p?.time_value, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#9ca3af' }}>{fmt(p?.intrinsic_value, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#fbbf24' }}>{fmt(p?.vega, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#f87171' }}>{fmt(p?.theta, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#a78bfa' }}>{fmt(p?.gamma, 4)}</td>
                <td style={{ ...td, background: putBg, color: '#60a5fa' }}>{fmt(p?.delta, 3)}</td>
                <td style={{ ...td, background: putBg, color: '#6b7280' }}>{fmt(p?.ask, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#6b7280' }}>{fmt(p?.bid, 2)}</td>
                <td style={{ ...td, background: putBg, fontWeight: 600 }}>{fmt(p?.ltp, 2)}</td>
                <td style={{ ...td, background: putBg, color: '#fbbf24' }}>{fmt(p?.iv, 1)}</td>
                <td style={{ ...td, background: putBg, color: '#9ca3af' }}>{fmtInt(p?.volume)}</td>
                <td style={{ ...td, background: putBg, color: (p?.change_oi ?? 0) > 0 ? '#34d399' : (p?.change_oi ?? 0) < 0 ? '#f87171' : '#6b7280' }}>{fmtInt(p?.change_oi)}</td>
                <td style={{ ...td, background: putBg, color: '#6b7280' }}>{fmtInt(p?.oi_lots)}</td>
                <td style={{ ...td, background: putBg }}>{fmtInt(p?.oi)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
