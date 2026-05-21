import React from 'react'

interface GreeksAgg {
  net_delta: number
  net_gamma: number
  net_theta: number
  net_vega: number
}

interface Props {
  greeks: GreeksAgg
}

function riskInterpretation(g: GreeksAgg): Array<{ text: string; color: string }> {
  const items: Array<{ text: string; color: string }> = []

  // Direction
  if (Math.abs(g.net_delta) < 0.05) {
    items.push({ text: 'Direction: Delta-neutral', color: '#9ca3af' })
  } else if (g.net_delta > 0) {
    items.push({ text: `Direction: Bullish (Δ ${g.net_delta > 0.3 ? 'strongly' : 'slightly'} positive)`, color: '#34d399' })
  } else {
    items.push({ text: `Direction: Bearish (Δ ${g.net_delta < -0.3 ? 'strongly' : 'slightly'} negative)`, color: '#f87171' })
  }

  // Time decay
  if (g.net_theta > 0) {
    items.push({ text: `Time decay: Earning ₹${Math.abs(g.net_theta).toFixed(2)}/day (Θ > 0)`, color: '#34d399' })
  } else if (g.net_theta < 0) {
    items.push({ text: `Time decay: Losing ₹${Math.abs(g.net_theta).toFixed(2)}/day (Θ < 0)`, color: '#f87171' })
  } else {
    items.push({ text: 'Time decay: Neutral', color: '#9ca3af' })
  }

  // Volatility
  if (g.net_vega > 0) {
    items.push({ text: `Volatility: Long vol — gains if IV rises`, color: '#a78bfa' })
  } else if (g.net_vega < 0) {
    items.push({ text: `Volatility: Short vol — gains if IV drops`, color: '#f59e0b' })
  } else {
    items.push({ text: 'Volatility: Vega-neutral', color: '#9ca3af' })
  }

  // Gamma risk
  if (Math.abs(g.net_gamma) < 0.001) {
    items.push({ text: 'Gamma risk: Low', color: '#9ca3af' })
  } else if (g.net_gamma > 0) {
    items.push({ text: 'Gamma risk: Long gamma — benefits from large moves', color: '#34d399' })
  } else {
    items.push({ text: 'Gamma risk: Short gamma — vulnerable to large moves', color: '#f87171' })
  }

  return items
}

export const GreeksSummary: React.FC<Props> = ({ greeks }) => {
  const items = riskInterpretation(greeks)

  return (
    <div style={{ background: '#1f2937', borderRadius: 8, padding: 16, border: '1px solid #374151' }}>
      <h3 style={{ margin: '0 0 12px', fontSize: 14, color: '#e5e7eb' }}>Position Greeks</h3>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 16 }}>
        {[
          { label: 'Net Δ', value: greeks.net_delta.toFixed(4), color: greeks.net_delta > 0 ? '#34d399' : greeks.net_delta < 0 ? '#f87171' : '#9ca3af' },
          { label: 'Net Γ', value: greeks.net_gamma.toFixed(6), color: '#60a5fa' },
          { label: 'Net Θ', value: `₹${greeks.net_theta.toFixed(2)}/day`, color: greeks.net_theta > 0 ? '#34d399' : '#f87171' },
          { label: 'Net Vega', value: `₹${greeks.net_vega.toFixed(2)}/1%`, color: '#a78bfa' },
        ].map((g) => (
          <div key={g.label} style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 11, color: '#9ca3af', marginBottom: 2 }}>{g.label}</div>
            <div style={{ fontSize: 16, fontWeight: 600, color: g.color }}>{g.value}</div>
          </div>
        ))}
      </div>

      <div style={{ borderTop: '1px solid #374151', paddingTop: 12 }}>
        <div style={{ fontSize: 12, color: '#9ca3af', marginBottom: 8, fontWeight: 600 }}>Risk Profile</div>
        {items.map((item, i) => (
          <div key={i} style={{ fontSize: 12, color: item.color, marginBottom: 4, paddingLeft: 8 }}>
            • {item.text}
          </div>
        ))}
      </div>
    </div>
  )
}
