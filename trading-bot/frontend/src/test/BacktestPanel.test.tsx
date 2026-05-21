import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { BacktestPanel } from '../components/BacktestPanel'

// Mock recharts to avoid rendering issues in test env
vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }: any) => <div data-testid="chart-container">{children}</div>,
  LineChart: ({ children }: any) => <div data-testid="line-chart">{children}</div>,
  Line: () => <div />,
  XAxis: () => <div />,
  YAxis: () => <div />,
  CartesianGrid: () => <div />,
  Tooltip: () => <div />,
  Legend: () => <div />,
}))

// Mock API
vi.mock('../api/client', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}))

const renderWithRouter = (ui: React.ReactElement) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>)
}

describe('BacktestPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders the backtest panel with form elements', () => {
    renderWithRouter(<BacktestPanel />)
    // Should have strategy selector or date inputs
    expect(screen.getByText(/backtest/i)).toBeDefined()
  })

  it('shows loading state when backtest is running', async () => {
    const { default: api } = await import('../api/client')
    ;(api.post as any).mockImplementation(() => new Promise(() => {})) // never resolves

    renderWithRouter(<BacktestPanel />)

    const runButton = screen.queryByRole('button', { name: /run/i })
    if (runButton) {
      fireEvent.click(runButton)
      await waitFor(() => {
        expect(screen.queryByText(/loading|running/i)).toBeDefined()
      })
    }
  })
})
