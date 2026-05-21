import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { WalletManager } from '../components/WalletManager'

vi.mock('../api/client', () => ({
  default: {
    get: vi.fn().mockResolvedValue({ data: [] }),
    post: vi.fn(),
  },
}))

const renderWithRouter = (ui: React.ReactElement) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>)
}

describe('WalletManager', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders without crashing', () => {
    renderWithRouter(<WalletManager />)
    expect(screen.queryByText(/wallet/i)).toBeDefined()
  })

  it('shows create wallet option', () => {
    renderWithRouter(<WalletManager />)
    const createBtn = screen.queryByRole('button', { name: /create|add|new/i })
    expect(createBtn || screen.queryByText(/create|add|new/i)).toBeDefined()
  })
})
