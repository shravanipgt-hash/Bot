"use client";

import React, { useState } from "react";
import { X, Cpu, Clock, CheckCircle2, AlertTriangle, Code2, BrainCircuit, Gauge } from "lucide-react";
import type { AgentResult } from "@/lib/types";

interface Props {
  agent: AgentResult | null;
  onClose: () => void;
}

export default function AgentModal({ agent, onClose }: Props) {
  const [showRaw, setShowRaw] = useState(false);
  if (!agent) return null;

  const data = agent.data || {};
  const reasoning = agent.reasoning || (data.reasoning as string[] | undefined) || [];
  const metrics = agent.metrics || (data.metrics as Record<string, unknown> | undefined) || {};
  const confidence = agent.confidence ?? (data.confidence as number | undefined);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="neon-card-glow w-full max-w-2xl rounded-2xl overflow-hidden flex flex-col max-h-[88vh]">
        <div className="flex items-center justify-between px-5 py-4 border-b border-cyan-500/20 bg-slate-950/75">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-cyan-500/15 border border-cyan-400/35 flex items-center justify-center text-cyan-300">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white flex flex-wrap items-center gap-2">
                {agent.name}
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                  skills/{agent.module}
                </span>
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">{agent.summary}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/80 transition"
            aria-label="Close agent modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="px-5 py-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 bg-slate-900/40 text-xs">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5 text-emerald-400 font-medium">
              {agent.status === "Failed" ? (
                <AlertTriangle className="h-4 w-4 text-rose-400" />
              ) : (
                <CheckCircle2 className="h-4 w-4" />
              )}
              {agent.status}
            </span>
            <span className="flex items-center gap-1 text-slate-400">
              <Clock className="h-3.5 w-3.5 text-cyan-400" />
              Latency: <span className="text-slate-200 font-mono">{agent.latency}</span>
            </span>
            {confidence !== undefined && (
              <span className="flex items-center gap-1 text-cyan-300 font-mono font-semibold">
                <Gauge className="h-3.5 w-3.5" />
                Confidence: {confidence}%
              </span>
            )}
          </div>
          <button
            onClick={() => setShowRaw((v) => !v)}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800/90 hover:bg-slate-700 text-cyan-300 border border-cyan-500/20 transition"
          >
            <Code2 className="h-3.5 w-3.5" />
            {showRaw ? "Structured View" : "Raw JSON Output"}
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4 text-xs">
          {showRaw ? (
            <pre className="p-4 rounded-xl bg-[#040812] border border-slate-800 text-cyan-200 font-mono overflow-x-auto leading-relaxed">
              {JSON.stringify(data, null, 2)}
            </pre>
          ) : (
            <>
              {reasoning.length > 0 && (
                <div className="rounded-xl bg-cyan-950/25 border border-cyan-500/25 p-3.5 space-y-2">
                  <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-cyan-300 font-semibold">
                    <BrainCircuit className="h-3.5 w-3.5" /> Step-by-Step Quantitative Reasoning
                  </div>
                  <ul className="space-y-1.5 text-slate-200">
                    {reasoning.map((r, i) => (
                      <li key={i} className="flex items-start gap-2 leading-relaxed">
                        <span className="text-cyan-400 font-mono">{i + 1}.</span>
                        <span>{r}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {Object.keys(metrics).length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                    Quantitative Metrics
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {Object.entries(metrics).map(([k, v]) => (
                      <div key={k} className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5">
                        <span className="text-[10px] uppercase text-slate-400 block">{k.replace(/_/g, " ")}</span>
                        <span className="text-xs font-mono font-semibold text-white mt-0.5 block">
                          {v === null || v === undefined ? "—" : String(v)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-2.5">
                {Object.entries(data).map(([k, v]) => {
                  if (
                    v === null ||
                    v === undefined ||
                    ["bands", "sample_paths", "reasoning", "metrics", "confidence"].includes(k)
                  )
                    return null;
                  return (
                    <div
                      key={k}
                      className="rounded-xl bg-slate-900/60 border border-slate-800/90 p-3 flex flex-col gap-1"
                    >
                      <span className="text-[11px] uppercase tracking-wider text-cyan-400/90 font-semibold">
                        {k.replace(/_/g, " ")}
                      </span>
                      {typeof v === "object" ? (
                        <pre className="text-[11px] font-mono text-slate-300 overflow-x-auto max-h-48">
                          {JSON.stringify(v, null, 2)}
                        </pre>
                      ) : (
                        <span className="text-sm text-slate-100 font-mono break-words">{String(v)}</span>
                      )}
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
