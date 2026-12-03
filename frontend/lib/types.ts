export interface MarketStatus {
  now_ist: string;
  clock_ist: string;
  date: string;
  weekday: string;
  open: boolean;
  reason: string;
  opens?: string;
  closes?: string;
  next_open?: string;
}

export interface IndexQuote {
  name: string;
  symbol: string;
  display_symbol: string;
  price: number | null;
  price_inr?: string;
  prev_close?: number;
  change: number;
  change_pct: number;
  time_ist?: string;
  error?: string;
}

export interface CandlePoint {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema9: number | null;
  ema21: number | null;
}

export interface CandlesResponse {
  symbol: string;
  display_symbol: string;
  interval: string;
  spot: number;
  prev_close: number;
  change: number;
  change_pct: number;
  candles: CandlePoint[];
}

export interface OptionRow {
  strike: number;
  is_atm: boolean;
  ce_oi: number;
  ce_oi_chg: number;
  ce_volume: number;
  ce_iv: number;
  ce_ltp: number;
  ce_chg: number;
  ce_bid?: number;
  ce_ask?: number;
  ce_delta: number;
  ce_gamma: number;
  ce_theta: number;
  ce_vega: number;
  ce_tradingsymbol?: string;
  pe_ltp: number;
  pe_chg: number;
  pe_bid?: number;
  pe_ask?: number;
  pe_iv: number;
  pe_volume: number;
  pe_oi_chg: number;
  pe_oi: number;
  pe_delta: number;
  pe_gamma: number;
  pe_theta: number;
  pe_vega: number;
  pe_tradingsymbol?: string;
}

export interface OptionChainResponse {
  symbol: string;
  display_symbol: string;
  spot: number;
  spot_inr?: string;
  change_pct?: number;
  atm_strike: number;
  lot_size: number;
  strike_step: number;
  expiries: string[];
  expiry: string;
  india_vix: number;
  pcr: number;
  max_pain: number;
  resistance: number;
  support: number;
  total_ce_oi: number;
  total_pe_oi: number;
  rows: OptionRow[];
  feed_status?: string;
  execution_blocked?: boolean;
  source: string;
  as_of_ist?: string;
}

export interface HeatmapItem {
  symbol: string;
  display_symbol: string;
  name: string;
  sector: string;
  price: number;
  price_inr: string;
  change_pct: number;
}

export interface AgentResult {
  id: number;
  key: string;
  name: string;
  module: string;
  status: "Completed" | "Active" | "Ready" | "Failed";
  latency: string;
  confidence?: number;
  vote?: string;
  accuracy_pct?: number;
  skill_level?: string;
  reasoning?: string[];
  metrics?: Record<string, unknown>;
  summary: string;
  data: Record<string, unknown>;
}

export interface HandoffLog {
  timestamp_ist: string;
  agent: string;
  status: string;
  latency: string;
  confidence: number;
  message: string;
}

export interface AutoPilotStatus {
  enabled: boolean;
  interval_minutes: number;
  prompt: string;
  trading_mode: string;
  last_run_ist: string | null;
  run_count: number;
  logs: HandoffLog[];
  latest_result: {
    agents: AgentResult[];
    signal: SignalCardData;
    handoff_logs: HandoffLog[];
  } | null;
}

export interface ScannerTradeSetup {
  symbol: string;
  display_symbol: string;
  name: string;
  sector: string;
  direction: string;
  price: number;
  price_inr: string;
  change_pct: number;
  rsi: number;
  rel_vol: number;
  entry: number;
  entry_inr: string;
  stop_loss: number;
  stop_loss_inr: string;
  target1: number;
  target1_inr: string;
  target2: number;
  target2_inr: string;
  reward_risk: number;
  rank?: number;
  setup_pattern?: string;
  conviction?: number;
  setups: string[];
  score: number;
}

export interface MoneycontrolHeadline {
  id: string;
  source: string;
  ticker: string;
  display_symbol: string;
  title: string;
  link: string;
  tags: string[];
  time_ist: string;
}

