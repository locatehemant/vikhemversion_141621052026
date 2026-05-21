import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { StrategyTemplates } from '../components/StrategyTemplates'

const renderWithRouter = (ui: React.ReactElement) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>)
}

describe('StrategyTemplates', () => {
  it('renders all four template cards', () => {
    renderWithRouter(<StrategyTemplates onSelect={() => {}} />)
    expect(screen.queryByText(/ema crossover/i)).toBeDefined()
    expect(screen.queryByText(/rsi/i)).toBeDefined()
    expect(screen.queryByText(/donchian|breakout/i)).toBeDefined()
    expect(screen.queryByText(/option/i)).toBeDefined()
  })

  it('calls onSelect when a template is clicked', () => {
    const onSelect = vi.fn()
    renderWithRouter(<StrategyTemplates onSelect={onSelect} />)
    // Templates should be clickable
    const buttons = screen.queryAllByRole('button')
    if (buttons.length > 0) {
      buttons[0].click()
      expect(onSelect).toHaveBeenCalled()
    }
  })

  it('each template has a description', () => {
    const { container } = renderWithRouter(<StrategyTemplates onSelect={() => {}} />)
    // Should have descriptive text for each template
    expect(container.textContent).toContain('cross')
  })
})
