"""Shared Indian NSE/BSE market utilities: IST timezone, NSE holidays, symbol mapping,
INR formatting, quantitative technical indicators, Black-Scholes Greeks, and live feeds."""

from __future__ import annotations

import datetime as _dt
import gzip
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

IST_OFFSET = _dt.timedelta(hours=5, minutes=30)
IST_TZ = _dt.timezone(IST_OFFSET, name="IST")
EPOCH = _dt.datetime(1970, 1, 1)

NSE_OPEN = _dt.time(9, 15)
NSE_CLOSE = _dt.time(15, 30)
NSE_OPEN_MIN = 9 * 60 + 15
NSE_CLOSE_MIN = 15 * 60 + 30
NSE_SESSION_BARS = 75  # 09:15 to 15:30 IST in 5m bars

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
YAHOO_HOSTS = ("query2.finance.yahoo.com", "query1.finance.yahoo.com")

NSE_HOLIDAYS: Dict[str, str] = {
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-08": "Diwali Laxmi Pujan",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day",
    "2027-03-22": "Holi",
    "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2027-05-01": "Maharashtra Day",
    "2027-08-15": "Independence Day",
    "2027-10-02": "Mahatma Gandhi Jayanti",
    "2027-12-25": "Christmas",
}
CALENDAR_YEARS = (2026, 2027)

INDEX_ALIASES: Dict[str, str] = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY 50": "^NSEI",
    "NIFTY_50": "^NSEI",
    "^NSEI": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "BANK NIFTY": "^NSEBANK",
    "NIFTYBANK": "^NSEBANK",
    "NIFTY BANK": "^NSEBANK",
    "^NSEBANK": "^NSEBANK",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "NIFTYFIN": "NIFTY_FIN_SERVICE.NS",
    "NIFTY FIN SERVICE": "NIFTY_FIN_SERVICE.NS",
    "NIFTY_FIN_SERVICE.NS": "NIFTY_FIN_SERVICE.NS",
    "^CNXFIN": "NIFTY_FIN_SERVICE.NS",
    "MIDCPNIFTY": "^NSEMDCP50",
    "NIFTY MIDCAP SELECT": "^NSEMDCP50",
    "^NSEMDCP50": "^NSEMDCP50",
    "INDIAVIX": "^INDIAVIX",
    "INDIA VIX": "^INDIAVIX",
    "^INDIAVIX": "^INDIAVIX",
    "SENSEX": "^BSESN",
    "^BSESN": "^BSESN",
}

DISPLAY_NAMES: Dict[str, str] = {
    "^NSEI": "NIFTY 50",
    "^NSEBANK": "BANKNIFTY",
    "NIFTY_FIN_SERVICE.NS": "FINNIFTY",
    "^CNXFIN": "FINNIFTY",
    "^NSEMDCP50": "MIDCPNIFTY",
    "^INDIAVIX": "INDIA VIX",
    "^BSESN": "SENSEX",
}

# Accurate current NSE 2026 F&O lot sizes
LOT_SIZES: Dict[str, int] = {
    "^NSEI": 65,
    "NIFTY": 65,
    "NIFTY 50": 65,
    "^NSEBANK": 30,
    "BANKNIFTY": 30,
    "NIFTY_FIN_SERVICE.NS": 60,
    "FINNIFTY": 60,
    "^NSEMDCP50": 120,
    "MIDCPNIFTY": 120,
}

STRIKE_STEPS: Dict[str, int] = {
    "^NSEI": 50,
    "NIFTY": 50,
    "^NSEBANK": 100,
    "BANKNIFTY": 100,
    "NIFTY_FIN_SERVICE.NS": 50,
    "FINNIFTY": 50,
    "^NSEMDCP50": 25,
    "MIDCPNIFTY": 25,
}

