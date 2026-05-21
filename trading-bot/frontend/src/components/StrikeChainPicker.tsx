import React, { useMemo } from 'react'

interface ChainItem {
  strike_price: number
  option_type: string
  premium?: number
  greeks?: Record<string, number>
  iv?: number
  oi?: number
}

interface SelectedLeg {
  action: 'buy' | 'sell'
  option_type: 'call' | 'put'
  strike: number
  premium: number
}

interface Props {
  chain: ChainItem[]
  spot: number
  atmStrike: number
  selectedLegs: SelectedLeg[]
  onAddLeg: (leg: SelectedLeg) => void
  onRemoveLeg: (strike: number, optionType: 'call' | 'put') => void
}

export const StrikeChainPicker: React.FC<Props> = ({
  chain, spot, atmStrike, selectedLegs, onAddLeg, onRemoveLeg,
}) => {
  const strikeMap = useMemo(() => {
    const map = new Map<number, { ce?: ChainItem; pe?: ChainItem }>()
    for (const item of chain) {
      const s = item.strike_price
      if (!map.has(s)) map.set(s, {})
      const entry = map.get(s)!
      if (item.option_type === 'CE') entry.ce = item
      else entry.pe = item
    }
    return new Map([...map.entries()].sort((a, b) => a[0] - b[0]))
  }, [chain])

  const isSelected = (strike: number, optType: 'call' | 'put') =>
    selectedLegs.some((l) => l.strike === strike && l.option_type === optType)

  const getSelectedLeg = (strike: number, optType: 'call' | 'put') =>
    selectedLegs.find((l) => l.strike === strike && l.option_type === optType)

  const handleClick = (strike: number, optType: 'call' | 'put', premium: number) => {
    if (isSelected(strike, optType)) {
      onRemoveLeg(strike, optType)
    } else {
      onAddLeg({ action: 'buy', option_type: optType, strike, premium })
    }
  }

  const cellStyle = (strike: number, optType: 'call' | 'put', isItm: boolean): React.CSSProperties => {
    const sel = isSelected(strike, optType)
    const leg = getSelectedLeg(strike, optType)
    return {
      padding: '6px 10px',
      cursor: 'pointer',
      fontSize: 12,
      textAlign: optType === 'call' ? 'right' as const : 'left' as const,
      background: sel
        ? leg?.action === 'buy' ? '#065f4620' : '#7f1d1d20'
        : isItm ? '#1e293b' : 'transparent',
      borderBottom: '1px solid #1f2937',
      transition: 'background 0.15s',
    }
  }

  return (
    <div style={{
      background: '#111827', borderRadius: 8, border: '1px solid #374151',
      maxHeight: 360, overflowY: 'auto',
    }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ position: 'sticky', top: 0, background: '#111827', zIndex: 1, borderBottom: '1px solid #374151' }}>
            <th style={{ padding: '8px 10px', textAlign: 'right', color: '#9ca3af' }}>OI</th>
            <th style={{ padding: '8px 10px', textAlign: 'right', color: '#9ca3af' }}>Δ</th>
            <th style={{ padding: '8px 10px', textAlign: 'right', color: '#34d399', fontWeight: 600 }}>CE Prem</th>
            <th style={{ padding: '8px 10px', textAlign: 'center', color: '#fbbf24', fontWeight: 600 }}>Strike</th>
            <th style={{ padding: '8px 10px', textAlign: 'left', color: '#f87171', fontWeight: 600 }}>PE Prem</th>
            <th style={{ padding: '8px 10px', textAlign: 'left', color: '#9ca3af' }}>Δ</th>
            <th style={{ padding: '8px 10px', textAlign: 'left', color: '#9ca3af' }}>OI</th>
          </tr>
        </thead>
        <tbody>
          {[...strikeMap.entries()].map(([strike, { ce, pe }]) => {
            const isAtm = strike === atmStrike
            const ceItm = strike < spot
            const peItm = strike > spot
            const selCe = isSelected(strike, 'call')
            const selPe = isSelected(strike, 'put')
            const ceLeg = getSelectedLeg(strike, 'call')
            const peLeg = getSelectedLeg(strike, 'put')

            return (
              <tr key={strike} style={{ borderLeft: isAtm ? '3px solid #fbbf24' : '3px solid transparent' }}>
                <td style={{ ...cellStyle(strike, 'call', ceItm), textAlign: 'right', color: '#6b7280' }}>
                  {ce?.oi ?? '—'}
                </td>
                <td style={{ ...cellStyle(strike, 'call', ceItm), textAlign: 'right', color: '#60a5fa' }}>
                  {ce?.greeks?.delta != null ? ce.greeks.delta.toFixed(2) : '—'}
                </td>
                <td
                  onClick={() => ce && handleClick(strike, 'call', ce.premium ?? 0)}
                  style={{
                    ...cellStyle(strike, 'call', ceItm),
                    fontWeight: selCe ? 600 : 400,
                    color: selCe ? (ceLeg?.action === 'buy' ? '#34d399' : '#f87171') : '#d1d5db',
                  }}
                >
                  {ce?.premium != null ? `₹${ce.premium.toFixed(1)}` : '—'}
                  {selCe && (
                    <span style={{
                      marginLeft: 4, fontSize: 9, padding: '1px 4px',
                      borderRadius: 2, fontWeight: 700,
                      background: ceLeg?.action === 'buy' ? '#065f46' : '#7f1d1d',
                      color: '#fff',
                    }}>
                      {ceLeg?.action === 'buy' ? 'B' : 'S'}
                    </span>
                  )}
                </td>
                <td style={{
                  padding: '6px 10px', textAlign: 'center', fontWeight: 600,
                  borderBottom: '1px solid #1f2937',
                  color: isAtm ? '#fbbf24' : '#e5e7eb',
                  background: isAtm ? '#fbbf2410' : 'transparent',
                  fontSize: 12,
                }}>
                  {strike.toFixed(0)}
                </td>
                <td
                  onClick={() => pe && handleClick(strike, 'put', pe.premium ?? 0)}
                  style={{
                    ...cellStyle(strike, 'put', peItm),
                    textAlign: 'left',
                    fontWeight: selPe ? 600 : 400,
                    color: selPe ? (peLeg?.action === 'buy' ? '#34d399' : '#f87171') : '#d1d5db',
                  }}
                >
                  {selPe && (
                    <span style={{
                      marginRight: 4, fontSize: 9, padding: '1px 4px',
                      borderRadius: 2, fontWeight: 700,
                      background: peLeg?.action === 'buy' ? '#065f46' : '#7f1d1d',
                      color: '#fff',
                    }}>
                      {peLeg?.action === 'buy' ? 'B' : 'S'}
                    </span>
                  )}
                  {pe?.premium != null ? `₹${pe.premium.toFixed(1)}` : '—'}
                </td>
                <td style={{ ...cellStyle(strike, 'put', peItm), textAlign: 'left', color: '#60a5fa' }}>
                  {pe?.greeks?.delta != null ? pe.greeks.delta.toFixed(2) : '—'}
                </td>
                <td style={{ ...cellStyle(strike, 'put', peItm), textAlign: 'left', color: '#6b7280' }}>
                  {pe?.oi ?? '—'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
