"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Bot,
  BrainCircuit,
  CheckCircle2,
  Clock,
  Cpu,
  FileText,
  HelpCircle,
  Layers,
  LayoutDashboard,
  Link2,
  Loader2,
  Newspaper,
  Power,
  Radar,
  Send,
  Settings,
  Shield,
  ShieldCheck,
  Sparkles,
  Terminal,
  TrendingDown,
  TrendingUp,
  User,
} from "lucide-react";
import CandlestickChart from "@/components/CandlestickChart";
import EquityCurveChart from "@/components/EquityCurveChart";
import AgentModal from "@/components/AgentModal";
import OrderApprovalModal from "@/components/OrderApprovalModal";
import OptionChainPanel from "@/components/OptionChainPanel";
import SidebarViews from "@/components/SidebarViews";
import type {
  AgentResult,
  AutoPilotStatus,
  BrokerStatus,
  CandlesResponse,
  CeoStatus,
  HandoffLog,
  HeatmapItem,
  IndexQuote,
  MarketStatus,
  PerformanceResponse,
  ScannerTradeSetup,
  SignalCardData,
  TraderConfig,
} from "@/lib/types";

const INITIAL_AGENTS: AgentResult[] = [
  { id: 1, key: "scanner", name: "1. Scanner", module: "scan.py", status: "Ready", latency: "—", accuracy_pct: 75, vote: "READY", summary: "Full NSE F&O + NIFTY 200 scanner", data: {} },
  { id: 2, key: "news", name: "2. News", module: "news.py", status: "Ready", latency: "—", accuracy_pct: 70, vote: "READY", summary: "Moneycontrol RSS & NSE filings", data: {} },
  { id: 3, key: "entry", name: "3. Entry", module: "entry.py", status: "Ready", latency: "—", accuracy_pct: 80, vote: "READY", summary: "IST 5m ORB/EMA/VWAP + Option Chain", data: {} },
  { id: 4, key: "exit", name: "4. Exit", module: "exit.py", status: "Ready", latency: "—", accuracy_pct: 81, vote: "READY", summary: "ATR SL / OI Walls / 15:20 IST", data: {} },
  { id: 5, key: "timemachine", name: "5. TimeMachine", module: "timemachine.py", status: "Ready", latency: "—", accuracy_pct: 82, vote: "READY", summary: "60d NSE Monte Carlo replay", data: {} },
  { id: 6, key: "risk", name: "6. Risk", module: "check.py", status: "Ready", latency: "—", accuracy_pct: 86, vote: "READY", summary: "VIX/VaR & daily kill-switch", data: {} },
  { id: 7, key: "budget", name: "7. Budget", module: "size.py", status: "Ready", latency: "—", accuracy_pct: 81, vote: "READY", summary: "Half-Kelly & 2026 NSE lot sizer", data: {} },
  { id: 8, key: "alert", name: "8. Alert", module: "alerts.py", status: "Ready", latency: "—", accuracy_pct: 80, vote: "READY", summary: "IST clock & price triggers", data: {} },
  { id: 9, key: "analyst", name: "9. Analyst", module: "facts.py", status: "Ready", latency: "—", accuracy_pct: 70, vote: "READY", summary: "Quarterly financials (₹ Cr)", data: {} },
  { id: 10, key: "insiders", name: "10. Insiders", module: "ptr.py", status: "Ready", latency: "—", accuracy_pct: 75, vote: "READY", summary: "NSE Bulk/Block & FII/DII flows", data: {} },
  { id: 11, key: "strategy", name: "11. Strategy", module: "ticket.py", status: "Ready", latency: "—", accuracy_pct: 81, vote: "READY", summary: "Greeks + NSE taxes ticket", data: {} },
];

const SIDEBAR_ITEMS = [
  { label: "Dashboard", icon: LayoutDashboard },
  { label: "Scanner", icon: Radar },
  { label: "Agent Control", icon: Bot },
  { label: "Signal Terminal", icon: Terminal },
  { label: "Performance Lab", icon: BarChart3 },
  { label: "AI Chat", icon: Sparkles },
  { label: "Settings", icon: Settings },
  { label: "Risk Manager", icon: Shield },
  { label: "Reports", icon: FileText },
  { label: "Help & Support", icon: HelpCircle },
];

const CHART_TABS = [
  { key: "NIFTY 50", symbol: "^NSEI" },
  { key: "BANKNIFTY", symbol: "^NSEBANK" },
  { key: "FINNIFTY", symbol: "NIFTY_FIN_SERVICE.NS" },
  { key: "Options Chain", symbol: "OPTION_CHAIN" },
  { key: "Heatmap", symbol: "HEATMAP" },
];

const INTERVALS = ["1m", "5m", "15m", "1h", "1D"];