NIFTY50_UNIVERSE: List[Tuple[str, str, str]] = [
    ("RELIANCE.NS", "Reliance Industries Ltd", "Energy"),
    ("TCS.NS", "Tata Consultancy Services Ltd", "IT"),
    ("HDFCBANK.NS", "HDFC Bank Ltd", "Banking"),
    ("ICICIBANK.NS", "ICICI Bank Ltd", "Banking"),
    ("BHARTIARTL.NS", "Bharti Airtel Ltd", "Telecom"),
    ("SBIN.NS", "State Bank of India", "Banking"),
    ("INFY.NS", "Infosys Ltd", "IT"),
    ("LICI.NS", "Life Insurance Corporation of India", "Financials"),
    ("ITC.NS", "ITC Ltd", "FMCG"),
    ("HINDUNILVR.NS", "Hindustan Unilever Ltd", "FMCG"),
    ("LT.NS", "Larsen & Toubro Ltd", "Infrastructure"),
    ("BAJFINANCE.NS", "Bajaj Finance Ltd", "Financials"),
    ("HCLTECH.NS", "HCL Technologies Ltd", "IT"),
    ("MARUTI.NS", "Maruti Suzuki India Ltd", "Auto"),
    ("SUNPHARMA.NS", "Sun Pharmaceutical Industries Ltd", "Pharma"),
    ("AXISBANK.NS", "Axis Bank Ltd", "Banking"),
    ("KOTAKBANK.NS", "Kotak Mahindra Bank Ltd", "Banking"),
    ("M&M.NS", "Mahindra & Mahindra Ltd", "Auto"),
    ("NTPC.NS", "NTPC Ltd", "Power"),
    ("ONGC.NS", "Oil & Natural Gas Corporation Ltd", "Energy"),
    ("ULTRACEMCO.NS", "UltraTech Cement Ltd", "Materials"),
    ("TITAN.NS", "Titan Company Ltd", "Consumer"),
    ("WIPRO.NS", "Wipro Ltd", "IT"),
    ("POWERGRID.NS", "Power Grid Corporation of India Ltd", "Power"),
    ("ADANIENT.NS", "Adani Enterprises Ltd", "Conglomerate"),
    ("ADANIPORTS.NS", "Adani Ports and SEZ Ltd", "Infrastructure"),
    ("ASIANPAINT.NS", "Asian Paints Ltd", "Consumer"),
    ("BAJAJFINSV.NS", "Bajaj Finserv Ltd", "Financials"),
    ("COALINDIA.NS", "Coal India Ltd", "Metals"),
    ("JSWSTEEL.NS", "JSW Steel Ltd", "Metals"),
    ("TATASTEEL.NS", "Tata Steel Ltd", "Metals"),
    ("TECHM.NS", "Tech Mahindra Ltd", "IT"),
    ("HINDALCO.NS", "Hindalco Industries Ltd", "Metals"),
    ("NESTLEIND.NS", "Nestle India Ltd", "FMCG"),
    ("CIPLA.NS", "Cipla Ltd", "Pharma"),
    ("DRREDDY.NS", "Dr. Reddy's Laboratories Ltd", "Pharma"),
    ("GRASIM.NS", "Grasim Industries Ltd", "Materials"),
    ("EICHERMOT.NS", "Eicher Motors Ltd", "Auto"),
    ("BAJAJ-AUTO.NS", "Bajaj Auto Ltd", "Auto"),
    ("INDUSINDBK.NS", "IndusInd Bank Ltd", "Banking"),
    ("TATACONSUM.NS", "Tata Consumer Products Ltd", "FMCG"),
    ("APOLLOHOSP.NS", "Apollo Hospitals Enterprise Ltd", "Pharma"),
    ("SBILIFE.NS", "SBI Life Insurance Company Ltd", "Financials"),
    ("HDFCLIFE.NS", "HDFC Life Insurance Company Ltd", "Financials"),
    ("BPCL.NS", "Bharat Petroleum Corporation Ltd", "Energy"),
    ("HEROMOTOCO.NS", "Hero MotoCorp Ltd", "Auto"),
    ("TRENT.NS", "Trent Ltd", "Consumer"),
    ("BEL.NS", "Bharat Electronics Ltd", "Defence"),
    ("SHRIRAMFIN.NS", "Shriram Finance Ltd", "Financials"),
    ("HAL.NS", "Hindustan Aeronautics Ltd", "Defence"),
    # Expanded NSE F&O + NIFTY Next 50 / NIFTY 200 Liquid Universe
    ("ETERNAL.NS", "Eternal Ltd (Zomato)", "Tech"),
    ("JIOFIN.NS", "Jio Financial Services Ltd", "Financials"),
    ("TATAPOWER.NS", "Tata Power Company Ltd", "Power"),
    ("VBL.NS", "Varun Beverages Ltd", "FMCG"),
    ("DLF.NS", "DLF Ltd", "Realty"),
    ("SIEMENS.NS", "Siemens Ltd", "Capital Goods"),
    ("ABB.NS", "ABB India Ltd", "Capital Goods"),
    ("INDIGO.NS", "InterGlobe Aviation Ltd", "Aviation"),
    ("PFC.NS", "Power Finance Corporation Ltd", "Financials"),
    ("RECLTD.NS", "REC Ltd", "Financials"),
    ("BANKBARODA.NS", "Bank of Baroda", "Banking"),
    ("PNB.NS", "Punjab National Bank", "Banking"),
    ("CANBK.NS", "Canara Bank", "Banking"),
    ("CHOLAFIN.NS", "Cholamandalam Investment", "Financials"),
    ("GAIL.NS", "GAIL (India) Ltd", "Energy"),
    ("IOC.NS", "Indian Oil Corporation Ltd", "Energy"),
    ("VEDL.NS", "Vedanta Ltd", "Metals"),
    ("AMBUJACEM.NS", "Ambuja Cements Ltd", "Materials"),
    ("TVSMOTOR.NS", "TVS Motor Company Ltd", "Auto"),
    ("MOTHERSON.NS", "Samvardhana Motherson Ltd", "Auto"),
    ("HAVELLS.NS", "Havells India Ltd", "Consumer"),
    ("PIDILITIND.NS", "Pidilite Industries Ltd", "Materials"),
    ("GODREJCP.NS", "Godrej Consumer Products Ltd", "FMCG"),
    ("DABUR.NS", "Dabur India Ltd", "FMCG"),
    ("MARICO.NS", "Marico Ltd", "FMCG"),
    ("ICICIPRULI.NS", "ICICI Prudential Life", "Financials"),
    ("ICICIGI.NS", "ICICI Lombard General Insurance", "Financials"),
    ("NAUKRI.NS", "Info Edge (India) Ltd", "Tech"),
    ("PERSISTENT.NS", "Persistent Systems Ltd", "IT"),
    ("COFORGE.NS", "Coforge Ltd", "IT"),
    ("KPITTECH.NS", "KPIT Technologies Ltd", "IT"),
    ("MPHASIS.NS", "Mphasis Ltd", "IT"),
    ("DIXON.NS", "Dixon Technologies (India) Ltd", "Consumer"),
    ("POLYCAB.NS", "Polycab India Ltd", "Capital Goods"),
    ("CUMMINSIND.NS", "Cummins India Ltd", "Capital Goods"),
    ("BHEL.NS", "Bharat Heavy Electricals Ltd", "Capital Goods"),
    ("MAZDOCK.NS", "Mazagon Dock Shipbuilders Ltd", "Defence"),
    ("COCHINSHIP.NS", "Cochin Shipyard Ltd", "Defence"),
    ("IRCTC.NS", "Indian Railway Catering & Tourism", "Travel"),
    ("RVNL.NS", "Rail Vikas Nigam Ltd", "Infrastructure"),
    ("IRFC.NS", "Indian Railway Finance Corp", "Financials"),
    ("CGPOWER.NS", "CG Power and Industrial Solutions", "Capital Goods"),
    ("DMART.NS", "Avenue Supermarts Ltd", "Consumer"),
    ("COLPAL.NS", "Colgate-Palmolive (India) Ltd", "FMCG"),
    ("LUPIN.NS", "Lupin Ltd", "Pharma"),
    ("AUROPHARMA.NS", "Aurobindo Pharma Ltd", "Pharma"),
    ("DIVISLAB.NS", "Divi's Laboratories Ltd", "Pharma"),
    ("TORNTPHARM.NS", "Torrent Pharmaceuticals Ltd", "Pharma"),
    ("MAXHEALTH.NS", "Max Healthcare Institute Ltd", "Healthcare"),
    ("ZYDUSLIFE.NS", "Zydus Lifesciences Ltd", "Pharma"),
    ("JINDALSTEL.NS", "Jindal Steel & Power Ltd", "Metals"),
    ("SAIL.NS", "Steel Authority of India Ltd", "Metals"),
    ("NMDC.NS", "NMDC Ltd", "Metals"),
    ("FEDERALBNK.NS", "The Federal Bank Ltd", "Banking"),
    ("IDFCFIRSTB.NS", "IDFC First Bank Ltd", "Banking"),
    ("AUBANK.NS", "AU Small Finance Bank Ltd", "Banking"),
    ("MUTHOOTFIN.NS", "Muthoot Finance Ltd", "Financials"),
    ("MCX.NS", "Multi Commodity Exchange of India", "Financials"),
    ("BSE.NS", "BSE Ltd", "Financials"),
    ("CDSL.NS", "Central Depository Services", "Financials"),
    ("ANGELONE.NS", "Angel One Ltd", "Financials"),
    ("LODHA.NS", "Macrotech Developers Ltd", "Realty"),
    ("GODREJPROP.NS", "Godrej Properties Ltd", "Realty"),
    ("OBEROIRLTY.NS", "Oberoi Realty Ltd", "Realty"),
    ("ASHOKLEY.NS", "Ashok Leyland Ltd", "Auto"),
    ("BHARATFORG.NS", "Bharat Forge Ltd", "Auto"),
    ("BOSCHLTD.NS", "Bosch Ltd", "Auto"),
    ("MRF.NS", "MRF Ltd", "Auto"),
    ("SUZLON.NS", "Suzlon Energy Ltd", "Power"),
    ("NHPC.NS", "NHPC Ltd", "Power"),
    ("TORNTPOWER.NS", "Torrent Power Ltd", "Power"),
    ("JSWENERGY.NS", "JSW Energy Ltd", "Power"),
    ("ADANIGREEN.NS", "Adani Green Energy Ltd", "Power"),
    ("ADANIPOWER.NS", "Adani Power Ltd", "Power"),
    ("UNIONBANK.NS", "Union Bank of India", "Banking"),
    ("INDIANB.NS", "Indian Bank", "Banking"),
    ("BANKINDIA.NS", "Bank of India", "Banking"),
    ("PETRONET.NS", "Petronet LNG Ltd", "Energy"),
    ("IGL.NS", "Indraprastha Gas Ltd", "Energy"),
    ("MGL.NS", "Mahanagar Gas Ltd", "Energy"),
    ("TATACOMM.NS", "Tata Communications Ltd", "Telecom"),
    ("INDUSTOWER.NS", "Indus Towers Ltd", "Telecom"),
    ("IDEA.NS", "Vodafone Idea Ltd", "Telecom"),
    ("PAGEIND.NS", "Page Industries Ltd", "Consumer"),
    ("VOLTAS.NS", "Voltas Ltd", "Consumer"),
    ("UBL.NS", "United Breweries Ltd", "FMCG"),
    ("UNITDSPR.NS", "United Spirits Ltd", "FMCG"),
    ("SRF.NS", "SRF Ltd", "Materials"),
    ("PIIND.NS", "PI Industries Ltd", "Materials"),
    ("UPL.NS", "UPL Ltd", "Materials"),
    ("CONCOR.NS", "Container Corporation of India", "Infrastructure"),
    ("GMRAIRPORT.NS", "GMR Airports Infrastructure Ltd", "Infrastructure"),
    ("TATATECH.NS", "Tata Technologies Ltd", "IT"),
    ("KPITTECH.NS", "KPIT Technologies Ltd", "IT"),
    ("OFSS.NS", "Oracle Financial Services Software", "IT"),
]


