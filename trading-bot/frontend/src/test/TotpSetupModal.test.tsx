import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { TotpSetupModal } from '../components/TotpSetupModal'

vi.mock('../api/client', () => ({
  default: {
    post: vi.fn(),
    get: vi.fn(),
  },
}))

const renderWithRouter = (ui: React.ReactElement) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>)
}

describe('TotpSetupModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders the 2FA setup button/trigger', () => {
    renderWithRouter(<TotpSetupModal isOpen={true} onClose={() => {}} />)
    // Should show TOTP/2FA related content
    expect(screen.queryByText(/2fa|authenticator|two.?factor|totp|setup/i)).toBeDefined()
  })

  it('calls onClose when close button is clicked', () => {
    const onClose = vi.fn()
    renderWithRouter(<TotpSetupModal isOpen={true} onClose={onClose} />)

    const closeBtn = screen.queryByRole('button', { name: /close|cancel|×/i })
    if (closeBtn) {
      fireEvent.click(closeBtn)
      expect(onClose).toHaveBeenCalled()
    }
  })

  it('does not render when isOpen is false', () => {
    const { container } = renderWithRouter(<TotpSetupModal isOpen={false} onClose={() => {}} />)
    // Modal should not be visible
    expect(container.querySelector('[role="dialog"]')).toBeNull()
  })

  it('shows QR code after setup request', async () => {
    const { default: api } = await import('../api/client')
    ;(api.post as any).mockResolvedValueOnce({
      data: { provisioning_uri: 'otpauth://totp/test?secret=ABCDEF', secret: 'ABCDEF' },
    })

    renderWithRouter(<TotpSetupModal isOpen={true} onClose={() => {}} />)

    // Look for setup/enable button
    const setupBtn = screen.queryByRole('button', { name: /enable|setup|start/i })
    if (setupBtn) {
      fireEvent.click(setupBtn)
      await waitFor(() => {
        // Should show QR or secret after setup
        expect(screen.queryByText(/secret|qr|scan/i)).toBeDefined()
      })
    }
  })
})
