// Central TypeScript types for the trading bot frontend

export type UserRole = 'admin' | 'trader';
export type WalletType = 'real' | 'paper';
export type AutomationMode = 'auto' | 'semi_auto' | 'manual';
export type PositionSizingMethod = 'fixed' | 'kelly' | 'half_kelly';
export type KillScope = 'global' | 'instrument' | 'trade';
export type BrokerType = 'kite' | 'delta' | 'dhan' | 'auto';
export type DataSource = 'nse_live' | 'kite' | 'delta' | 'dhan';

export interface User {
  id: string;
  username: string;
  email: string;
  role: UserRole;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface Strategy {
  id: string;
  name: string;
  config: Record<string, unknown>;
  automation_mode: AutomationMode;
  wallet_type: WalletType;
  position_sizing_method: PositionSizingMethod;
  broker_type: BrokerType;
  is_active: boolean;
  user_id: string;
  portfolio_id: string | null;
}

export interface Wallet {
  id: string;
  name: string;
  wallet_type: WalletType;
  currency: string;
  balance: number;
  initial_balance: number;
  portfolio_id: string | null;
}

export interface Trade {
  id: string;
  strategy_id?: string;
  instrument: string;
  direction: 'long' | 'short';
  entry_price: number;
  exit_price: number | null;
  stop_loss: number;
  target: number;
  quantity: number;
  pnl: number | null;
  status: string;
  wallet_type: string;
  broker_name: string | null;
  slippage: number | null;
  created_at: string;
  closed_at: string | null;
}

export interface Signal {
  id: string;
  strategy_id: string;
  instrument: string;
  direction: 'long' | 'short';
  entry: number;
  stop_loss: number;
  target: number;
  rr_ratio: number;
  confidence_score: number | null;
  valid_until: string;
  guiding_factors: string[] | null;
  status: 'pending' | 'executed' | 'rejected' | 'expired' | 'blocked';
  block_reason: string | null;
  created_at: string;
}

export interface Greeks {
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  rho: number;
  iv: number;
  intrinsic_value: number;
  time_value: number;
}

export interface KillRequest {
  scope: KillScope;
  instrument?: string;
  trade_id?: string;
}

export interface KillResponse {
  scope: KillScope;
  positions_closed: number;
  orders_cancelled: number;
  timestamp: string;
  instrument: string | null;
  trade_id: string | null;
}

export interface WSMessage {
  channel: string;
  data: string;
}

export interface DataSourceStatus {
  name: string;
  enabled: boolean;
  connected: boolean;
  last_fetch: string | null;
  error: string | null;
}

export interface DataSourcesResponse {
  sources: DataSourceStatus[];
  active_sources: string[];
}

export interface PriceData {
  instrument: string;
  source: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  last_price: number | null;
  timestamp: string | null;
}

export interface ErrorWithLogLink {
  message: string;
  logUrl?: string;
  correlationId?: string;
}

export interface Portfolio {
  id: string;
  user_id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  instruments: string[];
  created_at: string;
}

export interface StrategyPerformance {
  strategy_id: string;
  strategy_name: string;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  total_pnl: number;
  win_rate: number;
  daily_pnl: Array<{ date: string; pnl?: number; cumulative?: number; cumulative_pnl?: number }>;
}

export interface PortfolioPerformance {
  total_pnl: number;
  win_rate: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  max_drawdown: number;
  daily_pnl: Array<{ date: string; pnl: number; cumulative: number }>;
  strategy_performance: StrategyPerformance[];
}

export interface PortfolioDetail extends Portfolio {
  strategies: Strategy[];
  wallets: Wallet[];
  performance: PortfolioPerformance | null;
}