# ---------------------------------------------------------------- Time helpers (IST)

def to_ist(utc_dt: _dt.datetime) -> _dt.datetime:
    if utc_dt.tzinfo is not None:
        utc_dt = utc_dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return utc_dt + IST_OFFSET


def ist_to_utc(local_ist: _dt.datetime) -> _dt.datetime:
    if local_ist.tzinfo is not None:
        return local_ist.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return local_ist - IST_OFFSET


def utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, tzinfo=None)


def ist_now() -> _dt.datetime:
    return to_ist(utc_now())


def ts_to_ist(ts: int | float) -> _dt.datetime:
    return to_ist(EPOCH + _dt.timedelta(seconds=int(ts)))


def ist_iso(utc_dt: _dt.datetime) -> str:
    return to_ist(utc_dt).replace(microsecond=0).isoformat() + "+05:30"


def parse_now_ist(text: Optional[str]) -> _dt.datetime:
    if not text:
        return utc_now()
    t = str(text).strip()
    if t.upper().endswith(" IST"):
        t = t[:-4].strip()
    if re.match(r"^\d{1,2}:\d{2}$", t):
        t = f"{ist_now().date().isoformat()} {t.zfill(5)}"
    t = t.replace("Z", "+00:00")
    dt = _dt.datetime.fromisoformat(t)
    if dt.tzinfo is None:
        return ist_to_utc(dt)
    return dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)


