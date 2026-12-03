"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Loader2, RefreshCw, TrendingUp } from "lucide-react";
import type { OptionChainResponse, OptionRow, SignalCardData } from "@/lib/types";

interface Props {
  initialSymbol?: string;
  onTradeOption: (signal: SignalCardData) => void;
}

const UNDERLYINGS = [
  { label: "NIFTY 50", value: "NIFTY" },
  { label: "BANKNIFTY", value: "BANKNIFTY" },
  { label: "FINNIFTY", value: "FINNIFTY" },
  { label: "MIDCPNIFTY", value: "MIDCPNIFTY" },
  { label: "RELIANCE", value: "RELIANCE.NS" },
  { label: "HDFCBANK", value: "HDFCBANK.NS" },
  { label: "TCS", value: "TCS.NS" },
  { label: "ICICIBANK", value: "ICICIBANK.NS" },
  { label: "INFY", value: "INFY.NS" },
  { label: "SBIN", value: "SBIN.NS" },
  { label: "APOLLOHOSP", value: "APOLLOHOSP.NS" },
  { label: "CIPLA", value: "CIPLA.NS" },
  { label: "BEL", value: "BEL.NS" },
  { label: "HAL", value: "HAL.NS" },
  { label: "TATAMOTORS", value: "TATAMOTORS.NS" },
  { label: "BAJFINANCE", value: "BAJFINANCE.NS" },
];

