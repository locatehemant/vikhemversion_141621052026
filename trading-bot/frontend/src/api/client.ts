import axios from 'axios'

// Phase 9: JWT is now in HttpOnly cookie — no client-side token storage.
// These helpers remain for backward compat during migration but are no-ops.
export const getToken = () => getWsToken()  // Return ws_token (JS-readable JWT) for WS auth
export const setToken = (_t: string) => { /* no-op: cookie set by server */ }
export const clearToken = () => { /* no-op: cookie cleared by /auth/logout */ }

/** Read the ws_token cookie (JS-readable JWT for WebSocket authentication). */
function getWsToken(): string | null {
  const match = document.cookie.match(/(?:^|;\s*)ws_token=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

/** Read the CSRF token from the csrf_token cookie (readable by JS). */
function getCsrfToken(): string | null {
  const match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,  // Send cookies with every request
})

// Attach CSRF token header to state-changing requests
api.interceptors.request.use((config) => {
  const method = (config.method || '').toUpperCase()
  if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
    const csrf = getCsrfToken()
    if (csrf) {
      config.headers['X-CSRF-Token'] = csrf
    }
  }
  return config
})

// Redirect to login on 401; enhance errors with log links
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      window.location.href = '/login'
    }
    // Enhance error with log link and correlation ID for troubleshooting
    const correlationId = err.response?.headers?.['x-request-id']
    const detail = err.response?.data?.detail
    if (detail && typeof detail === 'string') {
      const logMatch = detail.match(/Logs:\s*(\/api\/data\/logs[^\s]*)/)
      if (logMatch) {
        err.logUrl = logMatch[1]
      }
    }
    if (correlationId) {
      err.correlationId = correlationId
    }
    return Promise.reject(err)
  }
)

export default api
