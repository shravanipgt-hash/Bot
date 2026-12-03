"use client";

import React, { useState } from "react";
import {
  Activity,
  Bot,
  CheckCircle2,
  FileText,
  HelpCircle,
  Link2,
  Play,
  Radar,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Sparkles,
  Terminal,
  Wallet,
} from "lucide-react";
import type {
  AgentResult,
  BrokerStatus,
  PerformanceResponse,
  ScannerTradeSetup,
  SignalCardData,
  TraderConfig,
} from "@/lib/types";
import EquityCurveChart from "./EquityCurveChart";

interface SidebarViewsProps {
  activeTab: string;
  agents: AgentResult[];
  signal: SignalCardData | null;
  performance: PerformanceResponse | null;
  config: TraderConfig | null;
  brokerStatus: BrokerStatus | null;
  scannerTrades: ScannerTradeSetup[];
  onSelectAgent: (a: AgentResult) => void;
  onRunSingleSkill: (key: string, symbol: string) => Promise<void>;
  onDeepAnalyseSymbol: (symbol: string) => Promise<void>;
  onSaveConfig: (next: Partial<TraderConfig>) => Promise<void>;
  onRefreshBroker: () => Promise<void>;
  onOpenOrderModal: () => void;
  chatNode: React.ReactNode;
}

