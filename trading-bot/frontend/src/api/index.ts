import api from './client'
import type { TokenResponse, User, Strategy, Wallet, KillRequest, KillResponse, DataSourcesResponse, PriceData, Portfolio, PortfolioDetail, PortfolioPerformance } from '@/types'

export const authApi = {
  login: (username: string, password: string, totp_code?: string) =>
    api.post<TokenResponse>('/auth/login', { username, password, totp_code }),
  setupTotp: () => api.post<{ secret: string; uri: string }>('/auth/totp/setup'),
}

export const usersApi = {
  me: () => api.get<User>('/users/me'),
  list: () => api.get<User[]>('/users/'),
  create: (data: { username: string; email: string; password: string; role: string }) =>
    api.post<User>('/users/', data),
  deactivate: (id: string) => api.delete(`/users/${id}`),
  delete: (id: string) => api.delete(`/users/${id}/hard`),
}

export const strategiesApi = {
  list: () => api.get<Strategy[]>('/strategies/'),
  get: (id: string) => api.get<Strategy>(`/strategies/${id}`),
  create: (data: Omit<Strategy, 'id' | 'user_id' | 'is_active'>) =>
    api.post<Strategy>('/strategies/', data),
  update: (id: string, data: Partial<Omit<Strategy, 'id' | 'user_id'>>) =>
    api.patch<Strategy>(`/strategies/${id}`, data),
  toggle: (id: string, is_active: boolean) =>
    api.patch<Strategy>(`/strategies/${id}/toggle`, { is_active }),
  backtest: (id: string, data: {
    strategy_type: string;
    strategy_params: Record<string, unknown>;
    history: Array<{ open: number; high: number; low: number; close: number; volume: number }>;
    period?: string;
    interval?: string;
    initial_cash?: number;
    commission_pct?: number;
    risk_free_rate?: number;
    backtest_engine?: string;
  }) => api.post<any>(`/strategies/${id}/backtest`, data),
  delete: (id: string) => api.delete(`/strategies/${id}`),
}

export const walletsApi = {
  list: () => api.get<Wallet[]>('/wallets/'),
  get: (id: string) => api.get<Wallet>(`/wallets/${id}`),
  create: (data: { name?: string; wallet_type: 'paper' | 'real'; currency?: string; initial_balance?: number }) =>
    api.post<Wallet>('/wallets/', data),
  update: (id: string, data: { name?: string; balance?: number; initial_balance?: number }) =>
    api.patch<Wallet>(`/wallets/${id}`, data),
  delete: (id: string) => api.delete(`/wallets/${id}`),
}

export const killApi = {
  execute: (data: KillRequest) => api.post<KillResponse>('/kill/', data),
}

export const dataSourcesApi = {
  getSources: () => api.get<DataSourcesResponse>('/data/sources'),
  getHealth: () => api.get('/data/sources/health'),
  updateActiveSources: (activeSources: string[]) =>
    api.put<DataSourcesResponse>('/data/sources/active', { active_sources: activeSources }),
  getPrice: (instrument: string, source: string = 'auto') =>
    api.get<PriceData>(`/data/price/${instrument}`, { params: { source } }),
  getHistory: (instrument: string, period: string = '1mo', interval: string = '1d') =>
    api.get(`/data/history/${instrument}`, { params: { period, interval } }),
  comparePrices: (instrument: string) =>
    api.get(`/data/price/${instrument}/compare`),
  getOptionsChain: (underlying: string, expiry?: string) =>
    api.get(`/data/options-chain/${underlying}`, { params: expiry ? { expiry } : undefined }),
  getOptionsExpiries: (underlying: string) =>
    api.get(`/data/options-chain/${underlying}/expiries`),
  getMarketTicker: () => api.get('/data/market-ticker'),
  getSourceHealth: () => api.get('/data/source-health'),
  getInstruments: () => api.get('/data/instruments'),
  getLogs: (params?: { instrument?: string; source?: string; limit?: number }) =>
    api.get('/data/logs', { params }),
  getCryptoDashboard: () => api.get('/data/crypto/dashboard'),
}

export const screenerApi = {
  scan: (params?: { filters?: string; type?: string; max_results?: number }) =>
    api.get('/screener/scan', { params }),
  getFilters: () => api.get('/screener/filters'),
}

export const portfoliosApi = {
  list: () => api.get<Portfolio[]>('/portfolios/'),
  get: (id: string) => api.get<PortfolioDetail>(`/portfolios/${id}`),
  create: (data: { name: string; description?: string; instruments?: string[] }) =>
    api.post<Portfolio>('/portfolios/', data),
  update: (id: string, data: { name?: string; description?: string; is_active?: boolean; instruments?: string[] }) =>
    api.patch<Portfolio>(`/portfolios/${id}`, data),
  delete: (id: string) => api.delete(`/portfolios/${id}`),
  assign: (id: string, data: { strategy_ids?: string[]; wallet_ids?: string[] }) =>
    api.post<Portfolio>(`/portfolios/${id}/assign`, data),
  unassign: (id: string, data: { strategy_ids?: string[]; wallet_ids?: string[] }) =>
    api.post<Portfolio>(`/portfolios/${id}/unassign`, data),
  performance: (id: string) => api.get<PortfolioPerformance>(`/portfolios/${id}/performance`),
}

export const instrumentsApi = {
  list: (params?: { type?: string; exchange?: string }) =>
    api.get('/instruments/', { params }),
  search: (q: string, params?: { type?: string; exchange?: string; limit?: number }) =>
    api.get('/instruments/search', { params: { q, ...params } }),
  getInfo: (symbol: string) =>
    api.get<{ symbol: string; name: string; exchange: string; type: string; has_options: boolean; lot_size: number }>(`/instruments/info/${symbol}`),
  liveSearch: (q: string, params?: { limit?: number }) =>
    api.get('/instruments/live-search', { params: { q, ...params } }),
  addCustom: (data: { symbol: string; name?: string; exchange?: string; instrument_type?: string }) =>
    api.post('/instruments/custom', data),
  listCustom: () =>
    api.get('/instruments/custom'),
  deleteCustom: (id: string) =>
    api.delete(`/instruments/custom/${id}`),
}

export const multiLegApi = {
  buildStrategy: (request: {
    underlying: string
    template: string
    expiry?: string
    atm_offset?: number
    wing_width?: number
    lot_size?: number
  }) => api.post('/options/multi-leg/build', request),

  getPayoffCurve: (request: {
    legs: Array<{ action: string; option_type: string; strike: number; premium: number; quantity?: number }>
    lot_size?: number
    spot: number
    spot_range_pct?: number
    days_to_expiry?: number
    iv?: number
  }) => api.post('/options/multi-leg/payoff', request),

  analyzePosition: (request: {
    legs: Array<{ action: string; option_type: string; strike: number; premium: number; quantity?: number }>
    underlying: string
    lot_size?: number
    spot?: number
  }) => api.post('/options/multi-leg/analyze', request),

  getChain: (underlying: string) =>
    api.get(`/options/multi-leg/chain`, { params: { underlying } }),
}

export const tradesApi = {
  listSignals: (params?: { strategy_id?: string; status?: string; limit?: number; offset?: number }) =>
    api.get('/trades/signals', { params }),
  approveSignal: (signalId: string, quantity?: number) =>
    api.patch(`/trades/signals/${signalId}/approve`, { quantity }),
  rejectSignal: (signalId: string, reason?: string) =>
    api.patch(`/trades/signals/${signalId}/reject`, { reason }),
}