def trading_day_nse(d: _dt.date) -> Tuple[bool, str]:
    if d.weekday() >= 5:
        return False, "weekend"
    holiday = NSE_HOLIDAYS.get(d.isoformat())
    if holiday:
        return False, f"NSE holiday: {holiday}"
    return True, ""


def session_nse(d: _dt.date) -> Optional[Tuple[_dt.time, _dt.time]]:
    ok, _ = trading_day_nse(d)
    if not ok:
        return None
    return NSE_OPEN, NSE_CLOSE


# ---------------------------------------------------------------- Symbol & INR helpers

def normalize_nse_symbol(sym: str) -> str:
    raw = (sym or "").strip().upper()
    if not raw:
        return "^NSEI"
    if raw in INDEX_ALIASES:
        return INDEX_ALIASES[raw]
    if raw.startswith("^") or raw.endswith(".NS") or raw.endswith(".BO"):
        return raw
    return f"{raw}.NS"


def bare_nse_symbol(sym: str) -> str:
    s = (sym or "").strip().upper()
    if s in DISPLAY_NAMES:
        return DISPLAY_NAMES[s]
    if s.endswith(".NS") or s.endswith(".BO"):
        return s[:-3]
    return s


def lot_size_for(sym: str) -> int:
    norm = normalize_nse_symbol(sym)
    return LOT_SIZES.get(norm, LOT_SIZES.get(sym.upper(), 1))