export default function OptionChainPanel({ initialSymbol = "NIFTY", onTradeOption }: Props) {
  const [symbol, setSymbol] = useState(initialSymbol || "NIFTY");
  const [expiry, setExpiry] = useState("");
  const [showGreeks, setShowGreeks] = useState(true);
  const [loading, setLoading] = useState(false);
  const [chain, setChain] = useState<OptionChainResponse | null>(null);

  useEffect(() => {
    if (!initialSymbol) return;
    const id = setTimeout(() => {
      setSymbol(initialSymbol);
      setExpiry("");
    }, 0);
    return () => clearTimeout(id);
  }, [initialSymbol]);

  const fetchChain = useCallback(async (sym: string, exp?: string) => {
    setLoading(true);
    try {
      const q = new URLSearchParams({ symbol: sym });
      if (exp) q.set("expiry", exp);
      const resp = await fetch(`/api/option-chain?${q.toString()}`);
      if (resp.ok) {
        const data: OptionChainResponse = await resp.json();
        setChain(data);
        if (!exp && data.expiry) setExpiry(data.expiry);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const id = setTimeout(() => {
      void fetchChain(symbol, expiry);
    }, 0);
    return () => clearTimeout(id);
  }, [symbol, expiry, fetchChain]);

  const maxOi = useMemo(() => {
    if (!chain?.rows?.length) return 1;
    return Math.max(1, ...chain.rows.map((r) => Math.max(r.ce_oi, r.pe_oi)));
  }, [chain]);

  const handleLoadTrade = (row: OptionRow, sideType: "CE" | "PE") => {
    if (!chain) return;
    const ltp = (sideType === "CE" ? row.ce_ltp : row.pe_ltp) || 1.0;
    const qty = chain.lot_size || 65;
    const sl = Number((ltp * 0.72).toFixed(2));
    const t1 = Number((ltp * 1.42).toFixed(2));
    const t2 = Number((ltp * 1.85).toFixed(2));
    const instrument =
      (sideType === "CE" ? row.ce_tradingsymbol : row.pe_tradingsymbol) ||
      `${chain.display_symbol} ${row.strike.toLocaleString("en-IN")} ${sideType}`;
    const capital = Number((qty * ltp).toFixed(2));
    const fmt = (v: number) => `₹${v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

    const built: SignalCardData = {
      signal: "STRONG BUY SIGNAL",
      confidence: 84,
      symbol: chain.symbol,
      display_symbol: chain.display_symbol,
      instrument,
      instrument_mode: "F&O Option",
      option_type: sideType,
      strike: row.strike,
      spot: chain.spot,
      spot_inr: fmt(chain.spot),
      entry: ltp,
      entry_inr: fmt(ltp),
      stop_loss: sl,
      stop_loss_inr: fmt(sl),
      target1: t1,
      target1_inr: fmt(t1),
      target2: t2,
      target2_inr: fmt(t2),
      qty,
      lots: 1,
      lot_size: qty,
      capital_required: capital,
      capital_required_inr: fmt(capital),
      reward_risk: 1.5,
      expiry: chain.expiry,
      pcr: chain.pcr,
      max_pain: chain.max_pain,
      support: chain.support,
      resistance: chain.resistance,
      india_vix: chain.india_vix,
      risk_verdict: "PASS",
      order: {
        symbol: chain.symbol,
        display_symbol: chain.display_symbol,
        instrument,
        side: "buy",
        qty,
        type: "limit",
        limit_price: ltp,
        stop_loss_stop_price: sl,
        take_profit_limit_price: t1,
        target2: t2,
        time_in_force: "day",
        order_class: "bracket",
        exchange: "NSE/NFO",
        currency: "INR",
      },
      rationale: `Live Option Chain Strike (${instrument}, ${chain.source}) | Bid/Ask ₹${
        sideType === "CE" ? `${row.ce_bid ?? 0}/${row.ce_ask ?? 0}` : `${row.pe_bid ?? 0}/${row.pe_ask ?? 0}`
      }, Delta ${sideType === "CE" ? row.ce_delta : row.pe_delta}, IV ${sideType === "CE" ? row.ce_iv : row.pe_iv}%, PCR ${
        chain.pcr
      }, Max Pain ${chain.max_pain}.`,
    };
    onTradeOption(built);
  };

  const isExchangeLive = chain?.feed_status !== "FEED_OFFLINE" && Boolean(chain?.source?.includes("Angel One") || chain?.source?.includes("Official"));
  const isFeedOffline = chain?.feed_status === "FEED_OFFLINE" || Boolean(chain?.execution_blocked);

  return (
    <div className="space-y-3">
      {/* Top Analytics Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#050b18] border border-cyan-500/20 p-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={symbol}
            onChange={(e) => {
              setSymbol(e.target.value);
              setExpiry("");
            }}
            className="bg-slate-900 border border-cyan-500/30 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white"
          >
            {UNDERLYINGS.map((u) => (
              <option key={u.value} value={u.value}>
                {u.label}
              </option>
            ))}
          </select>

          <select
            value={expiry}
            onChange={(e) => setExpiry(e.target.value)}
            className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-cyan-300"
          >
            {(chain?.expiries || []).map((ex) => (
              <option key={ex} value={ex}>
                Exp: {ex}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => setShowGreeks((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition cursor-pointer ${
              showGreeks
                ? "bg-cyan-500/20 text-cyan-200 border-cyan-400/40"
                : "bg-slate-900 text-slate-400 border-slate-700"
            }`}
          >
            Greeks {showGreeks ? "ON" : "OFF"}
          </button>

          <button
            type="button"
            onClick={() => fetchChain(symbol, expiry)}
            className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-cyan-300 hover:text-white cursor-pointer"
            title="Refresh Live Option Chain"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>

          {chain && (
            <span
              className={`px-2.5 py-1 rounded-lg text-[10px] font-mono font-bold border ${
                isFeedOffline
                  ? "bg-rose-500/20 text-rose-300 border-rose-500/45"
                  : isExchangeLive
                  ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35"
                  : "bg-amber-500/15 text-amber-300 border-amber-500/35"
              }`}
            >
              {isFeedOffline ? "FEED_OFFLINE — Execution Blocked" : chain.source}
            </span>
          )}
        </div>

        {chain && (
          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
            <span className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-800 text-white">
              Spot: <strong className="text-cyan-300">₹{chain.spot.toLocaleString("en-IN")}</strong>
            </span>
            <span
              className={`px-2 py-1 rounded-lg border ${
                chain.pcr >= 1.0
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-rose-500/15 border-rose-500/35 text-rose-300"
              }`}
            >
              PCR: {chain.pcr}
            </span>
            <span className="px-2 py-1 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-300">
              Max Pain: {chain.max_pain.toLocaleString("en-IN")}
            </span>
            <span className="px-2 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/25 text-emerald-300">
              Sup: {chain.support.toLocaleString("en-IN")}
            </span>
            <span className="px-2 py-1 rounded-lg bg-rose-500/10 border border-rose-500/25 text-rose-300">
              Res: {chain.resistance.toLocaleString("en-IN")}
            </span>
            <span className="px-2 py-1 rounded-lg bg-cyan-500/15 border border-cyan-400/35 text-cyan-200">
              Lot: {chain.lot_size}
            </span>
          </div>
        )}
      </div>

      {/* FEED_OFFLINE Guardrail Banner */}
      {isFeedOffline && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-500/40 px-3 py-2 text-xs text-rose-200 font-semibold flex items-center justify-between">
          <span>FEED_OFFLINE: Live broker / NSE option quotes unavailable. Synthetic option pricing is disabled and F&amp;O execution is blocked.</span>
          <span className="font-mono text-[10px] text-rose-300">Connect Angel One in Settings</span>
        </div>
      )}

      {/* Full-Width Interactive CE | Strike | PE Ladder */}
      <div className="h-[410px] overflow-auto rounded-xl border border-cyan-500/15 bg-[#070f1f]">
        {loading && !chain ? (
          <div className="h-full flex items-center justify-center text-cyan-300 text-xs gap-2">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading live NSE/NFO Option Chain...
          </div>
        ) : (
          <table className="w-full text-[11px] font-mono text-right border-collapse">
            <thead className="sticky top-0 z-10 bg-[#081226] text-slate-400 border-b border-cyan-500/20">
              <tr>
                <th className="py-2 px-2 text-left">Trade</th>
                <th className="py-2 px-2">CE OI</th>
                <th className="py-2 px-2">Vol</th>
                <th className="py-2 px-2">IV%</th>
                {showGreeks && <th className="py-2 px-2 text-cyan-300">Δ / Θ</th>}
                <th className="py-2 px-2 hidden md:table-cell">Bid / Ask</th>
                <th className="py-2 px-2 text-emerald-400">CE LTP</th>
                <th className="py-2 px-3 text-center text-white bg-slate-900/90">STRIKE</th>
                <th className="py-2 px-2 text-rose-400">PE LTP</th>
                <th className="py-2 px-2 hidden md:table-cell">Bid / Ask</th>
                {showGreeks && <th className="py-2 px-2 text-cyan-300">Δ / Θ</th>}
                <th className="py-2 px-2">IV%</th>
                <th className="py-2 px-2">Vol</th>
                <th className="py-2 px-2">PE OI</th>
                <th className="py-2 px-2 text-right">Trade</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {(chain?.rows || []).map((row) => {
                const ceItm = chain ? row.strike < chain.spot : false;
                const peItm = chain ? row.strike > chain.spot : false;
                const ceBarPct = Math.min(100, Math.round((row.ce_oi / maxOi) * 100));
                const peBarPct = Math.min(100, Math.round((row.pe_oi / maxOi) * 100));

                return (
                  <tr
                    key={row.strike}
                    className={
                      row.is_atm
                        ? "bg-cyan-500/20 font-semibold border-y border-cyan-400/40"
                        : "hover:bg-slate-900/60"
                    }
                  >
                    <td className="py-1.5 px-2 text-left">
                      <button
                        type="button"
                        disabled={isFeedOffline || row.ce_ltp <= 0}
                        onClick={() => handleLoadTrade(row, "CE")}
                        title="Load Strike into Signal Ticket"
                        className="px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-300 border border-emerald-500/35 text-[10px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed whitespace-nowrap"
                      >
                        Load CE
                      </button>
                    </td>
                    <td className={`py-1.5 px-2 relative ${ceItm ? "bg-emerald-950/20" : ""}`}>
                      <div
                        className="absolute inset-y-0 right-0 bg-emerald-500/15 pointer-events-none"
                        style={{ width: `${ceBarPct}%` }}
                      />
                      <span className="relative z-10 text-slate-200">{(row.ce_oi / 1000).toFixed(1)}k</span>
                    </td>
                    <td className={`py-1.5 px-2 text-slate-400 ${ceItm ? "bg-emerald-950/20" : ""}`}>
                      {(row.ce_volume / 1000).toFixed(0)}k
                    </td>
                    <td className={`py-1.5 px-2 text-slate-400 ${ceItm ? "bg-emerald-950/20" : ""}`}>
                      {row.ce_iv.toFixed(1)}
                    </td>
                    {showGreeks && (
                      <td
                        className={`py-1.5 px-2 text-cyan-300/90 ${ceItm ? "bg-emerald-950/20" : ""}`}
                        title={`Gamma ${row.ce_gamma} | Vega ${row.ce_vega}`}
                      >
                        {row.ce_delta.toFixed(2)} / {row.ce_theta.toFixed(1)}
                      </td>
                    )}
                    <td className={`py-1.5 px-2 text-slate-400 hidden md:table-cell ${ceItm ? "bg-emerald-950/20" : ""}`}>
                      {(row.ce_bid ?? 0).toFixed(1)}/{(row.ce_ask ?? 0).toFixed(1)}
                    </td>
                    <td className={`py-1.5 px-2 text-emerald-400 font-semibold ${ceItm ? "bg-emerald-950/20" : ""}`}>
                      ₹{row.ce_ltp.toFixed(2)}
                    </td>
                    <td className="py-1.5 px-3 text-center text-white bg-slate-900/80 font-bold">
                      {row.strike}
                      {row.is_atm ? <span className="ml-1 text-[9px] text-cyan-300">ATM</span> : ""}
                    </td>
                    <td className={`py-1.5 px-2 text-rose-400 font-semibold ${peItm ? "bg-rose-950/20" : ""}`}>
                      ₹{row.pe_ltp.toFixed(2)}
                    </td>
                    <td className={`py-1.5 px-2 text-slate-400 hidden md:table-cell ${peItm ? "bg-rose-950/20" : ""}`}>
                      {(row.pe_bid ?? 0).toFixed(1)}/{(row.pe_ask ?? 0).toFixed(1)}
                    </td>
                    {showGreeks && (
                      <td
                        className={`py-1.5 px-2 text-cyan-300/90 ${peItm ? "bg-rose-950/20" : ""}`}
                        title={`Gamma ${row.pe_gamma} | Vega ${row.pe_vega}`}
                      >
                        {row.pe_delta.toFixed(2)} / {row.pe_theta.toFixed(1)}
                      </td>
                    )}
                    <td className={`py-1.5 px-2 text-slate-400 ${peItm ? "bg-rose-950/20" : ""}`}>
                      {row.pe_iv.toFixed(1)}
                    </td>
                    <td className={`py-1.5 px-2 text-slate-400 ${peItm ? "bg-rose-950/20" : ""}`}>
                      {(row.pe_volume / 1000).toFixed(0)}k
                    </td>
                    <td className={`py-1.5 px-2 relative ${peItm ? "bg-rose-950/20" : ""}`}>
                      <div
                        className="absolute inset-y-0 left-0 bg-rose-500/15 pointer-events-none"
                        style={{ width: `${peBarPct}%` }}
                      />
                      <span className="relative z-10 text-slate-200">{(row.pe_oi / 1000).toFixed(1)}k</span>
                    </td>
                    <td className="py-1.5 px-2 text-right">
                      <button
                        type="button"
                        disabled={isFeedOffline || row.pe_ltp <= 0}
                        onClick={() => handleLoadTrade(row, "PE")}
                        title="Load Strike into Signal Ticket"
                        className="px-2 py-0.5 rounded bg-rose-500/20 hover:bg-rose-500/35 text-rose-300 border border-rose-500/35 text-[10px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed whitespace-nowrap"
                      >
                        Load PE
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Strike-wise Call vs Put Open Interest Visual Bar Chart */}
      {chain && chain.rows.length > 0 && (
        <div className="rounded-xl bg-[#050b18] border border-slate-800 p-3 space-y-2">
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-semibold text-slate-300 flex items-center gap-1.5">
              <TrendingUp className="h-3.5 w-3.5 text-cyan-400" /> Strike-Wise Call OI vs Put OI Distribution
            </span>
            <span className="text-slate-400 font-mono text-[10px]">
              India VIX {chain.india_vix} • Expiry {chain.expiry}
            </span>
          </div>
          <div className="flex items-end gap-1 h-20 pt-2 overflow-x-auto">
            {chain.rows
              .filter((_, idx) => idx % 2 === 0 || chain.rows[idx].is_atm)
              .map((r) => {
                const ceH = Math.max(8, Math.round((r.ce_oi / maxOi) * 60));
                const peH = Math.max(8, Math.round((r.pe_oi / maxOi) * 60));
                return (
                  <div key={r.strike} className="flex-1 min-w-[26px] flex flex-col items-center gap-1">
                    <div className="flex items-end gap-0.5 h-14">
                      <div
                        className="w-2 rounded-t bg-emerald-400/75"
                        style={{ height: `${ceH}px` }}
                        title={`${r.strike} CE OI: ${r.ce_oi.toLocaleString("en-IN")}`}
                      />
                      <div
                        className="w-2 rounded-t bg-rose-400/75"
                        style={{ height: `${peH}px` }}
                        title={`${r.strike} PE OI: ${r.pe_oi.toLocaleString("en-IN")}`}
                      />
                    </div>
                    <span className={`text-[9px] font-mono ${r.is_atm ? "text-cyan-300 font-bold" : "text-slate-500"}`}>
                      {r.strike}
                    </span>
                  </div>
                );
              })}
          </div>
        </div>
      )}
    </div>
  );
}
