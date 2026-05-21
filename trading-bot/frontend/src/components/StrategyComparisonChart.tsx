/**
 * StrategyComparisonChart — compare cumulative P&L across strategies
 */
import React, { useEffect, useState } from 'react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import api from '@/api/client'

const COLORS = ['#60a5fa', '#34d399', '#f87171', '#fbbf24', '#a78bfa', '#fb923c', '#22d3ee', '#e879f9']

interface StrategyOption {
  id: string
  name: string
}

export const StrategyComparisonChart: React.FC = () => {
  const [strategies, setStrategies] = useState<StrategyOption[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [chartData, setChartData] = useState<any[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.get('/strategies/').then(r => {
      const list = r.data.map((s: any) => ({ id: s.id, name: s.name }))
      setStrategies(list)
      // Auto-select first 3
      setSelected(list.slice(0, 3).map((s: StrategyOption) => s.id))
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (selected.length === 0) { setChartData([]); return }
    setLoading(true)

    Promise.all(
      selected.map(id =>
        api.get(`/strategies/${id}/performance`)
          .then(r => ({ id, data: r.data }))
          .catch(() => ({ id, data: null }))
      )
    ).then(results => {
      // Build unified timeline from equity curves
      const timelineMap = new Map<string, Record<string, number>>()

      for (const { id, data } of results) {
        if (!data?.equity_curve) continue
        const name = strategies.find(s => s.id === id)?.name || id.slice(0, 8)
        for (const point of data.equity_curve) {
          const dateKey = point.date || point.timestamp || point.x
          if (!dateKey) continue
          if (!timelineMap.has(dateKey)) timelineMap.set(dateKey, {})
          const entry = timelineMap.get(dateKey)!
          entry[name] = point.value ?? point.equity ?? point.y ?? 0
        }
      }

      const sorted = Array.from(timelineMap.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .map(([date, values]) => ({ date, ...values }))

      setChartData(sorted)
    }).finally(() => setLoading(false))
  }, [selected, strategies])

  const toggleStrategy = (id: string) => {
    setSelected(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    )
  }

  const selectedNames = selected.map(id => strategies.find(s => s.id === id)?.name || id.slice(0, 8))

  return (
    <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
      <h3 style={{ marginTop: 0, fontSize: 14, marginBottom: 12 }}>Strategy Comparison</h3>

      {/* Strategy selector */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 16 }}>
        {strategies.map(s => (
          <button
            key={s.id}
            onClick={() => toggleStrategy(s.id)}
            style={{
              padding: '4px 10px',
              fontSize: 11,
              borderRadius: 4,
              border: selected.includes(s.id) ? '1px solid #60a5fa' : '1px solid #374151',
              background: selected.includes(s.id) ? '#1e3a5f' : 'transparent',
              color: selected.includes(s.id) ? '#93c5fd' : '#9ca3af',
              cursor: 'pointer',
            }}
          >
            {s.name}
          </button>
        ))}
      </div>

      {loading ? (
        <div style={{ fontSize: 12, color: '#9ca3af', padding: 20, textAlign: 'center' }}>Loading chart data...</div>
      ) : chartData.length === 0 ? (
        <div style={{ fontSize: 12, color: '#9ca3af', padding: 20, textAlign: 'center' }}>
          {selected.length === 0 ? 'Select strategies to compare' : 'No equity curve data available'}
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
            <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#9ca3af' }} />
            <YAxis tick={{ fontSize: 10, fill: '#9ca3af' }} />
            <Tooltip
              contentStyle={{ background: '#111827', border: '1px solid #374151', fontSize: 12 }}
              labelStyle={{ color: '#9ca3af' }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {selectedNames.map((name, i) => (
              <Line
                key={name}
                type="monotone"
                dataKey={name}
                stroke={COLORS[i % COLORS.length]}
                dot={false}
                strokeWidth={2}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