def strike_step_for(sym: str) -> int:
    norm = normalize_nse_symbol(sym)
    return STRIKE_STEPS.get(norm, STRIKE_STEPS.get(sym.upper(), 50))


def format_inr(amount: float, decimals: int = 2) -> str:
    if amount is None:
        return "₹0.00"
    neg = amount < 0
    val = abs(float(amount))
    if decimals == 0:
        digits = str(int(round(val)))
        frac = ""
    else:
        s = f"{val:.{decimals}f}"
        digits, frac = s.split(".")
    if len(digits) > 3:
        last3 = digits[-3:]
        rest = digits[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        whole_in = ",".join(reversed(groups)) + "," + last3
    else:
        whole_in = digits
    out = f"{whole_in}.{frac}" if frac else whole_in
    return f"-₹{out}" if neg else f"₹{out}"


# ---------------------------------------------------------------- Quantitative Math (Shared)

def compute_ema(values: List[float], period: int) -> List[Optional[float]]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out: List[Optional[float]] = []
    ema_val: Optional[float] = None
    for i, v in enumerate(values):
        if i + 1 < period:
            out.append(None)
        elif i + 1 == period:
            ema_val = sum(values[:period]) / period
            out.append(round(ema_val, 2))
        else:
            ema_val = (v * k) + (ema_val * (1 - k))  # type: ignore[operator]
            out.append(round(ema_val, 2))
    return out


def compute_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) < period + 1:
        return None
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
    return round(100.0 - 100.0 / (1.0 + ag / al), 2) if al else 100.0


def compute_atr(bars: List[Dict[str, float]], period: int = 14) -> Optional[float]:
    if not bars:
        return None
    trs: List[float] = []
    prev_c: Optional[float] = None
    for b in bars:
        h, l, c = float(b["h"]), float(b["l"]), float(b["c"])
        tr = h - l
        if prev_c is not None:
            tr = max(tr, abs(h - prev_c), abs(l - prev_c))
        trs.append(tr)
        prev_c = c
    use = trs[-period:]
    return round(sum(use) / len(use), 2) if use else None


