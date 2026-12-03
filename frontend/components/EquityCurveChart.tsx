"use client";

import React, { useEffect, useRef } from "react";
import { AreaSeries, ColorType, UTCTimestamp, createChart } from "lightweight-charts";

interface Props {
  points: { label: string; value: number }[];
}

export default function EquityCurveChart({ points }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !points.length) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height: el.clientHeight || 130,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#64748b",
        fontSize: 10,
      },
      grid: {
        vertLines: { visible: false },
        horzLines: { color: "rgba(16, 185, 129, 0.08)" },
      },
      rightPriceScale: {
        borderVisible: false,
        scaleMargins: { top: 0.15, bottom: 0.1 },
      },
      timeScale: {
        visible: false,
        borderVisible: false,
      },
      handleScroll: false,
      handleScale: false,
    });

    const area = chart.addSeries(AreaSeries, {
      lineColor: "#10b981",
      topColor: "rgba(16, 185, 129, 0.35)",
      bottomColor: "rgba(16, 185, 129, 0.02)",
      lineWidth: 2,
      priceLineVisible: false,
    });

    const baseTs = Math.floor(Date.now() / 1000) - points.length * 86400;
    area.setData(
      points.map((pt, idx) => ({
        time: (baseTs + idx * 86400) as UTCTimestamp,
        value: pt.value,
      }))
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
  }, [points]);

  return <div ref={containerRef} className="w-full h-[130px]" />;
}