export interface TradeQueueItem {
  id: string;
  timestamp_ist: string;
  symbol: string;
  display_symbol: string;
  instrument: string;
  instrument_mode: string;
  direction: string;
  conviction: number;
  risk_verdict: string;
  entry_inr: string;
  stop_loss_inr: string;
  target1_inr: string;
  qty: number;
  status: string;
  action_badge?: string;
  setup_pattern?: string;
  order_id?: string | null;
  signal: SignalCardData;
}

export interface CeoStatus {
  running: boolean;
  mode_label: string;
  is_live_market: boolean;
  schedule_window?: string;
  can_auto_execute?: boolean;
  kill_switch_active?: boolean;
  consecutive_losses_today?: number;
  current_symbol: string;
  current_display: string;
  ceo_conviction: number;
  conviction_threshold: number;
  trade_approved: boolean;
  executive_thesis: string;
  conflict_resolution: string;
  pre_market_watchlist: ScannerTradeSetup[];
  trade_queue?: TradeQueueItem[];
  signal_feed?: TradeQueueItem[];
  moneycontrol_headlines: MoneycontrolHeadline[];
  last_cycle_ist: string | null;
  cycle_count: number;
  agent_weights: Record<string, { accuracy_pct: number; weight: number; skill_level: string; total_votes: number }>;
  cycle_logs: HandoffLog[];
  latest_pipeline: {
    agents: AgentResult[];
    signal: SignalCardData;
    handoff_logs: HandoffLog[];
  } | null;
}

export interface BrokerStatus {
  active_broker: string;
  display_name: string;
  connected: boolean;
  connection_message: string;
  profile_name?: string;
  enable_live_broker_orders: boolean;
  margin: {
    available_margin?: number;
    available_margin_inr?: string;
    utilized_margin_inr?: string;
  };
  positions: Record<string, unknown>[];
  configured: {
    dhan: { has_credentials: boolean; client_id: string; token_masked: string };
    kite: { has_credentials: boolean; api_key_masked: string; token_masked: string };
    angelone: { has_credentials: boolean; client_id: string; api_key_masked: string; token_masked: string };
  };
}

export interface SignalCardData {
  signal: string;
  confidence: number;
  symbol: string;
  display_symbol: string;
  instrument: string;
  instrument_mode?: string;
  option_type: string;
  strike: number;
  spot: number;
  spot_inr: string;
  entry: number;
  entry_inr: string;
  stop_loss: number;
  stop_loss_inr: string;
  target1: number;
  target1_inr: string;
  target2: number;
  target2_inr: string;
  qty: number;
  lots: number;
  lot_size: number;
  risk_per_trade_pct?: number;
  capital_required: number;
  capital_required_inr: string;
  reward_risk: number;
  expiry: string;
  pcr: number;
  max_pain?: number;
  support?: number;
  resistance?: number;
  india_vix?: number;
  feed_status?: string;
  risk_verdict: string;
  budget_verdict?: string;
  order: Record<string, unknown>;
  rationale: string;
}

export interface TradeRow {
  id: string;
  symbol?: string;
  time: string;
  date: string;
  instrument: string;
  type: string;
  qty: number;
  entry: number;
  current_ltp?: number;
  current_ltp_inr?: string;
  exit?: number;
  pnl: number;
  pnl_inr?: string;
  status: string;
}

export interface PerformanceResponse {
  win_rate_pct: number;
  realized_pnl?: number;
  realized_pnl_inr?: string;
  total_charges_slippage_inr?: string;
  slippage_pct?: number;
  consecutive_losses_today?: number;
  three_strike_locked?: boolean;
  unrealized_pnl?: number;
  unrealized_pnl_inr?: string;
  total_pnl: number;
  total_pnl_inr: string;
  max_drawdown_pct: number;
  total_trades?: number;
  open_count?: number;
  closed_count?: number;
  capital: number;
  capital_inr: string;
  cash_inr: string;
  equity_curve: { label: string; value: number }[];
  open_positions?: TradeRow[];
  recent_trades: TradeRow[];
  broker_connected?: boolean;
  broker_positions?: Record<string, unknown>[];
  broker_holdings?: Record<string, unknown>[];
}

export interface TraderConfig {
  budget: number;
  max_loss_per_trade_inr: number;
  max_daily_loss_inr: number;
  max_trades_per_day: number;
  no_entries_before: string;
  no_entries_after: string;
  flat_by: string;
  paper: boolean;
  live_broker_disabled: boolean;
}