def compute_vwap(bars: List[Dict[str, float]]) -> Optional[float]:
    num = 0.0
    den = 0.0
    for b in bars:
        typical = (float(b["h"]) + float(b["l"]) + float(b["c"])) / 3.0
        vol = float(b.get("v") or 1.0)
        if vol <= 0:
            vol = 1.0
        num += typical * vol
        den += vol
    return round(num / den, 2) if den > 0 else None


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def black_scholes_greeks(
    spot: float, strike: float, t_years: float, r: float, sigma: float, is_call: bool = True
) -> Dict[str, float]:
    """Compute Black-Scholes option price and full Greeks (Delta, Gamma, Theta/day, Vega/1%)."""
    t = max(t_years, 1.0 / 365.0)
    vol = max(sigma, 0.06)
    sqrt_t = math.sqrt(t)
    d1 = (math.log(spot / strike) + (r + 0.5 * vol * vol) * t) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    pdf_d1 = _norm_pdf(d1)
    if is_call:
        price = spot * _norm_cdf(d1) - strike * math.exp(-r * t) * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta = (-(spot * pdf_d1 * vol) / (2.0 * sqrt_t) - r * strike * math.exp(-r * t) * _norm_cdf(d2)) / 365.0
    else:
        price = strike * math.exp(-r * t) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        theta = (-(spot * pdf_d1 * vol) / (2.0 * sqrt_t) + r * strike * math.exp(-r * t) * _norm_cdf(-d2)) / 365.0
    gamma = pdf_d1 / (spot * vol * sqrt_t)
    vega = (spot * pdf_d1 * sqrt_t) / 100.0
    return {
        "price": round(max(price, 0.5), 2),
        "delta": round(delta, 4),
        "gamma": round(gamma, 6),
        "theta": round(theta, 2),
        "vega": round(vega, 2),
        "iv_pct": round(vol * 100.0, 2),
    }


# ---------------------------------------------------------------- Network / Market Data

def yahoo_chart_get(sym: str, rng: str = "1d", interval: str = "5m", timeout: int = 20) -> Dict[str, Any]:
    ysym = normalize_nse_symbol(sym)
    encoded = urllib.parse.quote(ysym, safe="")
    path = f"/v8/finance/chart/{encoded}?range={rng}&interval={interval}"
    last_err = "no response"
    for host in YAHOO_HOSTS:
        url = f"https://{host}{path}"
        for attempt in (0, 1):
            req = urllib.request.Request(
                url,
                headers={"User-Agent": DEFAULT_UA, "Accept": "application/json", "Accept-Encoding": "gzip"},
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    return json.loads(raw.decode("utf-8", "replace"))
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code}"
                if exc.code == 429 and attempt == 0:
                    time.sleep(2.0)
                    continue
                if exc.code >= 500 or exc.code == 429:
                    break
                try:
                    body = exc.read().decode("utf-8", "replace")
                    if body.strip().startswith("{"):
                        return json.loads(body)
                except Exception:
                    pass
                break
            except Exception as exc:
                last_err = str(exc)
                break
    raise RuntimeError(f"Yahoo Finance unreachable for {ysym}: {last_err}")


def fetch_intraday_bars(sym: str, rng: str = "5d", interval: str = "5m") -> Dict[str, Any]:
    """Fetch live OHLCV bars + computed EMA9/EMA21/RSI14/ATR14/VWAP."""
    ysym = normalize_nse_symbol(sym)
    doc = yahoo_chart_get(ysym, rng=rng, interval=interval)
    res0 = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res0:
        raise RuntimeError(f"No chart bars for {ysym}")
    meta = res0.get("meta") or {}
    stamps = res0.get("timestamp") or []
    q = ((res0.get("indicators") or {}).get("quote") or [{}])[0] or {}
    opens, highs, lows, closes, vols = [q.get(k) or [] for k in ("open", "high", "low", "close", "volume")]
    bars: List[Dict[str, float]] = []
    for i, ts in enumerate(stamps):
        c = closes[i] if i < len(closes) else None
        if ts is None or c is None:
            continue
        o = opens[i] if i < len(opens) and opens[i] is not None else c
        h = highs[i] if i < len(highs) and highs[i] is not None else c
        l = lows[i] if i < len(lows) and lows[i] is not None else c
        v = vols[i] if i < len(vols) and vols[i] is not None else 0
        bars.append({"t": int(ts), "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": float(v)})

    close_vals = [b["c"] for b in bars]
    ema9 = compute_ema(close_vals, 9)
    ema21 = compute_ema(close_vals, 21)
    spot = float(meta.get("regularMarketPrice") or (close_vals[-1] if close_vals else 0.0))
    prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or (close_vals[-2] if len(close_vals) >= 2 else spot))
    return {
        "symbol": ysym,
        "display_symbol": bare_nse_symbol(ysym),
        "spot": round(spot, 2),
        "prev_close": round(prev, 2),
        "change_pct": round((spot / prev - 1.0) * 100.0, 2) if prev else 0.0,
        "bars": bars,
        "ema9": ema9[-1] if ema9 else None,
        "ema21": ema21[-1] if ema21 else None,
        "rsi14": compute_rsi(close_vals, 14),
        "atr14": compute_atr(bars[-30:], 14),
        "vwap": compute_vwap(bars[-75:]),
    }


