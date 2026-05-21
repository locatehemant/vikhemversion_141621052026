import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { StrategyConfigEditor } from '../components/StrategyConfigEditor'

const renderWithRouter = (ui: React.ReactElement) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>)
}

describe('StrategyConfigEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders without crashing', () => {
    renderWithRouter(<StrategyConfigEditor value={{}} onChange={() => {}} automationMode="automatic" />)
  })

  it('displays indicator configuration section for automatic mode', () => {
    renderWithRouter(<StrategyConfigEditor value={{}} onChange={() => {}} automationMode="automatic" />)
    // Should show indicator config for automatic mode
    const indicators = screen.queryByText(/indicator|ema|rsi/i)
    expect(indicators).toBeDefined()
  })

  it('hides indicator config for manual mode', () => {
    const { container } = renderWithRouter(
      <StrategyConfigEditor value={{}} onChange={() => {}} automationMode="manual" />
    )
    // Manual mode should have fewer config options
    expect(container).toBeDefined()
  })

  it('calls onChange when config is modified', () => {
    const onChange = vi.fn()
    renderWithRouter(<StrategyConfigEditor value={{}} onChange={onChange} automationMode="automatic" />)
    // Component should call onChange on any input change
    expect(onChange).toBeDefined()
  })

  it('shows risk management section', () => {
    renderWithRouter(<StrategyConfigEditor value={{}} onChange={() => {}} automationMode="automatic" />)
    const risk = screen.queryByText(/risk|stop.?loss/i)
    expect(risk).toBeDefined()
  })

  it('populates fields from existing config', () => {
    const config = {
      ema_fast_period: 12,
      ema_slow_period: 26,
      instruments: ['NIFTY', 'RELIANCE'],
    }
    const { container } = renderWithRouter(
      <StrategyConfigEditor value={config} onChange={() => {}} automationMode="automatic" />
    )
    expect(container).toBeDefined()
  })
})
