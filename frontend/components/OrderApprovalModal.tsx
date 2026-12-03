"use client";

import React, { useState } from "react";
import { ShieldCheck, X, AlertCircle, CheckCircle2 } from "lucide-react";
import type { SignalCardData } from "@/lib/types";

interface Props {
  open: boolean;
  signal: SignalCardData | null;
  tradingMode: "paper" | "live";
  onClose: () => void;
  onOrderSuccess: (message: string) => void;
}

export default function OrderApprovalModal({
  open,
  signal,
  tradingMode,
  onClose,
  onOrderSuccess,
}: Props) {
  const [reply, setReply] = useState("yes");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open || !signal) return null;

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const resp = await fetch("/api/orders/place", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order: signal.order,
          approval_reply: reply,
          trading_mode: tradingMode,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setError(data.detail || "Order rejected by Risk/Ticket Gate");
      } else {
        onOrderSuccess(data.message || "Paper order approved & logged.");
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Network error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="neon-card-glow w-full max-w-md rounded-2xl overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-cyan-500/20 bg-slate-950/75">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-cyan-400" />
            <h3 className="text-base font-semibold text-white">Order Approval Gate</h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            aria-label="Close approval modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleConfirm} className="p-5 space-y-4">
          <div className="rounded-xl bg-cyan-950/35 border border-cyan-500/25 p-3 text-xs text-cyan-200">
            <span className="font-semibold">Safety Lock Active:</span>{" "}
            {tradingMode === "paper"
              ? "Paper Trading mode — simulated NSE bracket ticket only."
              : "Live Approval-Gated mode — live broker API execution remains disabled for safety."}
          </div>

          <div className="grid grid-cols-2 gap-2.5 text-xs bg-slate-900/70 p-3.5 rounded-xl border border-slate-800">
            <div>
              <span className="text-slate-400 block">Instrument</span>
              <span className="font-semibold text-white">{signal.instrument}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Side / Qty</span>
              <span className="font-semibold text-emerald-400">
                BUY {signal.qty} ({signal.lots} lot)
              </span>
            </div>
            <div>
              <span className="text-slate-400 block">Entry Price</span>
              <span className="font-mono text-white">{signal.entry_inr}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Stop Loss</span>
              <span className="font-mono text-rose-400">{signal.stop_loss_inr}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Target 1</span>
              <span className="font-mono text-emerald-400">{signal.target1_inr}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Capital Required</span>
              <span className="font-mono text-cyan-300">{signal.capital_required_inr}</span>
            </div>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1.5">
              Type <span className="font-mono text-cyan-300 font-semibold">yes</span> to authorize{" "}
              <span className="text-slate-400">(ticket.py explicit gate)</span>
            </label>
            <input
              type="text"
              value={reply}
              onChange={(e) => setReply(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-[#050b18] border border-cyan-500/30 text-sm text-white focus:outline-none focus:border-cyan-400"
              placeholder='Type "yes" to confirm'
            />
          </div>

          {error && (
            <div className="flex items-start gap-2 text-xs text-rose-300 bg-rose-950/40 border border-rose-500/30 rounded-xl p-3">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2.5 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="neon-btn px-4 py-2 rounded-xl text-xs font-semibold text-white flex items-center gap-1.5 disabled:opacity-50 transition"
            >
              <CheckCircle2 className="h-4 w-4" />
              {submitting ? "Validating..." : "Confirm & Log Paper Order"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