def nse_api_get(endpoint: str, timeout: int = 10) -> Optional[Any]:
    try:
        import requests
    except ImportError:
        return None
    base = "https://www.nseindia.com"
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{base}/",
    }
    try:
        sess = requests.Session()
        sess.get(base, headers=headers, timeout=timeout)
        url = endpoint if endpoint.startswith("http") else f"{base}{endpoint}"
        resp = sess.get(url, headers=headers, timeout=timeout)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        return None
    return None


def live_quote_yf(sym: str) -> Dict[str, Any]:
    ysym = normalize_nse_symbol(sym)
    try:
        doc = yahoo_chart_get(ysym, rng="5d", interval="1d")
        res = (doc.get("chart") or {}).get("result") or []
        if res:
            r = res[0]
            meta = r.get("meta") or {}
            q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}
            closes = [float(x) for x in (q.get("close") or []) if x is not None]
            highs = [float(x) for x in (q.get("high") or []) if x is not None]
            lows = [float(x) for x in (q.get("low") or []) if x is not None]
            opens = [float(x) for x in (q.get("open") or []) if x is not None]
            vols = [int(x) for x in (q.get("volume") or []) if x is not None]
            price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
            if prev_close is None and len(closes) >= 2:
                prev_close = closes[-2]
            if price is not None:
                price = float(price)
                prev_f = float(prev_close) if prev_close else price
                chg = price - prev_f
                chg_pct = (chg / prev_f * 100.0) if prev_f else 0.0
                rmt = meta.get("regularMarketTime")
                when_ist = ts_to_ist(rmt).strftime("%Y-%m-%d %H:%M:%S IST") if rmt else ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
                return {
                    "symbol": ysym,
                    "display_symbol": bare_nse_symbol(ysym),
                    "price": round(price, 2),
                    "prev_close": round(prev_f, 2),
                    "change": round(chg, 2),
                    "change_pct": round(chg_pct, 2),
                    "open": round(opens[-1], 2) if opens else round(price, 2),
                    "high": round(float(meta.get("regularMarketDayHigh") or (highs[-1] if highs else price)), 2),
                    "low": round(float(meta.get("regularMarketDayLow") or (lows[-1] if lows else price)), 2),
                    "volume": int(meta.get("regularMarketVolume") or (vols[-1] if vols else 0)),
                    "currency": meta.get("currency") or "INR",
                    "timestamp": int(rmt) if rmt else int(time.time()),
                    "time_ist": when_ist,
                    "source": "yahoo_nse",
                }
    except Exception:
        pass

    try:
        import yfinance as yf
        t = yf.Ticker(ysym)
        hist = t.history(period="5d", interval="1d")
        if not hist.empty:
            last_row = hist.iloc[-1]
            prev_row = hist.iloc[-2] if len(hist) >= 2 else last_row
            price = float(last_row["Close"])
            prev_f = float(prev_row["Close"])
            chg = price - prev_f
            chg_pct = (chg / prev_f * 100.0) if prev_f else 0.0
            return {
                "symbol": ysym,
                "display_symbol": bare_nse_symbol(ysym),
                "price": round(price, 2),
                "prev_close": round(prev_f, 2),
                "change": round(chg, 2),
                "change_pct": round(chg_pct, 2),
                "open": round(float(last_row["Open"]), 2),
                "high": round(float(last_row["High"]), 2),
                "low": round(float(last_row["Low"]), 2),
                "volume": int(last_row["Volume"]),
                "currency": "INR",
                "timestamp": int(time.time()),
                "time_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
                "source": "yfinance",
            }
    except Exception as exc:
        raise RuntimeError(f"Could not fetch live quote for {ysym}: {exc}")

    raise RuntimeError(f"No live market data returned for {ysym}")
