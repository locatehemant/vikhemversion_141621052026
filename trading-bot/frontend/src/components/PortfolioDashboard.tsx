/**
 * PortfolioDashboard
 * Shows P&L chart with per-strategy overlay, strategy performance table, and wallet ROI.
 */
import React from 'react'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine, Legend,
} from 'recharts'
import type { StrategyPerformance, Wallet } from '@/types'

interface PnLPoint { date: string; pnl: number; cumulative: number }

interface PortfolioDashboardProps {
  pnlData: PnLPoint[]
  totalPnl: number
  winRate: number
  maxDrawdown: number
  strategyPerformance: StrategyPerformance[]
  wallets: Wallet[]
}

const STRATEGY_COLORS = [
  '#60a5fa', '#34d399', '#f59e0b', '#a78bfa', '#f87171',
  '#06b6d4', '#ec4899', '#84cc16', '#fb923c', '#6366f1',
]

export const PortfolioDashboard: React.FC<PortfolioDashboardProps> = ({
  pnlData, totalPnl, winRate, maxDrawdown, strategyPerformance, wallets,
}) => {
  const color = totalPnl >= 0 ? '#34d399' : '#f87171'

  // Build merged data for per-strategy overlay chart
  const mergedChartData = buildMergedChartData(strategyPerformance)

  return (
    <div>
      <h2 style={{ margin: '0 0 16px' }}>Portfolio Performance</h2>

      {/* KPI Cards */}
      <div style={{ display: 'flex', gap: 16, marginBottom: 24, flexWrap: 'wrap' }}>
        {[
          { label: 'Total P&L', value: `₹${totalPnl.toLocaleString()}`, color },
          { label: 'Win Rate', value: `${(winRate * 100).toFixed(1)}%`, color: '#60a5fa' },
          { label: 'Max Drawdown', value: `${(maxDrawdown * 100).toFixed(1)}%`, color: '#f87171' },
          { label: 'Total Trades', value: strategyPerformance.reduce((a, s) => a + s.total_trades, 0).toString(), color: '#a78bfa' },
        ].map((m) => (
          <div key={m.label} style={{
            background: '#1a1a2e', border: '1px solid #2d2d4a',
            borderRadius: 8, padding: '16px 24px', minWidth: 140, flex: 1,
          }}>
            <div style={{ fontSize: 12, color: '#9ca3af', marginBottom: 4 }}>{m.label}</div>
            <div style={{ fontSize: 22, fontWeight: 700, color: m.color }}>{m.value}</div>
          </div>
        ))}
      </div>

      {/* Aggregate Cumulative P&L Chart */}
      <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20, marginBottom: 24 }}>
        <h3 style={{ marginTop: 0 }}>Cumulative P&L (Portfolio)</h3>
        <ResponsiveContainer width="100%" height={250}>
          <LineChart data={pnlData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
            <XAxis dataKey="date" stroke="#6b7280" tick={{ fontSize: 11 }} />
            <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
            <Tooltip
              contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }}
              labelStyle={{ color: '#9ca3af' }}
            />
            <ReferenceLine y={0} stroke="#6b7280" strokeDasharray="4" />
            <Legend />
            <Line type="monotone" dataKey="cumulative" stroke="#60a5fa" dot={false} strokeWidth={2} name="Cumulative P&L" />
            <Line type="monotone" dataKey="pnl" stroke="#34d399" dot={false} strokeWidth={1.5} name="Daily P&L" />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Per-Strategy Performance Overlay Chart */}
      {strategyPerformance.length > 0 && mergedChartData.length > 0 && (
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20, marginBottom: 24 }}>
          <h3 style={{ marginTop: 0 }}>Strategy Performance Comparison</h3>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={mergedChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2d2d4a" />
              <XAxis dataKey="date" stroke="#6b7280" tick={{ fontSize: 11 }} />
              <YAxis stroke="#6b7280" tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{ background: '#1a1a2e', border: '1px solid #374151', borderRadius: 6 }}
                labelStyle={{ color: '#9ca3af' }}
              />
              <ReferenceLine y={0} stroke="#6b7280" strokeDasharray="4" />
              <Legend />
              {strategyPerformance.map((sp, idx) => (
                <Line
                  key={sp.strategy_id}
                  type="monotone"
                  dataKey={sp.strategy_name}
                  stroke={STRATEGY_COLORS[idx % STRATEGY_COLORS.length]}
                  dot={false}
                  strokeWidth={2}
                  connectNulls
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Per-Strategy Performance Table */}
      {strategyPerformance.length > 0 && (
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20, marginBottom: 24 }}>
          <h3 style={{ marginTop: 0 }}>Strategy Breakdown</h3>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #374151' }}>
                  <th style={thStyle}>Strategy</th>
                  <th style={thStyle}>Trades</th>
                  <th style={thStyle}>Wins</th>
                  <th style={thStyle}>Losses</th>
                  <th style={thStyle}>Win Rate</th>
                  <th style={thStyle}>P&L</th>
                </tr>
              </thead>
              <tbody>
                {strategyPerformance.map((sp, idx) => (
                  <tr key={sp.strategy_id} style={{ borderBottom: '1px solid #2d2d4a' }}>
                    <td style={tdStyle}>
                      <span style={{
                        display: 'inline-block', width: 10, height: 10, borderRadius: '50%',
                        background: STRATEGY_COLORS[idx % STRATEGY_COLORS.length], marginRight: 8,
                      }} />
                      {sp.strategy_name}
                    </td>
                    <td style={tdStyle}>{sp.total_trades}</td>
                    <td style={{ ...tdStyle, color: '#34d399' }}>{sp.winning_trades}</td>
                    <td style={{ ...tdStyle, color: '#f87171' }}>{sp.losing_trades}</td>
                    <td style={tdStyle}>{(sp.win_rate * 100).toFixed(1)}%</td>
                    <td style={{ ...tdStyle, color: sp.total_pnl >= 0 ? '#34d399' : '#f87171', fontWeight: 600 }}>
                      ₹{sp.total_pnl.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Wallet Summary */}
      {wallets.length > 0 && (
        <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20 }}>
          <h3 style={{ marginTop: 0 }}>Wallet Status</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12 }}>
            {wallets.map((w) => {
              const change = w.balance - w.initial_balance
              const pct = w.initial_balance > 0 ? (change / w.initial_balance) * 100 : 0
              const changeColor = change >= 0 ? '#34d399' : '#f87171'
              return (
                <div key={w.id} style={{
                  background: '#16162a', border: '1px solid #2d2d4a', borderRadius: 8, padding: 16,
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                    <span style={{ fontWeight: 600 }}>
                      {w.wallet_type === 'paper' ? '📊' : '💰'} {w.name}
                    </span>
                    <span style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase' }}>{w.wallet_type}</span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
                    <span style={{ color: '#9ca3af' }}>Initial</span>
                    <span>₹{w.initial_balance.toLocaleString()}</span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
                    <span style={{ color: '#9ca3af' }}>Current</span>
                    <span style={{ fontWeight: 600 }}>₹{w.balance.toLocaleString()}</span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                    <span style={{ color: '#9ca3af' }}>Change</span>
                    <span style={{ color: changeColor, fontWeight: 600 }}>
                      {change >= 0 ? '+' : ''}₹{change.toLocaleString()} ({pct >= 0 ? '+' : ''}{pct.toFixed(2)}%)
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

/** Merge per-strategy daily P&L into a single array keyed by date for chart overlay */
function buildMergedChartData(strategies: StrategyPerformance[]): Array<Record<string, string | number>> {
  const dateMap = new Map<string, Record<string, string | number>>()

  for (const strat of strategies) {
    for (const point of strat.daily_pnl) {
      if (!dateMap.has(point.date)) {
        dateMap.set(point.date, { date: point.date })
      }
      dateMap.get(point.date)![strat.strategy_name] = point.cumulative ?? point.cumulative_pnl ?? 0
    }
  }

  return Array.from(dateMap.values()).sort((a, b) =>
    (a.date as string).localeCompare(b.date as string)
  )
}

const thStyle: React.CSSProperties = {
  textAlign: 'left', padding: '8px 12px', color: '#9ca3af', fontWeight: 500, fontSize: 12,
}
const tdStyle: React.CSSProperties = {
  padding: '10px 12px', color: '#e5e7eb',
}
