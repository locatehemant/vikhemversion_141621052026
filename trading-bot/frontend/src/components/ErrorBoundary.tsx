import React, { Component } from 'react'

interface ErrorBoundaryProps {
  children: React.ReactNode
  fallback?: React.ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
  error: Error | null
  errorInfo: React.ErrorInfo | null
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    error: null,
    errorInfo: null,
  }

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    this.setState({ errorInfo })
    console.error('ErrorBoundary caught:', error, errorInfo)
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: null, errorInfo: null })
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback

      const { error, errorInfo } = this.state
      return (
        <div style={{
          background: '#1a1a2e', border: '1px solid #dc2626', borderRadius: 8,
          padding: 24, margin: 16, color: '#e5e7eb',
        }}>
          <h2 style={{ color: '#f87171', marginTop: 0 }}>⚠ Something went wrong</h2>
          <p style={{ color: '#9ca3af', fontSize: 14 }}>
            An unexpected error occurred in this section. Please try refreshing or check the logs.
          </p>

          {error && (
            <div style={{
              background: '#111827', border: '1px solid #374151', borderRadius: 6,
              padding: 12, marginTop: 12, fontSize: 13, fontFamily: 'monospace',
            }}>
              <strong style={{ color: '#f87171' }}>{error.name}:</strong>{' '}
              <span style={{ color: '#fca5a5' }}>{error.message}</span>
            </div>
          )}

          <div style={{ marginTop: 16, display: 'flex', gap: 12, alignItems: 'center' }}>
            <button
              onClick={this.handleRetry}
              style={{
                background: '#3b82f6', color: '#fff', border: 'none',
                borderRadius: 6, padding: '8px 16px', cursor: 'pointer',
                fontWeight: 600, fontSize: 13,
              }}
            >
              Retry
            </button>
            <a
              href="/api/data/logs"
              target="_blank"
              rel="noopener noreferrer"
              style={{
                color: '#60a5fa', textDecoration: 'underline', fontSize: 13,
              }}
            >
              📋 View System Logs
            </a>
            <button
              onClick={() => window.location.reload()}
              style={{
                background: '#374151', color: '#e5e7eb', border: 'none',
                borderRadius: 6, padding: '8px 16px', cursor: 'pointer',
                fontSize: 13,
              }}
            >
              Reload Page
            </button>
          </div>

          {errorInfo && (
            <details style={{ marginTop: 16 }}>
              <summary style={{ cursor: 'pointer', color: '#6b7280', fontSize: 12 }}>
                Technical Details (for support)
              </summary>
              <pre style={{
                background: '#0f0f1a', padding: 12, borderRadius: 6,
                fontSize: 11, overflow: 'auto', maxHeight: 200,
                color: '#9ca3af', marginTop: 8,
              }}>
                {errorInfo.componentStack}
              </pre>
            </details>
          )}
        </div>
      )
    }

    return this.props.children
  }
}