export default function SidebarViews({
  activeTab,
  agents,
  signal,
  performance,
  config,
  brokerStatus,
  scannerTrades,
  onSelectAgent,
  onRunSingleSkill,
  onDeepAnalyseSymbol,
  onSaveConfig,
  onRefreshBroker,
  onOpenOrderModal,
  chatNode,
}: SidebarViewsProps) {
  const [skillSym, setSkillSym] = useState("^NSEI");
  const [runningKey, setRunningKey] = useState<string | null>(null);
  const [budget, setBudget] = useState(String(config?.budget ?? 500000));
  const [maxLoss, setMaxLoss] = useState(String(config?.max_loss_per_trade_inr ?? 5000));
  const [dailyLoss, setDailyLoss] = useState(String(config?.max_daily_loss_inr ?? 15000));
  const [flatBy, setFlatBy] = useState(config?.flat_by ?? "15:20");
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  // Broker Integration Hub state
  const [selectedBroker, setSelectedBroker] = useState<"paper" | "dhan" | "kite" | "angelone">(
    (brokerStatus?.active_broker as "paper" | "dhan" | "kite" | "angelone") || "paper"
  );
  const [angelAuthMode, setAngelAuthMode] = useState<"auto_login" | "jwt">("auto_login");
  const [clientId, setClientId] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [mpin, setMpin] = useState("");
  const [totp, setTotp] = useState("");
  const [brokerTesting, setBrokerTesting] = useState(false);
  const [brokerOk, setBrokerOk] = useState<boolean | null>(null);
  const [brokerMsg, setBrokerMsg] = useState<string | null>(null);
  const [ltpSym, setLtpSym] = useState("^NSEI");
  const [ltpResult, setLtpResult] = useState<string | null>(null);
  const [liveScanRows, setLiveScanRows] = useState<ScannerTradeSetup[]>(scannerTrades);
  const [scanningAll, setScanningAll] = useState(false);

  const handleRunFullScan = async () => {
    setScanningAll(true);
    try {
      const r = await fetch("/api/scanner/top?limit=250");
      if (r.ok) {
        const d = await r.json();
        setLiveScanRows(d.top_best_trades || d.top_scanned || []);
      }
    } finally {
      setScanningAll(false);
    }
  };

  if (activeTab === "Scanner") {
    const rows = liveScanRows.length ? liveScanRows : scannerTrades;
    return (
      <div className="neon-card-glow rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <Radar className="h-5 w-5 text-cyan-400" /> Full NSE F&amp;O + NIFTY 200 Multi-Stock Scanner
            </h2>
            <p className="text-xs text-slate-400">
              Parallel-scanned setups ranked by momentum, RelVol (&gt;1.5x), EMA 9/21, RSI &amp; Risk-Reward.
            </p>
          </div>
          <button
            onClick={handleRunFullScan}
            disabled={scanningAll}
            className="neon-btn px-4 py-2 rounded-xl text-xs font-semibold text-white flex items-center gap-2 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanningAll ? "animate-spin" : ""}`} />
            {scanningAll ? "Scanning NSE Universe..." : "Scan Full NSE Universe"}
          </button>
        </div>

        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#060d1c]">
          <table className="w-full text-xs text-left">
            <thead className="text-[11px] text-slate-400 border-b border-slate-800 bg-slate-900/70">
              <tr>
                <th className="py-2.5 px-3">Symbol</th>
                <th className="py-2.5 px-3">Setups</th>
                <th className="py-2.5 px-3 text-right">Spot (₹)</th>
                <th className="py-2.5 px-3 text-right">Chg %</th>
                <th className="py-2.5 px-3 text-right">RelVol</th>
                <th className="py-2.5 px-3 text-right">Entry</th>
                <th className="py-2.5 px-3 text-right">Stop Loss</th>
                <th className="py-2.5 px-3 text-right">Target 1</th>
                <th className="py-2.5 px-3 text-right">R:R</th>
                <th className="py-2.5 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-6 text-center text-slate-400">
                    Click &quot;Scan Full NSE Universe&quot; to load live Top Best Trade Setups.
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.symbol} className="hover:bg-slate-900/50">
                    <td className="py-2.5 px-3">
                      <div className="font-bold text-white">{r.display_symbol}</div>
                      <div className="text-[10px] text-slate-400">{r.sector} • Score {r.score}</div>
                    </td>
                    <td className="py-2.5 px-3">
                      <div className="flex flex-wrap gap-1">
                        {r.setups.slice(0, 2).map((s) => (
                          <span key={s} className="px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 text-[10px]">
                            {s}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-white">{r.price_inr}</td>
                    <td
                      className={`py-2.5 px-3 text-right font-mono font-semibold ${
                        r.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {r.change_pct >= 0 ? "+" : ""}
                      {r.change_pct}%
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-amber-300">{r.rel_vol}x</td>
                    <td className="py-2.5 px-3 text-right font-mono text-white">{r.entry_inr}</td>
                    <td className="py-2.5 px-3 text-right font-mono text-rose-400">{r.stop_loss_inr}</td>
                    <td className="py-2.5 px-3 text-right font-mono text-emerald-400">{r.target1_inr}</td>
                    <td className="py-2.5 px-3 text-right font-mono text-cyan-300">{r.reward_risk}</td>
                    <td className="py-2.5 px-3 text-right">
                      <button
                        onClick={() => void onDeepAnalyseSymbol(r.symbol)}
                        className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/35 text-cyan-200 text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                      >
                        <Sparkles className="h-3 w-3" /> 11-Agent Deep Dive
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const handleBrokerConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    setBrokerTesting(true);
    setBrokerMsg(null);
    setBrokerOk(null);
    try {
      const payload: Record<string, unknown> = {
        broker: selectedBroker,
        client_id: clientId.trim() || undefined,
        api_key: apiKey.trim() || undefined,
        set_active: true,
      };
      if (selectedBroker === "angelone") {
        payload.auth_mode = angelAuthMode;
        if (angelAuthMode === "auto_login") {
          payload.mpin = mpin.trim() || undefined;
          payload.totp = totp.replace(/\s+/g, "") || undefined;
        } else {
          payload.access_token = accessToken.trim() || undefined;
        }
      } else if (selectedBroker !== "paper") {
        payload.access_token = accessToken.trim() || undefined;
      }

      const resp = await fetch("/api/broker/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      setBrokerOk(Boolean(data.connection?.connected));
      setBrokerMsg(data.connection?.message || data.detail || "Broker updated.");
      await onRefreshBroker();
    } catch {
      setBrokerOk(false);
      setBrokerMsg("Failed to test broker connection — check network/backend logs.");
    } finally {
      setBrokerTesting(false);
    }
  };

  const handleFetchLtp = async () => {
    setLtpResult("Fetching...");
    try {
      const r = await fetch(`/api/broker/ltp?symbol=${encodeURIComponent(ltpSym)}&broker=${selectedBroker}`);
      const d = await r.json();
      const diag = d.broker_diagnostic ? ` | Diagnostic: ${d.broker_diagnostic}` : "";
      setLtpResult(`${d.display_symbol}: ${d.ltp_inr} (${d.source || d.broker})${diag}`);
    } catch {
      setLtpResult("LTP unavailable");
    }
  };

  if (activeTab === "Agent Control") {
    return (
      <div className="neon-card rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <Bot className="h-5 w-5 text-cyan-400" /> 11 Day Trader Skills — Agent Control
            </h2>
            <p className="text-xs text-slate-400">
              Trigger individual NSE/INR/IST Python skills or inspect their quantitative reasoning &amp; metrics.
            </p>
          </div>
          <select
            value={skillSym}
            onChange={(e) => setSkillSym(e.target.value)}
            className="bg-[#060d1c] border border-cyan-500/30 rounded-xl px-3 py-1.5 text-xs text-slate-200"
          >
            <option value="^NSEI">NIFTY 50 (^NSEI)</option>
            <option value="^NSEBANK">BANKNIFTY (^NSEBANK)</option>
            <option value="NIFTY_FIN_SERVICE.NS">FINNIFTY</option>
            <option value="RELIANCE.NS">RELIANCE.NS</option>
            <option value="HDFCBANK.NS">HDFCBANK.NS</option>
            <option value="TCS.NS">TCS.NS</option>
          </select>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {agents.map((ag) => (
            <div
              key={ag.key}
              className="rounded-xl bg-slate-900/70 border border-cyan-500/20 p-4 flex flex-col justify-between gap-3"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm text-white">{ag.name}</span>
                  <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300">
                    {ag.module}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-2 line-clamp-2">{ag.summary}</p>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-slate-800/80">
                <span className="text-[11px] text-emerald-400 font-mono">
                  {ag.status} • {ag.latency} • Acc {ag.accuracy_pct ?? 75}% ({ag.skill_level ?? "Pro"})
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => onSelectAgent(ag)}
                    className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
                  >
                    Inspect
                  </button>
                  <button
                    disabled={runningKey === ag.key}
                    onClick={async () => {
                      setRunningKey(ag.key);
                      await onRunSingleSkill(ag.key, skillSym);
                      setRunningKey(null);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/30 text-xs text-cyan-200 flex items-center gap-1"
                  >
                    <Play className="h-3 w-3" />
                    {runningKey === ag.key ? "Running..." : "Run"}
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (activeTab === "Signal Terminal") {
    return (
      <div className="neon-card-glow rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            <Terminal className="h-5 w-5 text-cyan-400" /> Signal Terminal (NSE Options / Spot)
          </h2>
          {signal && (
            <button
              onClick={onOpenOrderModal}
              className="neon-btn px-4 py-2 rounded-xl text-xs font-semibold text-white"
            >
              Place Order (with Approval)
            </button>
          )}
        </div>
        {signal ? (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            {[
              ["Signal", `${signal.signal} (${signal.confidence}%)`],
              ["Instrument", signal.instrument],
              ["Spot Price", signal.spot_inr],
              ["Entry Price", signal.entry_inr],
              ["Stop Loss", signal.stop_loss_inr],
              ["Target 1", signal.target1_inr],
              ["Target 2", signal.target2_inr],
              ["Lot Qty / Capital", `${signal.qty} qty (${signal.capital_required_inr})`],
            ].map(([lbl, val]) => (
              <div key={lbl} className="rounded-xl bg-slate-900/75 border border-slate-800 p-3">
                <div className="text-slate-400 text-[11px]">{lbl}</div>
                <div className="text-sm font-semibold text-white font-mono mt-1">{val}</div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-slate-400">Run analysis to generate a live NSE options signal.</p>
        )}
        {signal && (
          <div className="rounded-xl bg-slate-950/60 border border-cyan-500/20 p-4 text-xs text-slate-300">
            <span className="text-cyan-400 font-semibold">AI Rationale:</span> {signal.rationale}
          </div>
        )}
      </div>
    );
  }

  if (activeTab === "Performance Lab") {
    return (
      <div className="neon-card rounded-2xl p-6 space-y-5">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <Activity className="h-5 w-5 text-emerald-400" /> Performance Lab (Paper Ledger)
        </h2>
        {performance && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-4">
                <div className="text-xs text-slate-400">Total Capital</div>
                <div className="text-xl font-bold font-mono text-white mt-1">{performance.capital_inr}</div>
              </div>
              <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-4">
                <div className="text-xs text-slate-400">Win Rate</div>
                <div className="text-xl font-bold font-mono text-emerald-400 mt-1">{performance.win_rate_pct}%</div>
              </div>
              <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-4">
                <div className="text-xs text-slate-400">Net Realized P&amp;L</div>
                <div className="text-xl font-bold font-mono text-emerald-400 mt-1">{performance.total_pnl_inr}</div>
              </div>
              <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-4">
                <div className="text-xs text-slate-400">Max Drawdown</div>
                <div className="text-xl font-bold font-mono text-amber-400 mt-1">{performance.max_drawdown_pct}%</div>
              </div>
            </div>
            <div className="rounded-xl bg-[#060c19] border border-slate-800 p-4">
              <EquityCurveChart points={performance.equity_curve} />
            </div>
          </>
        )}
      </div>
    );
  }

  if (activeTab === "AI Chat") {
    return <div className="max-w-4xl mx-auto">{chatNode}</div>;
  }

  if (activeTab === "Risk Manager" || activeTab === "Settings") {
    return (
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* Risk & INR Guardrails */}
        <div className="xl:col-span-5 neon-card rounded-2xl p-6 space-y-4">
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            {activeTab === "Risk Manager" ? (
              <ShieldAlert className="h-5 w-5 text-amber-400" />
            ) : (
              <Sliders className="h-5 w-5 text-cyan-400" />
            )}
            {activeTab} — INR &amp; IST Guardrails
          </h2>
          <p className="text-xs text-slate-400">
            Configured in ₹ INR and IST (09:15–15:30). Daily max-loss kill-switch blocks excess orders automatically.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-slate-300">Capital Budget (₹)</span>
              <input
                type="number"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-300">Max Loss / Trade (₹)</span>
              <input
                type="number"
                value={maxLoss}
                onChange={(e) => setMaxLoss(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-300">Daily Kill-Switch Cap (₹)</span>
              <input
                type="number"
                value={dailyLoss}
                onChange={(e) => setDailyLoss(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-300">Intraday Flat-By (IST)</span>
              <input
                type="text"
                value={flatBy}
                onChange={(e) => setFlatBy(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
              />
            </label>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={async () => {
                await onSaveConfig({
                  budget: Number(budget),
                  max_loss_per_trade_inr: Number(maxLoss),
                  max_daily_loss_inr: Number(dailyLoss),
                  flat_by: flatBy,
                });
                setSavedNotice("Saved risk & INR configuration.");
                setTimeout(() => setSavedNotice(null), 3000);
              }}
              className="neon-btn px-4 py-2 rounded-xl text-xs font-semibold text-white"
            >
              Save Guardrails
            </button>
            {savedNotice && (
              <span className="text-xs text-emerald-400 flex items-center gap-1">
                <CheckCircle2 className="h-3.5 w-3.5" /> {savedNotice}
              </span>
            )}
          </div>
        </div>

        {/* Indian Broker Integration Hub */}
        <div className="xl:col-span-7 neon-card-glow rounded-2xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                <Link2 className="h-5 w-5 text-cyan-400" /> Indian Broker Integration Hub
              </h2>
              <p className="text-xs text-slate-400">
                Connect DhanHQ (`dhanhq`), Zerodha Kite (`kiteconnect`), or Angel One (`smartapi-python`). Stored safely in `.env`.
              </p>
            </div>
            <button
              onClick={onRefreshBroker}
              className="p-2 rounded-xl bg-slate-900 border border-cyan-500/25 text-cyan-300 hover:text-white"
              title="Refresh broker telemetry"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>

          {/* Broker Selector */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            {[
              { id: "paper", label: "Paper NSE" },
              { id: "dhan", label: "DhanHQ" },
              { id: "kite", label: "Zerodha Kite" },
              { id: "angelone", label: "Angel One" },
            ].map((b) => (
              <button
                key={b.id}
                type="button"
                onClick={() => setSelectedBroker(b.id as "paper" | "dhan" | "kite" | "angelone")}
                className={`py-2 px-3 rounded-xl font-semibold border transition ${
                  selectedBroker === b.id
                    ? "bg-cyan-500/20 text-cyan-200 border-cyan-400/50"
                    : "bg-slate-900/70 text-slate-400 border-slate-800 hover:text-white"
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>

          {/* Live Margin & Safety Status */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
              <span className="text-slate-400 block text-[11px]">Active Adapter</span>
              <span className="font-semibold text-white">{brokerStatus?.display_name || "NSE Paper Simulator"}</span>
            </div>
            <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
              <span className="text-slate-400 block text-[11px] flex items-center gap-1">
                <Wallet className="h-3 w-3 text-emerald-400" /> Available Margin
              </span>
              <span className="font-mono font-bold text-emerald-400">
                {brokerStatus?.margin?.available_margin_inr || "₹5,00,000.00"}
              </span>
            </div>
            <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
              <span className="text-slate-400 block text-[11px]">Live Order Gate (.env)</span>
              <span className="font-mono font-semibold text-amber-300">
                {brokerStatus?.enable_live_broker_orders ? "UNLOCKED" : "DISABLED (SAFE)"}
              </span>
            </div>
          </div>

          <form onSubmit={handleBrokerConnect} className="space-y-3 text-xs">
            {selectedBroker === "angelone" && (
              <div className="flex items-center gap-2 bg-[#050b18] p-1 rounded-xl border border-cyan-500/20 w-fit">
                <button
                  type="button"
                  onClick={() => setAngelAuthMode("auto_login")}
                  className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold transition cursor-pointer ${
                    angelAuthMode === "auto_login"
                      ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Direct Auto-Login (MPIN + TOTP)
                </button>
                <button
                  type="button"
                  onClick={() => setAngelAuthMode("jwt")}
                  className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold transition cursor-pointer ${
                    angelAuthMode === "jwt"
                      ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Direct JWT Token Mode
                </button>
              </div>
            )}

            {selectedBroker !== "paper" ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {(selectedBroker === "dhan" || selectedBroker === "angelone") && (
                  <label className="space-y-1">
                    <span className="text-slate-300">Client ID</span>
                    <input
                      type="text"
                      value={clientId}
                      onChange={(e) => setClientId(e.target.value)}
                      placeholder={selectedBroker === "angelone" ? "e.g. A123456" : "Enter Broker Client ID"}
                      className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
                    />
                  </label>
                )}
                {(selectedBroker === "kite" || selectedBroker === "angelone") && (
                  <label className="space-y-1">
                    <span className="text-slate-300">API Key (SmartAPI / Kite)</span>
                    <input
                      type="text"
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                      placeholder="Enter Broker API Key"
                      className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
                    />
                  </label>
                )}

                {selectedBroker === "angelone" && angelAuthMode === "auto_login" ? (
                  <>
                    <label className="space-y-1">
                      <span className="text-slate-300">MPIN (Angel One PIN)</span>
                      <input
                        type="password"
                        value={mpin}
                        onChange={(e) => setMpin(e.target.value)}
                        placeholder="4-digit MPIN"
                        className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="text-slate-300">6-Digit TOTP</span>
                      <input
                        type="text"
                        maxLength={8}
                        value={totp}
                        onChange={(e) => setTotp(e.target.value)}
                        placeholder="e.g. 123456"
                        className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
                      />
                    </label>
                  </>
                ) : (
                  <label className="space-y-1 sm:col-span-2">
                    <span className="text-slate-300">
                      Access Token / JWT {selectedBroker === "angelone" && "(Auto-strips whitespace & 'Bearer ')"}
                    </span>
                    <input
                      type="password"
                      value={accessToken}
                      onChange={(e) => setAccessToken(e.target.value)}
                      placeholder="Stored safely in backend/.env (never committed)"
                      className="w-full px-3 py-2 rounded-xl bg-[#050b18] border border-cyan-500/25 text-white font-mono"
                    />
                  </label>
                )}
              </div>
            ) : (
              <div className="rounded-xl bg-emerald-950/30 border border-emerald-500/25 p-3 text-emerald-200">
                NSE Paper Simulator is active — simulates fills against live NSE quotes with ₹5,00,000 paper margin.
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="submit"
                disabled={brokerTesting}
                className="neon-btn px-4 py-2 rounded-xl text-xs font-semibold text-white disabled:opacity-50"
              >
                {brokerTesting ? "Authenticating..." : `Connect & Activate ${selectedBroker.toUpperCase()}`}
              </button>

              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={ltpSym}
                  onChange={(e) => setLtpSym(e.target.value)}
                  placeholder="^NSEI / RELIANCE"
                  className="w-32 px-2.5 py-1.5 rounded-lg bg-[#050b18] border border-slate-700 text-xs font-mono text-white"
                />
                <button
                  type="button"
                  onClick={handleFetchLtp}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 text-xs"
                >
                  Test LTP
                </button>
              </div>
            </div>
            {brokerMsg && (
              <div
                className={`text-xs font-mono p-2.5 rounded-xl border ${
                  brokerOk === true
                    ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                    : brokerOk === false
                    ? "bg-rose-500/10 border-rose-500/35 text-rose-300"
                    : "bg-slate-900 border-cyan-500/25 text-cyan-300"
                }`}
              >
                {brokerMsg}
              </div>
            )}
            {ltpResult && <div className="text-xs text-emerald-300 font-mono">Broker LTP: {ltpResult}</div>}
          </form>
        </div>
      </div>
    );
  }

  if (activeTab === "Reports") {
    return (
      <div className="neon-card rounded-2xl p-6 space-y-4">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <FileText className="h-5 w-5 text-cyan-400" /> Execution &amp; Trade Reports
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-4">Order ID</th>
                <th className="py-2 pr-4">Date / Time</th>
                <th className="py-2 pr-4">Instrument</th>
                <th className="py-2 pr-4">Type</th>
                <th className="py-2 pr-4">Qty</th>
                <th className="py-2 pr-4">Entry</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 text-right">P&amp;L (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(performance?.recent_trades || []).map((t) => (
                <tr key={t.id} className="hover:bg-slate-900/50">
                  <td className="py-2.5 pr-4 font-mono text-cyan-300">{t.id}</td>
                  <td className="py-2.5 pr-4 text-slate-300">{t.date} {t.time}</td>
                  <td className="py-2.5 pr-4 font-medium text-white">{t.instrument}</td>
                  <td className="py-2.5 pr-4 text-emerald-400">{t.type}</td>
                  <td className="py-2.5 pr-4 font-mono">{t.qty}</td>
                  <td className="py-2.5 pr-4 font-mono">₹{t.entry.toFixed(2)}</td>
                  <td className="py-2.5 pr-4 text-slate-300">{t.status}</td>
                  <td className={`py-2.5 text-right font-mono font-semibold ${t.pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {t.pnl >= 0 ? "+" : ""}₹{t.pnl.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  return (
    <div className="neon-card rounded-2xl p-6 space-y-3 max-w-2xl text-xs text-slate-300 leading-relaxed">
      <h2 className="text-lg font-semibold text-white flex items-center gap-2">
        <HelpCircle className="h-5 w-5 text-cyan-400" /> PAAVAN ALGO — Help &amp; Architecture
      </h2>
      <p>
        PAAVAN ALGO runs 11 autonomous Python Day Trader agents sequentially for NSE/BSE equities and F&amp;O
        indices (`NIFTY 50`, `BANKNIFTY`, `FINNIFTY`) in `₹` INR and `IST` (`09:15–15:30 IST`).
      </p>
      <p>
        <strong className="text-cyan-300">Safety Policy:</strong> Paper Trading and `ENABLE_LIVE_BROKER_ORDERS=false`
        protect all capital by default. Every order ticket requires Risk Manager PASS + daily kill-switch clearance +
        explicit &quot;yes&quot; authorization.
      </p>
    </div>
  );
}
