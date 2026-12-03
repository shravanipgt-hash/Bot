"use client";

import React, { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  UTCTimestamp,
  createChart,
} from "lightweight-charts";
import type { CandlePoint } from "@/lib/types";

interface Props {
  candles: CandlePoint[];
  symbolLabel: string;
}

export default function CandlestickChart({ candles, symbolLabel }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !candles.length) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height: el.clientHeight || 360,
      layout: {
        background: { type: ColorType.Solid, color: "#070f1f" },
        textColor: "#94a3b8",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(56, 189, 248, 0.07)" },
        horzLines: { color: "rgba(56, 189, 248, 0.07)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "rgba(0, 210, 255, 0.45)", width: 1, style: 2 },
        horzLine: { color: "rgba(0, 210, 255, 0.45)", width: 1, style: 2 },
      },
      rightPriceScale: {
        borderColor: "rgba(56, 189, 248, 0.16)",
      },
      timeScale: {
        borderColor: "rgba(56, 189, 248, 0.16)",
        timeVisible: true,
        secondsVisible: false,
      },
      localization: {
        priceFormatter: (p: number) => `₹${p.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#10b981",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#34d399",
      wickDownColor: "#f87171",
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });

    const ema9Series = chart.addSeries(LineSeries, {
      color: "#00d2ff",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const ema21Series = chart.addSeries(LineSeries, {
      color: "#f59e0b",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    candleSeries.setData(
      candles.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }))
    );

    volumeSeries.setData(
      candles.map((c) => ({
        time: c.time as UTCTimestamp,
        value: c.volume || 1000,
        color: c.close >= c.open ? "rgba(16, 185, 129, 0.28)" : "rgba(239, 68, 68, 0.28)",
      }))
    );

    ema9Series.setData(
      candles
        .filter((c) => c.ema9 !== null)
        .map((c) => ({ time: c.time as UTCTimestamp, value: c.ema9 as number }))
    );

    ema21Series.setData(
      candles
        .filter((c) => c.ema21 !== null)
        .map((c) => ({ time: c.time as UTCTimestamp, value: c.ema21 as number }))
    );

    chart.timeScale().fitContent();

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect;
        if (width > 0 && height > 0) {
          chart.applyOptions({ width, height });
        }
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [candles, symbolLabel]);

  return (
    <div className="relative h-[360px] w-full rounded-xl overflow-hidden border border-cyan-500/15 bg-[#070f1f]">
      <div className="absolute top-2.5 left-3 z-10 flex items-center gap-3 text-[11px] pointer-events-none">
        <span className="font-semibold text-slate-200">{symbolLabel}</span>
        <span className="flex items-center gap-1 text-cyan-400">
          <span className="inline-block w-2.5 h-0.5 bg-cyan-400" /> EMA 9
        </span>
        <span className="flex items-center gap-1 text-amber-400">
          <span className="inline-block w-2.5 h-0.5 bg-amber-400" /> EMA 21
        </span>
      </div>
      <div ref={containerRef} className="w-full h-full" />
    </div>
  );
}