export default function PaavanAlgoDashboard() {
  const [activeNav, setActiveNav] = useState("Dashboard");
  const [tradingMode, setTradingMode] = useState<"paper" | "live">("paper");
  const [istClock, setIstClock] = useState("--:--:-- IST");

  const [indices, setIndices] = useState<IndexQuote[]>([]);
  const [marketStatus, setMarketStatus] = useState<MarketStatus | null>(null);
  const [notifOpen, setNotifOpen] = useState(false);

  const [prompt, setPrompt] = useState("Analyse NIFTY and find the best options trading opportunity.");
  const [analyzing, setAnalyzing] = useState(false);
  const [agents, setAgents] = useState<AgentResult[]>(INITIAL_AGENTS);
  const [selectedAgent, setSelectedAgent] = useState<AgentResult | null>(null);
  const [signal, setSignal] = useState<SignalCardData | null>(null);
  const [handoffLogs, setHandoffLogs] = useState<HandoffLog[]>([]);

  const [ceoStatus, setCeoStatus] = useState<CeoStatus | null>(null);
  const [ceoBusy, setCeoBusy] = useState(false);
  const [headlineIdx, setHeadlineIdx] = useState(0);

  const [autoPilot, setAutoPilot] = useState<AutoPilotStatus | null>(null);
  const [autoPilotInterval, setAutoPilotInterval] = useState<1 | 5 | 15>(5);
  const [brokerStatus, setBrokerStatus] = useState<BrokerStatus | null>(null);

  const [activeChartTab, setActiveChartTab] = useState("NIFTY 50");
  const [chartSymbol, setChartSymbol] = useState("^NSEI");
  const [interval, setIntervalVal] = useState("5m");
  const [candlesData, setCandlesData] = useState<CandlesResponse | null>(null);
  const [heatmap, setHeatmap] = useState<HeatmapItem[]>([]);
  const [chartLoading, setChartLoading] = useState(false);

  const [performance, setPerformance] = useState<PerformanceResponse | null>(null);
  const [config, setConfig] = useState<TraderConfig | null>(null);
  const [orderModalOpen, setOrderModalOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [feedFilter, setFeedFilter] = useState<"ALL" | "ACTIONABLE" | "FNO" | "EQUITY">("ALL");
  const [pnlTab, setPnlTab] = useState<"PAPER" | "ANGELONE">("PAPER");
  const [universeScan, setUniverseScan] = useState<ScannerTradeSetup[]>([]);
  const [universeScanning, setUniverseScanning] = useState(false);
  const [scannerQuery, setScannerQuery] = useState("");
  const userPinnedSignalRef = useRef(false);

  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatMessages, setChatMessages] = useState<{ role: "user" | "assistant"; text: string; tag?: string }[]>([
    {
      role: "assistant",
      text: "Namaste Pavan! Ask me to scan NSE breakouts, check Moneycontrol catalysts, FII/DII flows, Option Chain PCR, or replay NIFTY in TimeMachine.",
      tag: "PAAVAN AI",
    },
  ]);

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      const istStr = new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }).format(now);
      setIstClock(`${istStr} IST`);
    };
    updateClock();
    const timer = setInterval(updateClock, 1000);
    return () => clearInterval(timer);
  }, []);

  // Rotate Moneycontrol headlines every 5 seconds
  useEffect(() => {
    const t = setInterval(() => {
      setHeadlineIdx((i) => i + 1);
    }, 5000);
    return () => clearInterval(t);
  }, []);

  const loadIndices = useCallback(async () => {
    try {
      const r = await fetch("/api/market/indices");
      if (r.ok) {
        const d = await r.json();
        setIndices(d.indices || []);
        setMarketStatus(d.market || null);
      }
    } catch {
      // ignore transient errors
    }
  }, []);

  const loadFullUniverseScan = useCallback(async () => {
    setUniverseScanning(true);
    try {
      const r = await fetch("/api/skills/scan?limit=250");
      if (r.ok) {
        const d = await r.json();
        setUniverseScan(d.top_best_trades || d.top_scanned || []);
      }
    } catch {
      // ignore transient errors
    } finally {
      setUniverseScanning(false);
    }
  }, []);

  const loadCeoAndTelemetry = useCallback(async () => {
    try {
      const [pRes, cRes, bRes, apRes, ceoRes] = await Promise.all([
        fetch("/api/pnl"),
        fetch("/api/config"),
        fetch("/api/broker/status"),
        fetch("/api/autopilot/status"),
        fetch("/api/ceo/status"),
      ]);
      if (pRes.ok) setPerformance(await pRes.json());
      if (cRes.ok) setConfig(await cRes.json());
      if (bRes.ok) setBrokerStatus(await bRes.json());
      if (apRes.ok) {
        const apData: AutoPilotStatus = await apRes.json();
        setAutoPilot(apData);
        if (apData.logs?.length) setHandoffLogs(apData.logs);
      }
      if (ceoRes.ok) {
        const cData: CeoStatus = await ceoRes.json();
        setCeoStatus(cData);
        if (cData.pre_market_watchlist?.length) {
          setUniverseScan((prev) => (prev.length ? prev : cData.pre_market_watchlist));
        }
        if (cData.latest_pipeline && !userPinnedSignalRef.current) {
          setAgents(cData.latest_pipeline.agents);
          setSignal(cData.latest_pipeline.signal);
        }
      }
    } catch {
      // ignore
    }
  }, []);

  const loadChartData = useCallback(async (tab: string, sym: string, iv: string) => {
    if (tab === "Options Chain") return; // Handled by OptionChainPanel
    setChartLoading(true);
    try {
      if (tab === "Heatmap") {
        const r = await fetch("/api/market/heatmap");
        if (r.ok) {
          const d = await r.json();
          setHeatmap(d.items || []);
        }
      } else {
        const r = await fetch(`/api/market/candles?symbol=${encodeURIComponent(sym)}&interval=${encodeURIComponent(iv)}`);
        if (r.ok) setCandlesData(await r.json());
      }
    } finally {
      setChartLoading(false);
    }
  }, []);

  const handleRunAnalysis = useCallback(
    async (customPrompt?: string, explicitSym?: string, userTriggered: boolean = true) => {
      const usePrompt = customPrompt ?? prompt;
      if (userTriggered) userPinnedSignalRef.current = true;
      setAnalyzing(true);
      setAgents((prev) => prev.map((a, i) => ({ ...a, status: i === 0 ? "Active" : "Ready" })));
      let stepIdx = 0;
      const ticker = setInterval(() => {
        stepIdx = Math.min(10, stepIdx + 1);
        setAgents((prev) =>
          prev.map((a, idx) => ({
            ...a,
            status: idx < stepIdx ? "Completed" : idx === stepIdx ? "Active" : "Ready",
          }))
        );
      }, 320);

      try {
        const resp = await fetch("/api/analysis/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: usePrompt, symbol: explicitSym, trading_mode: tradingMode }),
        });
        clearInterval(ticker);
        if (resp.ok) {
          const data = await resp.json();
          setAgents(data.agents || INITIAL_AGENTS);
          setSignal(data.signal || null);
          if (data.handoff_logs) setHandoffLogs((prev) => [...prev.slice(-30), ...data.handoff_logs]);
          if (data.symbol && activeChartTab !== "Options Chain" && activeChartTab !== "Heatmap") {
            setChartSymbol(data.symbol);
            if (data.symbol === "^NSEI") setActiveChartTab("NIFTY 50");
            else if (data.symbol === "^NSEBANK") setActiveChartTab("BANKNIFTY");
            else if (data.symbol === "NIFTY_FIN_SERVICE.NS") setActiveChartTab("FINNIFTY");
          }
          setActiveNav("Dashboard");
        }
      } catch {
        clearInterval(ticker);
      } finally {
        setAnalyzing(false);
      }
    },
    [prompt, tradingMode, activeChartTab]
  );

  const handleQuickPaperTrade = async (sig: SignalCardData) => {
    try {
      const resp = await fetch("/api/orders/place", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ order: sig.order, approval_reply: "yes", trading_mode: "paper" }),
      });
      const d = await resp.json();
      if (resp.ok) {
        setToast(d.message || `Paper trade executed: ${sig.instrument}`);
        void loadCeoAndTelemetry();
      } else {
        setToast(d.detail || "Order blocked by Risk Manager");
      }
    } catch {
      setToast("Failed to submit paper trade.");
    }
  };

  const handleClosePaperPosition = async (tradeId: string) => {
    try {
      const resp = await fetch("/api/positions/close", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trade_id: tradeId }),
      });
      const d = await resp.json();
      if (resp.ok) {
        setToast(d.closed?.message || `Position ${tradeId} closed.`);
        if (d.pnl_summary) setPerformance(d.pnl_summary);
      } else {
        setToast(d.detail || "Unable to close position.");
      }
    } catch {
      setToast("Failed to close paper position.");
    }
  };

  const handleRunCeoCycle = async () => {
    userPinnedSignalRef.current = false;
    setCeoBusy(true);
    try {
      const r = await fetch("/api/ceo/cycle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trading_mode: tradingMode }),
      });
      if (r.ok) {
        const cData: CeoStatus = await r.json();
        setCeoStatus(cData);
        if (cData.latest_pipeline) {
          setAgents(cData.latest_pipeline.agents);
          setSignal(cData.latest_pipeline.signal);
          setChartSymbol(cData.latest_pipeline.signal.symbol);
          setHandoffLogs((prev) => [...prev.slice(-30), ...(cData.latest_pipeline?.handoff_logs || [])]);
        }
        void loadCeoAndTelemetry();
        setToast(`CEO Cycle #${cData.cycle_count} finished (${cData.current_display}: ${cData.ceo_conviction}% Conviction).`);
      }
    } finally {
      setCeoBusy(false);
    }
  };

  useEffect(() => {
    const id = setTimeout(() => {
      void loadIndices();
      void loadCeoAndTelemetry();
      void loadFullUniverseScan();
    }, 0);
    const idxTimer = setInterval(() => {
      void loadIndices();
      void loadCeoAndTelemetry();
    }, 20000);
    return () => {
      clearTimeout(id);
      clearInterval(idxTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const id = setTimeout(() => {
      void loadChartData(activeChartTab, chartSymbol, interval);
    }, 0);
    return () => clearTimeout(id);
  }, [activeChartTab, chartSymbol, interval, loadChartData]);

  useEffect(() => {
    if (!autoPilot?.enabled) return;
    const poller = setInterval(async () => {
      try {
        const r = await fetch("/api/autopilot/status");
        if (r.ok) {
          const ap: AutoPilotStatus = await r.json();
          setAutoPilot(ap);
          if (ap.logs?.length) setHandoffLogs(ap.logs);
          if (ap.latest_result) {
            setAgents(ap.latest_result.agents);
            setSignal(ap.latest_result.signal);
          }
        }
      } catch {
        // ignore
      }
    }, 4000);
    return () => clearInterval(poller);
  }, [autoPilot?.enabled]);

  const toggleAutoPilot = async () => {
    if (autoPilot?.enabled) {
      const r = await fetch("/api/autopilot/stop", { method: "POST" });
      if (r.ok) {
        const ap = await r.json();
        setAutoPilot(ap);
        setHandoffLogs(ap.logs || []);
      }
    } else {
      const r = await fetch("/api/autopilot/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          interval_minutes: autoPilotInterval,
          prompt,
          trading_mode: tradingMode,
        }),
      });
      if (r.ok) {
        const ap = await r.json();
        setAutoPilot(ap);
        setToast(`Autonomous Auto-Pilot started (${autoPilotInterval}m loop).`);
      }
    }
  };

  const handleChartTabSelect = (tab: { key: string; symbol: string }) => {
    setActiveChartTab(tab.key);
    if (tab.symbol !== "OPTION_CHAIN" && tab.symbol !== "HEATMAP") {
      setChartSymbol(tab.symbol);
    }
  };

  const handleRunSingleSkill = async (key: string, symbol: string) => {
    const endpointMap: Record<string, string> = {
      scanner: "/api/skills/scan",
      news: "/api/skills/news",
      entry: "/api/skills/entry",
      exit: "/api/skills/exit",
      timemachine: "/api/skills/timemachine",
      risk: "/api/skills/risk",
      budget: "/api/skills/budget",
      alert: "/api/skills/alerts",
      analyst: "/api/skills/analyst",
      insiders: "/api/skills/insiders",
      strategy: "/api/skills/strategy",
    };
    const ep = endpointMap[key];
    if (!ep) return;
    const t0 = Date.now();
    const r = await fetch(ep, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol }),
    });
    const ms = Math.max(1, Date.now() - t0);
    const elapsed = ms < 100 ? `${ms}ms` : `${(ms / 1000).toFixed(2)}s`;
    if (r.ok) {
      const data = await r.json();
      setAgents((prev) =>
        prev.map((a) =>
          a.key === key
            ? {
                ...a,
                status: "Completed",
                latency: elapsed,
                confidence: data.confidence ?? a.confidence,
                vote: data.vote ?? data.sentiment ?? a.vote,
                reasoning: data.reasoning ?? a.reasoning,
                metrics: data.metrics ?? a.metrics,
                summary: `${data.display_symbol || symbol} refreshed via ${a.module}`,
                data,
              }
            : a
        )
      );
    }
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = chatInput.trim();
    if (!text || chatBusy) return;
    setChatMessages((prev) => [...prev, { role: "user", text }]);
    setChatInput("");
    setChatBusy(true);
    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, symbol: chartSymbol, trading_mode: tradingMode }),
      });
      const data = await resp.json();
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: data.reply || "No response", tag: data.skill_used || "skills" },
      ]);
    } catch {
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Error reaching backend skills engine.", tag: "error" },
      ]);
    } finally {
      setChatBusy(false);
    }
  };

  const niftyQuote = useMemo(() => indices.find((x) => x.name === "NIFTY 50"), [indices]);
  const bankNiftyQuote = useMemo(() => indices.find((x) => x.name === "BANKNIFTY"), [indices]);
  const alertAgent = useMemo(() => agents.find((a) => a.key === "alert"), [agents]);
  const scannerAgent = useMemo(() => agents.find((a) => a.key === "scanner"), [agents]);
  const newsAgent = useMemo(() => agents.find((a) => a.key === "news"), [agents]);

  const activeAlerts = ((alertAgent?.data?.alerts as { id: string; message: string }[]) || []).slice(0, 4);
  const scannerTrades: ScannerTradeSetup[] = useMemo(() => {
    const raw = universeScan.length
      ? universeScan
      : ceoStatus?.pre_market_watchlist?.length
      ? ceoStatus.pre_market_watchlist
      : ((scannerAgent?.data?.top_best_trades as ScannerTradeSetup[]) || []);
    const q = scannerQuery.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter(
      (r) =>
        r.display_symbol.toLowerCase().includes(q) ||
        r.sector.toLowerCase().includes(q) ||
        (r.setup_pattern || "").toLowerCase().includes(q)
    );
  }, [universeScan, ceoStatus, scannerAgent, scannerQuery]);

  const filteredSignals = useMemo(() => {
    const list = ceoStatus?.trade_queue || [];
    if (feedFilter === "ACTIONABLE") {
      return list.filter((x) => (x.action_badge || "").includes("ACTIONABLE") || x.status.includes("EXECUTED"));
    }
    if (feedFilter === "FNO") {
      return list.filter((x) => (x.instrument_mode || "").includes("F&O"));
    }
    if (feedFilter === "EQUITY") {
      return list.filter((x) => (x.instrument_mode || "").includes("Equity"));
    }
    return list;
  }, [ceoStatus, feedFilter]);

  const headlines = useMemo(() => {
    if (ceoStatus?.moneycontrol_headlines?.length) return ceoStatus.moneycontrol_headlines;
    return ((newsAgent?.data?.items as { title: string; source: string; display_symbol: string; time_ist: string }[]) || []);
  }, [ceoStatus, newsAgent]);

  const activeHeadline = headlines.length ? headlines[headlineIdx % headlines.length] : null;

  const chatCard = (
    <div className="neon-card rounded-2xl p-4 flex flex-col h-[310px]">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div className="h-7 w-7 rounded-lg bg-cyan-500/20 border border-cyan-400/35 flex items-center justify-center text-cyan-300">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-white">AI Trading Assistant</h3>
            <p className="text-[10px] text-slate-400">Connected to 11 NSE Skills &amp; CEO</p>
          </div>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/10 text-cyan-300 border border-cyan-500/25">
          IST • INR
        </span>
      </div>

      <div className="flex-1 overflow-y-auto space-y-2.5 pr-1 text-xs">
        {chatMessages.map((m, idx) => (
          <div
            key={idx}
            className={`rounded-xl px-3 py-2 whitespace-pre-wrap leading-relaxed ${
              m.role === "user"
                ? "bg-blue-600/25 border border-blue-400/30 text-slate-100 ml-8"
                : "bg-slate-900/80 border border-slate-800 text-slate-200 mr-4"
            }`}
          >
            {m.tag && m.role === "assistant" && (
              <div className="text-[10px] font-mono text-cyan-400 mb-1 uppercase">{m.tag}</div>
            )}
            {m.text}
          </div>
        ))}
        {chatBusy && (
          <div className="flex items-center gap-2 text-xs text-cyan-300 px-2">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Running NSE skills...
          </div>
        )}
      </div>

      <form onSubmit={handleSendChat} className="mt-3 flex items-center gap-2">
        <input
          type="text"
          value={chatInput}
          onChange={(e) => setChatInput(e.target.value)}
          placeholder="Ask e.g. 'Check FII/DII flows' or 'TimeMachine BANKNIFTY'..."
          className="flex-1 bg-[#050b18] border border-cyan-500/25 rounded-xl px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-400"
        />
        <button
          type="submit"
          disabled={chatBusy}
          className="neon-btn p-2 rounded-xl text-white disabled:opacity-50"
          aria-label="Send message"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col bg-[#050a14] text-slate-100">
      {/* TOP BAR */}
      <header className="sticky top-0 z-40 min-h-16 px-3 sm:px-4 lg:px-6 py-2 border-b border-cyan-500/20 bg-[#060d1c]/95 backdrop-blur-md flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-cyan-400 to-blue-600 flex items-center justify-center shadow-[0_0_20px_rgba(0,210,255,0.45)]">
              <Cpu className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="text-sm sm:text-base font-bold tracking-wider text-white leading-none">
                PAAVAN <span className="text-cyan-400">ALGO</span>
              </div>
              <div className="text-[9px] sm:text-[10px] text-cyan-300/75 tracking-widest uppercase mt-0.5">
                24x7 Autonomous AI Trading
              </div>
            </div>
          </div>

          <div className="hidden xl:flex items-center gap-2 ml-2">
            {[
              { label: "NIFTY 50", q: niftyQuote },
              { label: "BANKNIFTY", q: bankNiftyQuote },
            ].map(({ label, q }) => {
              const up = (q?.change_pct ?? 0) >= 0;
              return (
                <div
                  key={label}
                  className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-slate-900/90 border border-cyan-500/20 text-xs whitespace-nowrap"
                >
                  <span className="font-semibold text-slate-300">{label}</span>
                  <span className="font-mono font-bold text-white tabular-nums">
                    {q?.price != null
                      ? `₹${q.price.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                      : "Loading..."}
                  </span>
                  {q?.price != null && (
                    <span
                      className={`flex items-center gap-0.5 font-mono font-semibold tabular-nums ${
                        up ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {up ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
                      {up ? "+" : ""}
                      {q.change_pct.toFixed(2)}%
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {/* Quick Options Chain Button */}
          <button
            onClick={() => {
              setActiveNav("Dashboard");
              setActiveChartTab("Options Chain");
            }}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-cyan-500/15 border border-cyan-400/35 hover:bg-cyan-500/25 text-xs font-semibold text-cyan-200 transition cursor-pointer"
          >
            <Layers className="h-3.5 w-3.5 text-cyan-300" />
            <span>Options Chain</span>
          </button>

          {/* Quick Broker Status Pill + Live Margin */}
          <button
            onClick={() => setActiveNav("Settings")}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-slate-900/90 border border-cyan-500/25 hover:border-cyan-400/50 text-xs transition cursor-pointer"
            title={brokerStatus?.connection_message || "Open Broker Integration Hub"}
          >
            <span className={`h-2 w-2 rounded-full ${brokerStatus?.connected ? "bg-emerald-400" : "bg-amber-400"}`} />
            <Link2 className="h-3.5 w-3.5 text-cyan-400" />
            <span className="font-medium text-slate-200 hidden sm:inline">
              {brokerStatus?.display_name || "NSE Paper"}
            </span>
            {brokerStatus?.margin?.available_margin_inr && (
              <span className="font-mono text-[11px] font-semibold text-emerald-300 hidden md:inline">
                • {brokerStatus.margin.available_margin_inr}
              </span>
            )}
          </button>

          {/* Live Market + IST Clock */}
          <div className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs">
            <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
            <span className="font-medium text-emerald-300 hidden md:inline">
              {marketStatus?.open ? "Live Market" : "24x7 Research"}
            </span>
            <span className="text-slate-500 hidden md:inline">|</span>
            <Clock className="h-3.5 w-3.5 text-cyan-400" />
            <span className="font-mono text-slate-200 tabular-nums">{istClock}</span>
          </div>

          {/* Notification Badge */}
          <div className="relative">
            <button
              onClick={() => setNotifOpen((v) => !v)}
              className="relative p-2 rounded-xl bg-slate-900 border border-cyan-500/20 hover:border-cyan-400/50 text-slate-300 hover:text-white transition"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              <span className="absolute -top-1 -right-1 h-4 w-4 rounded-full bg-cyan-500 text-[10px] font-bold text-slate-950 flex items-center justify-center">
                {activeAlerts.length || 3}
              </span>
            </button>
            {notifOpen && (
              <div className="absolute right-0 mt-2 w-80 neon-card-glow rounded-xl p-3 z-50 space-y-2 text-xs">
                <div className="font-semibold text-white flex items-center justify-between">
                  <span>NSE Alerts (IST)</span>
                  <span className="text-[10px] text-cyan-400">alerts.py</span>
                </div>
                {(activeAlerts.length
                  ? activeAlerts
                  : [{ id: "1", message: "Intraday square-off armed at 15:20 IST" }]
                ).map((al) => (
                  <div key={al.id} className="p-2 rounded-lg bg-slate-900/80 border border-slate-800 text-slate-300">
                    {al.message}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Profile Chip */}
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-slate-900/90 border border-cyan-500/25">
            <div className="h-6 w-6 rounded-full bg-gradient-to-tr from-cyan-400 to-blue-600 flex items-center justify-center text-white text-[11px] font-bold">
              <User className="h-3.5 w-3.5" />
            </div>
            <span className="text-xs font-medium text-slate-100 hidden sm:inline">Pavan Kumar CD</span>
          </div>
        </div>
      </header>

      {/* BODY SHELL */}
      <div className="flex-1 flex flex-col lg:flex-row min-w-0">
        {/* LEFT SIDEBAR / RESPONSIVE SCROLLABLE NAV */}
        <aside className="w-full lg:w-60 shrink-0 border-b lg:border-b-0 lg:border-r border-cyan-500/15 bg-[#060c1a]/90 p-2.5 sm:p-3 flex flex-col justify-between gap-3">
          <nav className="flex flex-row lg:flex-col gap-1.5 overflow-x-auto flex-nowrap pb-1 lg:pb-0">
            {SIDEBAR_ITEMS.map(({ label, icon: Icon }) => {
              const active = activeNav === label;
              return (
                <button
                  key={label}
                  onClick={() => setActiveNav(label)}
                  className={`shrink-0 flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-medium whitespace-nowrap transition cursor-pointer ${
                    active
                      ? "bg-gradient-to-r from-cyan-500/20 to-blue-600/20 text-cyan-300 border border-cyan-400/35 shadow-[0_0_16px_rgba(0,210,255,0.12)]"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-900/60 border border-transparent"
                  }`}
                >
                  <Icon className={`h-4 w-4 shrink-0 ${active ? "text-cyan-400" : "text-slate-500"}`} />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>

          {/* Trading Mode Safe Switch */}
          <div className="hidden lg:block rounded-xl bg-slate-900/80 border border-cyan-500/20 p-3 space-y-2.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-slate-400 font-medium">Trading Mode</span>
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                  tradingMode === "paper"
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-amber-500/15 text-amber-300"
                }`}
              >
                {tradingMode === "paper" ? "SAFE" : "GATED"}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-1 bg-[#050a14] p-1 rounded-lg border border-slate-800">
              <button
                onClick={() => setTradingMode("paper")}
                className={`py-1.5 rounded-md text-[11px] font-semibold transition ${
                  tradingMode === "paper"
                    ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Paper Trading
              </button>
              <button
                onClick={() => setTradingMode("live")}
                className={`py-1.5 rounded-md text-[11px] font-semibold transition ${
                  tradingMode === "live"
                    ? "bg-amber-500/25 text-amber-200 border border-amber-400/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Live
              </button>
            </div>
            <p className="text-[10px] text-slate-500 leading-snug">
              `.env` gate: {brokerStatus?.enable_live_broker_orders ? "Live unlocked" : "ENABLE_LIVE_BROKER_ORDERS=false"}.
            </p>
          </div>
        </aside>

        {/* MAIN CONTENT */}
        <main className="flex-1 p-3 sm:p-4 lg:p-5 space-y-4 min-w-0 overflow-x-hidden">
          {toast && (
            <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-4 py-2.5 text-xs text-emerald-200 flex items-center justify-between">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-400" /> {toast}
              </span>
              <button onClick={() => setToast(null)} className="text-slate-400 hover:text-white">
                Dismiss
              </button>
            </div>
          )}

          {/* CEO COMMAND BANNER (24x7 Autonomous + Moneycontrol Breaking Ticker + Executive Thesis) */}
          <section className="neon-card-glow rounded-2xl p-4 space-y-3 bg-gradient-to-r from-[#09152b] via-[#0c1d3c] to-[#081226]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="px-2.5 py-1 rounded-full bg-cyan-500/20 border border-cyan-400/45 text-cyan-200 text-[11px] font-bold flex items-center gap-1.5">
                  <BrainCircuit className="h-3.5 w-3.5 text-cyan-300 animate-pulse" />
                  {ceoStatus?.mode_label || "24x7 ACTIVE — Master CEO Orchestrator"}
                </span>
                <span className="text-xs font-mono text-slate-300">
                  Evaluating: <strong className="text-white">{ceoStatus?.current_display || "NIFTY 50"}</strong>
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-mono font-bold border ${
                    (ceoStatus?.ceo_conviction ?? 0) >= 68
                      ? "bg-emerald-500/20 text-emerald-300 border-emerald-400/40"
                      : "bg-amber-500/15 text-amber-300 border-amber-400/35"
                  }`}
                >
                  CEO Conviction: {ceoStatus?.ceo_conviction ?? "--"}% (Auto-Trade ≥ 68%)
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                    ceoStatus?.kill_switch_active || performance?.three_strike_locked
                      ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                      : "bg-slate-900 text-slate-300 border-slate-700"
                  }`}
                >
                  3-Strike Kill-Switch: {ceoStatus?.consecutive_losses_today ?? performance?.consecutive_losses_today ?? 0}/3
                </span>
              </div>

              <button
                onClick={handleRunCeoCycle}
                disabled={ceoBusy}
                className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/40 text-xs font-semibold text-cyan-200 flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                {ceoBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BrainCircuit className="h-3.5 w-3.5" />}
                {ceoBusy ? "CEO Convening..." : `Run CEO Cycle (#${(ceoStatus?.cycle_count ?? 0) + 1})`}
              </button>
            </div>

            <div className="rounded-xl bg-[#050a16]/90 border border-cyan-500/20 p-3 text-xs space-y-1.5">
              <div className="text-slate-100 leading-relaxed">{ceoStatus?.executive_thesis}</div>
              <div className="text-[11px] font-mono text-cyan-300/90">{ceoStatus?.conflict_resolution}</div>
            </div>

            {/* Live Moneycontrol Breaking Headlines Ticker */}
            <div className="flex items-center gap-2.5 px-3 py-1.5 rounded-xl bg-[#040812] border border-slate-800/90 text-xs overflow-hidden">
              <span className="shrink-0 flex items-center gap-1 px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 font-bold text-[10px] border border-rose-500/30">
                <Newspaper className="h-3 w-3" /> MONEYCONTROL LIVE
              </span>
              <div className="truncate text-slate-200 font-medium">
                {activeHeadline
                  ? `[${activeHeadline.display_symbol}] ${activeHeadline.title} (${activeHeadline.time_ist})`
                  : "Streaming live Moneycontrol RSS & NSE corporate catalysts..."}
              </div>
            </div>
          </section>

          {/* HERO WELCOME STRIP + AUTONOMOUS AUTO-PILOT */}
          <section className="neon-card rounded-2xl p-4 space-y-3">
            <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-lg font-bold text-white tracking-tight">Welcome to PAAVAN ALGO</h1>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-400/30">
                    NSE • 2026 Lots (65/30/60) • INR
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Sequential 11-agent NSE quantitative pipeline with Option Chain PCR/Max Pain, Kelly sizing, Greeks &amp; SQLite calibration.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 bg-[#050b18] border border-cyan-500/25 rounded-xl px-3 py-2 text-xs">
                <div className="flex items-center gap-1.5">
                  <Power className={`h-3.5 w-3.5 ${autoPilot?.enabled ? "text-emerald-400 animate-pulse" : "text-slate-400"}`} />
                  <span className="font-semibold text-slate-200">Autonomous Auto-Pilot</span>
                </div>
                <select
                  value={autoPilotInterval}
                  onChange={(e) => setAutoPilotInterval(Number(e.target.value) as 1 | 5 | 15)}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] font-mono text-cyan-300"
                >
                  <option value={1}>1m</option>
                  <option value={5}>5m</option>
                  <option value={15}>15m</option>
                </select>
                <button
                  type="button"
                  onClick={toggleAutoPilot}
                  className={`px-3 py-1 rounded-lg text-[11px] font-semibold transition cursor-pointer ${
                    autoPilot?.enabled
                      ? "bg-emerald-500/20 text-emerald-300 border border-emerald-400/40"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  {autoPilot?.enabled ? `ON (${autoPilot.run_count} runs)` : "OFF"}
                </button>
              </div>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleRunAnalysis();
              }}
              className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5"
            >
              <input
                type="text"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                className="flex-1 bg-[#040914] border border-cyan-500/30 rounded-xl px-4 py-2.5 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-400"
                placeholder="Analyse NIFTY and find the best options trading opportunity."
              />
              <button
                type="submit"
                disabled={analyzing}
                className="neon-btn px-5 py-2.5 rounded-xl text-sm font-semibold text-white flex items-center justify-center gap-2 shrink-0 disabled:opacity-60 transition cursor-pointer"
              >
                {analyzing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {analyzing ? "Running 11 Skills..." : "Run Analysis"}
              </button>
            </form>
          </section>

          {/* 11 AI AGENTS REAL-TIME STATUS ROW (with Vote, Learned Accuracy %, Skill Level, Latency) */}
          <section className="space-y-2">
            <div className="flex items-center justify-between text-xs px-1">
              <span className="font-semibold text-slate-300 uppercase tracking-wider text-[11px]">
                11 AI Agents Real-Time Council
              </span>
              <span className="text-slate-500 text-[11px]">Click any card for quantitative reasoning, metrics &amp; JSON</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-11 gap-2">
              {agents.map((ag) => {
                const voteColor =
                  ag.vote === "BULLISH" || ag.vote === "PASS"
                    ? "text-emerald-300"
                    : ag.vote === "BEARISH" || ag.vote === "BLOCK"
                    ? "text-rose-300"
                    : "text-amber-300";

                const badgeColor =
                  ag.status === "Completed"
                    ? "text-emerald-400 bg-emerald-500/15 border-emerald-500/30"
                    : ag.status === "Active"
                    ? "text-cyan-300 bg-cyan-500/20 border-cyan-400/40 animate-pulse"
                    : ag.status === "Failed"
                    ? "text-rose-400 bg-rose-500/15 border-rose-500/30"
                    : "text-slate-400 bg-slate-800/70 border-slate-700";

                return (
                  <button
                    key={ag.key}
                    onClick={() => setSelectedAgent(ag)}
                    className="neon-card hover:border-cyan-400/50 rounded-xl p-2.5 text-left transition group flex flex-col justify-between gap-1.5 cursor-pointer"
                  >
                    <div className="text-[11px] font-semibold text-white group-hover:text-cyan-300 truncate">
                      {ag.name}
                    </div>
                    <div className="flex items-center justify-between text-[9px] font-mono">
                      <span className={`font-bold ${voteColor}`}>{ag.vote || "READY"}</span>
                      <span className="text-cyan-300">{ag.accuracy_pct ?? 75}% Acc</span>
                    </div>
                    <div className="flex items-center justify-between gap-1">
                      <span className={`text-[9px] font-medium px-1.5 py-0.5 rounded border ${badgeColor}`}>
                        {ag.status}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400 tabular-nums">{ag.latency}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          {activeNav !== "Dashboard" ? (
            <SidebarViews
              activeTab={activeNav}
              agents={agents}
              signal={signal}
              performance={performance}
              config={config}
              brokerStatus={brokerStatus}
              scannerTrades={scannerTrades}
              onSelectAgent={setSelectedAgent}
              onRunSingleSkill={handleRunSingleSkill}
              onDeepAnalyseSymbol={async (sym) => {
                const msg = `Deep analyse ${sym} and find the best trade opportunity.`;
                setPrompt(msg);
                await handleRunAnalysis(msg, sym);
              }}
              onSaveConfig={async (next) => {
                const r = await fetch("/api/config", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(next),
                });
                if (r.ok) {
                  const d = await r.json();
                  setConfig(d.config);
                }
              }}
              onRefreshBroker={loadCeoAndTelemetry}
              onOpenOrderModal={() => setOrderModalOpen(true)}
              chatNode={chatCard}
            />
          ) : (
            <>
              {/* CENTER MAIN GRID */}
              <section className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                {/* LEFT / FULL-WIDTH WHEN OPTION CHAIN: Chart / Option Chain / Heatmap */}
                <div className={`${activeChartTab === "Options Chain" ? "xl:col-span-12" : "xl:col-span-8"} neon-card rounded-2xl p-4 space-y-3`}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {CHART_TABS.map((t) => {
                        const active = activeChartTab === t.key;
                        return (
                          <button
                            key={t.key}
                            onClick={() => handleChartTabSelect(t)}
                            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
                              active
                                ? "bg-cyan-500/20 text-cyan-300 border border-cyan-400/40"
                                : "bg-slate-900/70 text-slate-400 hover:text-slate-200 border border-slate-800"
                            }`}
                          >
                            {t.key}
                          </button>
                        );
                      })}
                    </div>

                    {activeChartTab !== "Options Chain" && activeChartTab !== "Heatmap" && (
                      <div className="flex items-center gap-1 bg-[#050b18] p-1 rounded-lg border border-slate-800">
                        {INTERVALS.map((iv) => (
                          <button
                            key={iv}
                            onClick={() => setIntervalVal(iv)}
                            className={`px-2.5 py-1 rounded text-[11px] font-mono font-semibold transition cursor-pointer ${
                              interval === iv
                                ? "bg-blue-600/40 text-cyan-200 border border-cyan-400/35"
                                : "text-slate-400 hover:text-white"
                            }`}
                          >
                            {iv}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {activeChartTab === "Options Chain" ? (
                    <OptionChainPanel
                      initialSymbol={chartSymbol}
                      onTradeOption={(loadedSig) => {
                        userPinnedSignalRef.current = true;
                        setSignal(loadedSig);
                        setToast(`Loaded ${loadedSig.instrument} into Signal Ticket.`);
                      }}
                    />
                  ) : chartLoading ? (
                    <div className="h-[360px] flex items-center justify-center text-cyan-300 text-xs gap-2 bg-[#070f1f] rounded-xl border border-cyan-500/15">
                      <Loader2 className="h-5 w-5 animate-spin" /> Loading live NSE market feed...
                    </div>
                  ) : activeChartTab === "Heatmap" ? (
                    <div className="h-[360px] overflow-auto rounded-xl border border-cyan-500/15 bg-[#070f1f] p-3">
                      <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-2">
                        {heatmap.map((h) => {
                          const pos = h.change_pct >= 0;
                          return (
                            <button
                              key={h.symbol}
                              onClick={() => {
                                setChartSymbol(h.symbol);
                                setActiveChartTab("NIFTY 50");
                                void handleRunAnalysis(`Deep analyse ${h.display_symbol} and generate trade signal.`, h.symbol, true);
                              }}
                              className={`p-2.5 rounded-xl border text-left transition cursor-pointer ${
                                pos
                                  ? "bg-emerald-500/15 border-emerald-500/35 hover:border-emerald-400"
                                  : "bg-rose-500/15 border-rose-500/35 hover:border-rose-400"
                              }`}
                            >
                              <div className="text-xs font-bold text-white">{h.display_symbol}</div>
                              <div className="text-[10px] text-slate-400 truncate">{h.sector}</div>
                              <div className="mt-1.5 flex items-center justify-between font-mono text-xs">
                                <span className="text-slate-200">{h.price_inr}</span>
                                <span className={pos ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                                  {pos ? "+" : ""}
                                  {h.change_pct}%
                                </span>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ) : (
                    <CandlestickChart
                      candles={candlesData?.candles || []}
                      symbolLabel={`${candlesData?.display_symbol || activeChartTab} • ₹${
                        candlesData?.spot?.toLocaleString("en-IN") || "--"
                      } (${(candlesData?.change_pct ?? 0) >= 0 ? "+" : ""}${candlesData?.change_pct ?? 0}%)`}
                    />
                  )}
                </div>

                {/* RIGHT / DYNAMIC ACTIVE SIGNAL CARD */}
                <div className={`${activeChartTab === "Options Chain" ? "xl:col-span-12" : "xl:col-span-4"} neon-card-glow rounded-2xl p-5 flex flex-col justify-between gap-4`}>
                  <div className="space-y-3.5">
                    <div className="flex items-center justify-between">
                      <span
                        className={`px-3 py-1 rounded-full text-xs font-bold tracking-wide border ${
                          (signal?.signal || "").includes("SELL")
                            ? "bg-rose-500/20 text-rose-300 border-rose-400/40"
                            : (signal?.signal || "").includes("HOLD")
                            ? "bg-amber-500/20 text-amber-300 border-amber-400/40"
                            : "bg-emerald-500/20 text-emerald-300 border-emerald-400/40 shadow-[0_0_16px_rgba(16,185,129,0.2)]"
                        }`}
                      >
                        {signal?.signal || "SCANNING NSE..."}
                      </span>
                      <div className="text-right">
                        <span className="text-[10px] text-slate-400 block">11-Agent Consensus</span>
                        <span className="text-lg font-bold font-mono text-cyan-300">
                          {signal ? `${signal.confidence}%` : "--"}
                        </span>
                      </div>
                    </div>

                    <div className="rounded-xl bg-[#060d1c] border border-cyan-500/25 p-3.5 flex items-center justify-between gap-2">
                      <div>
                        <span className="text-[11px] text-slate-400 block">
                          {signal?.instrument_mode || "Dynamic Setup"} Target Instrument
                        </span>
                        <span className="text-lg font-bold text-white tracking-tight">
                          {signal?.instrument || "Select any stock or run CEO cycle"}
                        </span>
                      </div>
                      <span className="text-[11px] font-mono px-2 py-1 rounded bg-cyan-500/15 text-cyan-300 shrink-0">
                        Spot {signal?.spot_inr || "--"}
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-2 gap-2.5 text-xs">
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-3">
                        <span className="text-slate-400 block text-[11px]">Entry Price</span>
                        <span className="text-base font-bold font-mono text-white">{signal?.entry_inr || "--"}</span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-3">
                        <span className="text-slate-400 block text-[11px]">Stop Loss</span>
                        <span className="text-base font-bold font-mono text-rose-400">{signal?.stop_loss_inr || "--"}</span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-3">
                        <span className="text-slate-400 block text-[11px]">Target 1</span>
                        <span className="text-base font-bold font-mono text-emerald-400">{signal?.target1_inr || "--"}</span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-3">
                        <span className="text-slate-400 block text-[11px]">Target 2</span>
                        <span className="text-base font-bold font-mono text-emerald-300">{signal?.target2_inr || "--"}</span>
                      </div>
                    </div>

                    <div className="flex items-center justify-between text-xs px-3 py-2.5 rounded-xl bg-slate-900/60 border border-slate-800">
                      <span className="text-slate-400">1% Max Risk Size &amp; Capital</span>
                      <span className="font-mono font-bold text-white">
                        {signal
                          ? `${signal.qty} qty (${signal.lots}x${signal.lot_size} • ${signal.capital_required_inr})`
                          : "--"}
                      </span>
                    </div>

                    {signal?.pcr !== undefined && (
                      <div className="flex items-center justify-between text-[11px] font-mono px-3 py-2 rounded-xl bg-slate-950/60 border border-slate-800/80 text-slate-300">
                        <span>PCR: {signal.pcr}</span>
                        <span>Max Pain: {signal.max_pain ?? "--"}</span>
                        <span>{signal.feed_status || "LIVE"} • {signal.expiry}</span>
                      </div>
                    )}
                    {signal?.rationale && (
                      <p className="text-[11px] text-slate-400 line-clamp-2">{signal.rationale}</p>
                    )}
                  </div>

                  <div className="space-y-2">
                    <button
                      disabled={!signal || signal.feed_status === "FEED_OFFLINE" || signal.entry <= 0}
                      onClick={() => setOrderModalOpen(true)}
                      className="w-full neon-btn py-3 rounded-xl text-sm font-semibold text-white flex items-center justify-center gap-2 disabled:opacity-50 transition cursor-pointer"
                    >
                      <ShieldCheck className="h-4 w-4" />
                      {signal?.feed_status === "FEED_OFFLINE" ? "Execution Blocked (FEED_OFFLINE)" : "Place Order (with Approval)"}
                    </button>
                    <p className="text-[10px] text-center text-slate-400 flex items-center justify-center gap-1">
                      <AlertTriangle className="h-3 w-3 text-amber-400" />
                      {tradingMode === "paper" ? "Paper Trading Safe Mode" : "Approval-Gated Mode"} • Live Broker Gate:{" "}
                      {brokerStatus?.enable_live_broker_orders ? "UNLOCKED" : "DISABLED"}
                    </p>
                  </div>
                </div>
              </section>

              {/* NSE FULL-UNIVERSE BEST STOCKS SCANNER DIRECTLY ON DASHBOARD */}
              <section className="neon-card rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                      <Radar className="h-4 w-4 text-cyan-400" /> NSE Full-Universe Best Stocks Scanner (200+ F&amp;O + NIFTY 500)
                    </h3>
                    <p className="text-[11px] text-slate-400">
                      Ranked live by 20D Breakout, Vol Surge, RSI Momentum, EMA 9/21 &amp; Angel One Exchange Quotes
                    </p>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <input
                      type="text"
                      value={scannerQuery}
                      onChange={(e) => setScannerQuery(e.target.value)}
                      placeholder="Search symbol, sector, pattern..."
                      className="px-3 py-1.5 rounded-xl bg-[#040812] border border-cyan-500/25 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-400"
                    />
                    <button
                      onClick={() => void loadFullUniverseScan()}
                      disabled={universeScanning}
                      className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/40 text-xs font-semibold text-cyan-200 flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                    >
                      {universeScanning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Radar className="h-3.5 w-3.5" />}
                      {universeScanning ? "Scanning NSE..." : "Refresh NSE Scanner"}
                    </button>
                  </div>
                </div>

                <div className="max-h-56 overflow-auto rounded-xl border border-slate-800 bg-[#040812]">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10px] text-slate-400 border-b border-slate-800 sticky top-0 bg-[#060d1c]">
                      <tr>
                        <th className="py-2 px-2.5">Rank</th>
                        <th className="py-2 px-2.5">Symbol</th>
                        <th className="py-2 px-2.5 text-right">LTP (₹)</th>
                        <th className="py-2 px-2.5 text-right">% Chg</th>
                        <th className="py-2 px-2.5 text-right">Vol Surge</th>
                        <th className="py-2 px-2.5 text-right">RSI</th>
                        <th className="py-2 px-2.5">Setup Pattern</th>
                        <th className="py-2 px-2.5 text-right">Conviction</th>
                        <th className="py-2 px-2.5 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {scannerTrades.slice(0, 15).map((row, idx) => (
                        <tr key={row.symbol} className="hover:bg-slate-900/55">
                          <td className="py-1.5 px-2.5 font-mono text-cyan-300">#{row.rank ?? idx + 1}</td>
                          <td className="py-1.5 px-2.5">
                            <span className="font-bold text-white">{row.display_symbol}</span>
                            <span className="ml-1.5 text-[10px] text-slate-500">{row.sector}</span>
                          </td>
                          <td className="py-1.5 px-2.5 text-right font-mono text-white">{row.price_inr}</td>
                          <td className={`py-1.5 px-2.5 text-right font-mono font-semibold ${row.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                            {row.change_pct >= 0 ? "+" : ""}
                            {row.change_pct}%
                          </td>
                          <td className="py-1.5 px-2.5 text-right font-mono text-amber-300">{row.rel_vol}x</td>
                          <td className="py-1.5 px-2.5 text-right font-mono text-slate-300">{row.rsi}</td>
                          <td className="py-1.5 px-2.5">
                            <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 text-[10px]">
                              {row.setup_pattern || row.setups.slice(0, 2).join(", ")}
                            </span>
                          </td>
                          <td className="py-1.5 px-2.5 text-right font-mono font-bold text-emerald-300">
                            {row.conviction ?? row.score}%
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            <button
                              type="button"
                              onClick={() => {
                                const msg = `Deep analyse ${row.display_symbol} and generate trade signal.`;
                                setPrompt(msg);
                                setActiveChartTab(row.display_symbol);
                                setChartSymbol(row.symbol);
                                void handleRunAnalysis(msg, row.symbol, true);
                              }}
                              className="px-2 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/35 text-cyan-200 text-[10px] font-semibold cursor-pointer whitespace-nowrap"
                            >
                              Analyze with 11 Agents
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {/* COMPLETE MULTI-STOCK SIGNAL FEED & LIVE HANDOFF CONSOLE */}
              <section className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                {/* Complete Multi-Stock Signal Feed & Trade Queue */}
                <div className="xl:col-span-6 neon-card rounded-2xl p-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Radar className="h-4 w-4 text-cyan-400" />
                      <h3 className="text-sm font-semibold text-white">Autonomous Trade Queue &amp; Signal Feed</h3>
                    </div>
                    <div className="flex items-center gap-1 text-[10px]">
                      {(["ALL", "ACTIONABLE", "FNO", "EQUITY"] as const).map((tab) => (
                        <button
                          key={tab}
                          type="button"
                          onClick={() => setFeedFilter(tab)}
                          className={`px-2 py-0.5 rounded-md font-semibold cursor-pointer ${
                            feedFilter === tab
                              ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                              : "bg-slate-900 text-slate-400 hover:text-white"
                          }`}
                        >
                          {tab === "ALL" ? "All" : tab === "ACTIONABLE" ? "Actionable >= 68%" : tab === "FNO" ? "F&O" : "Equity"}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="h-48 overflow-y-auto rounded-xl bg-[#040812] border border-slate-800/90">
                    <table className="w-full text-[11px] text-left">
                      <thead className="text-[10px] text-slate-400 border-b border-slate-800 sticky top-0 bg-[#060d1c]">
                        <tr>
                          <th className="py-1.5 px-2.5">Instrument</th>
                          <th className="py-1.5 px-2">Mode</th>
                          <th className="py-1.5 px-2 text-right">Conv</th>
                          <th className="py-1.5 px-2 text-right">Entry / T1</th>
                          <th className="py-1.5 px-2">Badge</th>
                          <th className="py-1.5 px-2 text-right">Trade</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {filteredSignals.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-6 text-center text-slate-500">
                              No signals match filter — click Run CEO Cycle to populate multi-stock signals.
                            </td>
                          </tr>
                        ) : (
                          filteredSignals.map((q) => {
                            const badge = q.action_badge || q.status;
                            const isSell = badge.includes("SELL") || q.direction === "BEARISH";
                            const isAct = badge.includes("ACTIONABLE") || q.status.includes("EXECUTED");
                            return (
                              <tr
                                key={q.id}
                                onClick={() => {
                                  if (q.signal) {
                                    userPinnedSignalRef.current = true;
                                    setSignal(q.signal);
                                    setChartSymbol(q.symbol);
                                    setActiveChartTab(
                                      q.symbol === "^NSEI"
                                        ? "NIFTY 50"
                                        : q.symbol === "^NSEBANK"
                                        ? "BANKNIFTY"
                                        : q.symbol === "NIFTY_FIN_SERVICE.NS"
                                        ? "FINNIFTY"
                                        : q.display_symbol
                                    );
                                  }
                                }}
                                className="hover:bg-slate-900/60 cursor-pointer"
                              >
                                <td className="py-1.5 px-2.5">
                                  <div className="font-semibold text-white">{q.instrument}</div>
                                  <div className="text-[10px] text-slate-500">{q.setup_pattern || q.timestamp_ist}</div>
                                </td>
                                <td className="py-1.5 px-2 text-cyan-300 font-mono">{q.instrument_mode}</td>
                                <td className="py-1.5 px-2 text-right font-mono font-bold text-emerald-300">
                                  {q.conviction}%
                                </td>
                                <td className="py-1.5 px-2 text-right font-mono text-slate-200">
                                  {q.entry_inr} → {q.target1_inr}
                                </td>
                                <td className="py-1.5 px-2">
                                  <span
                                    className={`px-1.5 py-0.5 rounded text-[9px] font-bold whitespace-nowrap ${
                                      q.status.includes("EXECUTED")
                                        ? "bg-cyan-500/20 text-cyan-300"
                                        : isAct
                                        ? isSell
                                          ? "bg-rose-500/20 text-rose-300"
                                          : "bg-emerald-500/20 text-emerald-300"
                                        : "bg-slate-800 text-slate-300"
                                    }`}
                                  >
                                    {q.status.includes("EXECUTED") ? "EXECUTED" : badge}
                                  </span>
                                </td>
                                <td className="py-1.5 px-2 text-right">
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      if (q.signal) void handleQuickPaperTrade(q.signal);
                                    }}
                                    className="px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/35 text-emerald-300 text-[10px] font-semibold cursor-pointer whitespace-nowrap"
                                  >
                                    Paper Trade
                                  </button>
                                </td>
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Live Agent Handoff Console */}
                <div className="xl:col-span-6 neon-card rounded-2xl p-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Terminal className="h-4 w-4 text-cyan-400" />
                      <h3 className="text-sm font-semibold text-white">Agent Handoff Console (Live IST Stream)</h3>
                    </div>
                    <span className="text-[11px] font-mono text-slate-400">
                      {autoPilot?.enabled ? `Auto-Pilot ON (${autoPilot.interval_minutes}m)` : "CEO 24x7 + Sequential Pipeline"}
                    </span>
                  </div>
                  <div className="h-48 overflow-y-auto rounded-xl bg-[#040812] border border-slate-800/90 p-3 font-mono text-[11px] space-y-1">
                    {handoffLogs.length === 0 ? (
                      <div className="text-slate-500">Waiting for sequential 11-agent pipeline handoff logs...</div>
                    ) : (
                      handoffLogs.map((log, i) => (
                        <div key={i} className="flex flex-wrap items-start gap-2 leading-relaxed">
                          <span className="text-slate-500 shrink-0">[{log.timestamp_ist}]</span>
                          <span className="text-cyan-400 font-semibold shrink-0">{log.agent}</span>
                          <span
                            className={`shrink-0 ${
                              log.status === "Completed"
                                ? "text-emerald-400"
                                : log.status === "Failed"
                                ? "text-rose-400"
                                : "text-amber-300"
                            }`}
                          >
                            ({log.latency} • {log.confidence}%)
                          </span>
                          <span className="text-slate-300">{log.message}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </section>

              {/* LIVE P&L, POSITIONS & AI ASSISTANT BOTTOM GRID */}
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-4 neon-card rounded-2xl p-4 flex flex-col justify-between h-[330px]">
                  <div>
                    <div className="flex items-center justify-between mb-2.5">
                      <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                        <Activity className="h-4 w-4 text-emerald-400" /> Live P&amp;L &amp; Portfolio
                      </h3>
                      <span className="text-[11px] font-mono text-cyan-300">
                        {performance?.capital_inr || "₹5,00,000"}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 mb-2 text-xs">
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2">
                        <span className="text-[10px] text-slate-400 block">Net Realized P&amp;L (0.05% slip)</span>
                        <span className={`text-sm font-bold font-mono ${(performance?.realized_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                          {performance?.realized_pnl_inr || "₹0.00"}
                        </span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2">
                        <span className="text-[10px] text-slate-400 block">Unrealized Live MTM</span>
                        <span className={`text-sm font-bold font-mono ${(performance?.unrealized_pnl ?? 0) >= 0 ? "text-emerald-300" : "text-rose-400"}`}>
                          {performance?.unrealized_pnl_inr || "₹0.00"}
                        </span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2">
                        <span className="text-[10px] text-slate-400 block">Win Rate • Max DD</span>
                        <span className="text-sm font-bold font-mono text-emerald-400">
                          {performance ? `${performance.win_rate_pct}% • ${performance.max_drawdown_pct}%` : "--"}
                        </span>
                      </div>
                      <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2">
                        <span className="text-[10px] text-slate-400 block">Trades (Open / Total)</span>
                        <span className="text-sm font-bold font-mono text-white">
                          {performance ? `${performance.open_count ?? 0} / ${performance.total_trades ?? 0}` : "--"}
                        </span>
                      </div>
                    </div>
                  </div>
                  <EquityCurveChart points={performance?.equity_curve || []} />
                </div>

                <div className="lg:col-span-5 neon-card rounded-2xl p-4 flex flex-col h-[330px]">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                    <h3 className="text-sm font-semibold text-white">Open Positions &amp; Trade Book</h3>
                    <div className="flex items-center gap-1 text-[10px]">
                      <button
                        type="button"
                        onClick={() => setPnlTab("PAPER")}
                        className={`px-2 py-0.5 rounded font-semibold cursor-pointer ${
                          pnlTab === "PAPER"
                            ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                            : "bg-slate-900 text-slate-400"
                        }`}
                      >
                        Paper Positions ({performance?.open_count ?? 0})
                      </button>
                      <button
                        type="button"
                        onClick={() => setPnlTab("ANGELONE")}
                        className={`px-2 py-0.5 rounded font-semibold cursor-pointer ${
                          pnlTab === "ANGELONE"
                            ? "bg-cyan-500/25 text-cyan-200 border border-cyan-400/40"
                            : "bg-slate-900 text-slate-400"
                        }`}
                      >
                        Angel One ({(performance?.broker_positions?.length ?? 0) + (performance?.broker_holdings?.length ?? 0)})
                      </button>
                    </div>
                  </div>
                  <div className="flex-1 overflow-auto">
                    {pnlTab === "PAPER" ? (
                      <table className="w-full text-[11px] text-left">
                        <thead className="text-[10px] text-slate-400 border-b border-slate-800 sticky top-0 bg-[#0a1326]">
                          <tr>
                            <th className="py-1.5 pr-2">Instrument</th>
                            <th className="py-1.5 pr-2 text-right">Qty</th>
                            <th className="py-1.5 pr-2 text-right">Entry / LTP</th>
                            <th className="py-1.5 pr-2 text-right">MTM P&amp;L</th>
                            <th className="py-1.5 text-right">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/70">
                          {(performance?.recent_trades || []).map((t) => {
                            const isOpen = t.status.includes("OPEN");
                            return (
                              <tr key={t.id} className="hover:bg-slate-900/50">
                                <td className="py-1.5 pr-2">
                                  <div className="font-medium text-white truncate max-w-[130px]">{t.instrument}</div>
                                  <div className="text-[10px] text-slate-500">{t.time} • {t.type}</div>
                                </td>
                                <td className="py-1.5 pr-2 text-right font-mono text-slate-300">{t.qty}</td>
                                <td className="py-1.5 pr-2 text-right font-mono text-slate-300">
                                  ₹{t.entry.toFixed(1)} / ₹{(t.current_ltp ?? t.entry).toFixed(1)}
                                </td>
                                <td
                                  className={`py-1.5 pr-2 text-right font-mono font-semibold ${
                                    t.pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                                  }`}
                                >
                                  {t.pnl >= 0 ? "+" : ""}₹{t.pnl.toLocaleString("en-IN", { minimumFractionDigits: 1 })}
                                </td>
                                <td className="py-1.5 text-right">
                                  {isOpen ? (
                                    <button
                                      type="button"
                                      onClick={() => void handleClosePaperPosition(t.id)}
                                      className="px-2 py-0.5 rounded bg-rose-500/20 hover:bg-rose-500/35 border border-rose-500/35 text-rose-300 text-[10px] font-semibold cursor-pointer"
                                    >
                                      Close Position
                                    </button>
                                  ) : (
                                    <span className="text-[10px] text-slate-500">CLOSED</span>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    ) : (
                      <div className="space-y-2 text-xs">
                        {!performance?.broker_connected ? (
                          <div className="p-4 text-center text-slate-400">
                            Connect Angel One in Settings to inspect live broker positions &amp; holdings.
                          </div>
                        ) : (performance.broker_positions?.length || 0) === 0 &&
                          (performance.broker_holdings?.length || 0) === 0 ? (
                          <div className="p-4 text-center text-slate-400">
                            Angel One Connected ({brokerStatus?.profile_name || "SmartAPI"}) — 0 open live positions &amp; 0 holdings.
                          </div>
                        ) : (
                          <>
                            {(performance.broker_positions || []).map((p, idx) => (
                              <div key={idx} className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 flex justify-between font-mono">
                                <span className="text-white">{String(p.tradingsymbol || "POS")}</span>
                                <span className="text-cyan-300">Qty: {String(p.netqty || 0)} | P&amp;L: ₹{String(p.pnl || 0)}</span>
                              </div>
                            ))}
                            {(performance.broker_holdings || []).map((h, idx) => (
                              <div key={idx} className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 flex justify-between font-mono">
                                <span className="text-white">{String(h.tradingsymbol || "HOLDING")}</span>
                                <span className="text-emerald-300">Qty: {String(h.quantity || 0)} | LTP: ₹{String(h.ltp || 0)}</span>
                              </div>
                            ))}
                          </>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                <div className="lg:col-span-3">{chatCard}</div>
              </section>
            </>
          )}
        </main>
      </div>

      {/* MODALS */}
      <AgentModal agent={selectedAgent} onClose={() => setSelectedAgent(null)} />
      <OrderApprovalModal
        open={orderModalOpen}
        signal={signal}
        tradingMode={tradingMode}
        onClose={() => setOrderModalOpen(false)}
        onOrderSuccess={(msg) => {
          setToast(msg);
          void loadCeoAndTelemetry();
        }}
      />
    </div>
  );
}
