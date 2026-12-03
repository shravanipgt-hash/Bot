import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PAAVAN ALGO — AI Trading Intelligence (NSE/BSE)",
  description:
    "Institutional Indian NSE/BSE Equities & F&O Trading Terminal powered by 11 AI Day Trader Skills (INR, IST).",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark h-full antialiased">
      <body className="min-h-full bg-[#050a14] text-slate-100 selection:bg-cyan-500/30 selection:text-cyan-200">
        {children}
      </body>
    </html>
  );
}
