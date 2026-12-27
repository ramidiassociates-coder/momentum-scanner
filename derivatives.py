"""Options strategy helper and option chain picker for NSE index options (educational, not advice).

* Live option chain from NSE when reachable: PCR, max pain, highest call / put open interest (resistance /
  support), ATM implied volatility. If NSE blocks the request (it often blocks cloud servers), the page falls
  back to the index level from Yahoo and premiums estimated with Black-Scholes from India VIX.
* Defined-risk strategies for a chosen view, with strikes, premiums, payoff at expiry, max profit / loss,
  breakevens and lot size.
* A history check: how often did the index stay inside the range implied by India VIX? That is what a
  range strategy (iron condor) bets on. It is shown as a fact about the past, not as an edge.

SEBI's study of FY2022-FY2024 found that about 9 in 10 individual F&O traders lost money.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

INDEXES = {
    # name: (NSE symbol, Yahoo ticker, strike step, lot size)
    # Lot sizes per NSE circular NSE/FAOP/70616 (3 Oct 2025): Nifty 75 -> 65, Bank Nifty 35 -> 30, for contracts
    # from the Jan 2026 series. NSE reviews lot sizes twice a year, so check the latest circular / your broker.
    # (NSE's option-chain-contract-info API returns only expiryDates and strikePrice, no lot size.)
    "Nifty 50": ("NIFTY", "^NSEI", 50, 65),
    "Bank Nifty": ("BANKNIFTY", "^NSEBANK", 100, 30),
    # Same circular: Fin Nifty 65 -> 60, Midcap Select 140 -> 120, Nifty Next 50 stays 25.
    "Fin Nifty": ("FINNIFTY", "NIFTY_FIN_SERVICE.NS", 50, 60),
    "Midcap Nifty": ("MIDCPNIFTY", "NIFTY_MID_SELECT.NS", 25, 120),
    "Nifty Next 50": ("NIFTYNXT50", "^NSMIDCP", 100, 25),
    # To add another NSE index with options: its NSE option-chain symbol, Yahoo ticker, strike gap and lot size.
}
WEEKLY = {"NIFTY"}  # indexes with weekly expiries (every Tuesday); the rest expire monthly (last Tuesday)
# When NSE's live chain is unreachable, premiums are estimated from India VIX (a Nifty measure). Other indexes
# usually trade at a higher implied volatility, so VIX is scaled by these rough factors.
IV_FACTOR = {"BANKNIFTY": 1.2, "FINNIFTY": 1.1, "MIDCPNIFTY": 1.3, "NIFTYNXT50": 1.2}
RISK_FREE = 0.065
WARNING = ("**Options are high-risk.** SEBI's study (FY2022-24) found that about **9 in 10 individual F&O traders "
           "lost money**, with an average loss of about ₹1.1 lakh per person in FY2024. This page explains "
           "strategies with numbers; it is **not a tip or advice**. Prefer defined-risk strategies, trade small, "
           "and never trade money you can't afford to lose.")


# ------------------------------------------------------------------ option chain
def fetch_chain(symbol: str, expiry: str | None = None) -> dict:
    """Option chain from NSE for `expiry` (NSE's "DD-Mon-YYYY" text) or the nearest expiry, plus the list of all
    expiries. Raises when NSE can't be reached."""
    from fundamentals import NSE
    nse = NSE()
    nse._warm()
    rows, spot, expiries, want = [], None, [], expiry
    # newer API (2025+): pick the expiry first, then fetch that expiry's chain
    try:
        info = nse.s.get("https://www.nseindia.com/api/option-chain-contract-info",
                         params={"symbol": symbol}, timeout=15).json()
        expiries = info.get("expiryDates") or []
        if expiries:
            expiry = want if want in expiries else expiries[0]
            js = nse.s.get("https://www.nseindia.com/api/option-chain-v3",
                           params={"type": "Indices", "symbol": symbol, "expiry": expiry}, timeout=20).json()
            rows = js.get("records", {}).get("data", [])
            spot = js.get("records", {}).get("underlyingValue")
    except Exception:
        rows = []
    if not rows:  # older API
        r = nse.s.get("https://www.nseindia.com/api/option-chain-indices", params={"symbol": symbol}, timeout=20)
        if not r.ok or "json" not in r.headers.get("content-type", ""):
            # NSE's bot protection answers scripted requests with an HTML "Access Denied" page (HTTP 403)
            raise RuntimeError(f"NSE refused the option chain request (HTTP {r.status_code})")
        js = r.json()
        rec = js.get("records", {})
        expiries = rec.get("expiryDates") or []
        expiry = want if want in expiries else (expiries or [None])[0]
        spot = rec.get("underlyingValue")
        rows = [r for r in rec.get("data", []) if r.get("expiryDate", r.get("expiryDates")) in (expiry, None)]
    out = []
    for r in rows:
        k = r.get("strikePrice")
        ce, pe = r.get("CE") or {}, r.get("PE") or {}
        if k is None:
            continue
        out.append({"strike": float(k),
                    "ce_oi": ce.get("openInterest", 0) or 0, "ce_chg_oi": ce.get("changeinOpenInterest", 0) or 0,
                    "ce_ltp": ce.get("lastPrice", np.nan), "ce_iv": ce.get("impliedVolatility", np.nan),
                    "pe_oi": pe.get("openInterest", 0) or 0, "pe_chg_oi": pe.get("changeinOpenInterest", 0) or 0,
                    "pe_ltp": pe.get("lastPrice", np.nan), "pe_iv": pe.get("impliedVolatility", np.nan)})
    chain = pd.DataFrame(out).sort_values("strike").reset_index(drop=True)
    if chain.empty or not spot:
        raise RuntimeError("NSE option chain came back empty")
    return {"chain": chain, "expiry": expiry, "expiries": list(expiries), "spot": float(spot), "source": "NSE live"}


# ------------------------------------------------------------------ data providers
# The free NSE website feed refreshes every few seconds to a minute and may block cloud servers. For true
# tick-by-tick data, connect a broker API: put its keys in .streamlit/secrets.toml (never in the repo), e.g.
#
#   [broker]
#   name = "zerodha"           # Kite Connect (planned); "upstox", "angelone", "dhan" would work the same way
#   api_key = "..."
#   access_token = "..."       # Kite access tokens expire daily; the login step will refresh it
#
# and implement the matching function in BROKERS below (each returns the same dict as fetch_chain).
# Note: showing real-time exchange data to the public may need a licence from NSE; a personal / logged-in
# view through your own broker account is the usual way.
BROKERS: dict = {}  # name -> function(symbol: str, cfg: dict) -> dict


def get_chain(symbol: str, secrets: dict | None = None, expiry: str | None = None) -> dict:
    """Best available option chain: a configured broker API first, then the NSE website feed."""
    cfg = (secrets or {}).get("broker") or {}
    fn = BROKERS.get(str(cfg.get("name", "")).lower())
    if fn:
        try:
            out = fn(symbol, cfg) if expiry is None else fn(symbol, cfg, expiry)
            out["source"] = f"{cfg['name']} (live)"
            return out
        except Exception as e:
            print(f"[fo] broker feed failed, using NSE: {e}")
    return fetch_chain(symbol, expiry)


# ------------------------------------------------------------------ expiries (fallback when NSE is unreachable)
def _last_tuesday(y: int, m: int) -> dt.date:
    d = dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - 1) % 7)


def estimated_expiries(symbol: str, today: dt.date | None = None, n: int = 4) -> list[dt.date]:
    """Next expiry dates by the usual NSE rule: Nifty every Tuesday, others the last Tuesday of the month.
    When that Tuesday is an NSE holiday (e.g. 26 Jan 2027) the expiry moves to the previous trading day."""
    import market_calendar as cal

    def moved(d: dt.date) -> dt.date:
        return d if cal.is_trading_day(d) else cal.prev_trading_day(d)

    today = today or dt.datetime.now(cal.IST).date()
    out: list[dt.date] = []
    if symbol in WEEKLY:
        d = today + dt.timedelta(days=(1 - today.weekday()) % 7)
        while len(out) < n:
            if moved(d) >= today:
                out.append(moved(d))
            d += dt.timedelta(days=7)
        mon = [moved(_last_tuesday(today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1))
               for k in range(3)]
        out = sorted(set(out) | {m for m in mon if m >= today})
    else:
        k = 0
        while len(out) < n:
            e = moved(_last_tuesday(today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1))
            if e >= today:
                out.append(e)
            k += 1
    return out


def parse_expiry(text: str) -> dt.date | None:
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(text), fmt).date()
        except ValueError:
            pass
    return None


# ------------------------------------------------------------------ option chain picker
RANGES = {
    "Near the price (5 strikes each side)": 5,
    "Wider (10 strikes each side)": 10,
    "Widest (20 strikes each side)": 20,
    "My own range": None,
}


def strike_range(spot: float, step: int, choice: str, lo: float | None = None, hi: float | None = None
                 ) -> tuple[float, float]:
    """(lowest, highest) strike to list. For 'My own range', lo / hi are rounded out to whole strikes."""
    n = RANGES.get(choice)
    if n is None:
        lo, hi = sorted((float(lo or spot), float(hi or spot)))
        return math.floor(lo / step) * step, math.ceil(hi / step) * step
    atm = round(spot / step) * step
    return atm - n * step, atm + n * step


def option_list(kind: str, spot: float, lo: float, hi: float, step: int, days: float, iv: float, lot: int,
                chain: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every call (kind="CE") or put ("PE") with a strike in [lo, hi]: premium, cost of one lot, breakeven,
    open interest and whether it is in or out of the money. Live prices where the chain has them, otherwise
    Black-Scholes estimates (column 'live' says which)."""
    strikes = np.arange(lo, hi + step / 2, step, dtype=float)
    if chain is not None and not chain.empty:  # strikes NSE actually lists inside the range
        listed = chain.strike[(chain.strike >= lo) & (chain.strike <= hi)].values
        if len(listed):
            strikes = np.union1d(strikes[np.isin(strikes, listed)], listed)
    p = "ce" if kind == "CE" else "pe"
    rows = []
    atm = round(spot / step) * step
    for k in strikes:
        row = chain[chain.strike == k] if chain is not None and not chain.empty else pd.DataFrame()
        ltp = float(row[f"{p}_ltp"].iloc[0]) if not row.empty and pd.notna(row[f"{p}_ltp"].iloc[0]) else np.nan
        live = pd.notna(ltp) and ltp > 0
        prem = ltp if live else round(bs_price(spot, k, days, iv, kind), 1)
        intrinsic = max(0.0, spot - k) if kind == "CE" else max(0.0, k - spot)
        money = "ATM" if k == atm else ("ITM" if intrinsic > 0 else "OTM")
        rows.append({"strike": k, "option": f"{k:,.0f} {kind}", "moneyness": money, "premium": prem,
                     "lot_cost": prem * lot,
                     "breakeven": k + prem if kind == "CE" else k - prem,
                     "move_needed": ((k + prem) / spot - 1) if kind == "CE" else (1 - (k - prem) / spot),
                     "time_value": max(0.0, prem - intrinsic),
                     "oi": float(row[f"{p}_oi"].iloc[0]) if not row.empty else np.nan,
                     "chg_oi": float(row[f"{p}_chg_oi"].iloc[0]) if not row.empty else np.nan,
                     "iv": float(row[f"{p}_iv"].iloc[0]) if not row.empty and live else iv * 100,
                     "live": bool(live)})
    return pd.DataFrame(rows)


def chain_stats(chain: pd.DataFrame, spot: float) -> dict:
    ce, pe = chain.ce_oi.sum(), chain.pe_oi.sum()
    strikes = chain.strike.values
    # max pain: the expiry price at which option writers pay out the least
    pain = [((np.maximum(s - strikes, 0) * chain.ce_oi).sum() + (np.maximum(strikes - s, 0) * chain.pe_oi).sum())
            for s in strikes]
    atm = chain.iloc[(chain.strike - spot).abs().argsort()[:1]]
    iv = np.nanmean([atm.ce_iv.iloc[0], atm.pe_iv.iloc[0]])
    above, below = chain[chain.strike >= spot], chain[chain.strike <= spot]
    return {"pcr": pe / ce if ce else np.nan, "max_pain": float(strikes[int(np.argmin(pain))]),
            "atm_iv": float(iv) if pd.notna(iv) and iv > 0 else np.nan,
            "resistance": above.nlargest(3, "ce_oi").strike.tolist(),
            "support": below.nlargest(3, "pe_oi").strike.tolist()}


# ------------------------------------------------------------------ pricing (fallback)
def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(spot: float, strike: float, days: float, iv: float, kind: str) -> float:
    t = max(days, 0.5) / 365
    if iv <= 0 or strike <= 0 or spot <= 0:
        return max(0.0, (spot - strike) if kind == "CE" else (strike - spot))
    d1 = (math.log(spot / strike) + (RISK_FREE + iv * iv / 2) * t) / (iv * math.sqrt(t))
    d2 = d1 - iv * math.sqrt(t)
    if kind == "CE":
        return spot * _ncdf(d1) - strike * math.exp(-RISK_FREE * t) * _ncdf(d2)
    return strike * math.exp(-RISK_FREE * t) * _ncdf(-d2) - spot * _ncdf(-d1)


def premium(strike: float, kind: str, spot: float, days: float, iv: float, chain: pd.DataFrame | None) -> float:
    if chain is not None and not chain.empty:
        row = chain[chain.strike == strike]
        col = "ce_ltp" if kind == "CE" else "pe_ltp"
        if not row.empty and pd.notna(row[col].iloc[0]) and row[col].iloc[0] > 0:
            return float(row[col].iloc[0])
    return round(bs_price(spot, strike, days, iv, kind), 1)


# ------------------------------------------------------------------ strategies
VIEWS = {
    "Bullish (expect a rise)": "Bull call spread",
    "Bearish (expect a fall)": "Bear put spread",
    "Range-bound (expect little movement)": "Iron condor",
    "Big move, direction unknown": "Long straddle",
}
STRATEGY_TEXT = {
    "Bull call spread": "Buy a call near the current level and sell a higher call. Profits if the index rises; "
                        "the sold call cuts the cost but caps the profit. Loss is limited to what you pay.",
    "Bear put spread": "Buy a put near the current level and sell a lower put. Profits if the index falls; "
                       "loss is limited to what you pay.",
    "Iron condor": "Sell a call above and a put below the current level, and buy further-out options as "
                   "insurance. Profits if the index stays between the sold strikes until expiry; loss is limited "
                   "by the bought options. (A 'short strangle' is the same without insurance: unlimited risk, so "
                   "it isn't shown.)",
    "Long straddle": "Buy a call and a put at the same strike. Profits if the index moves a lot either way; "
                     "loses the premium if it stays still (time decay works against you).",
}


def build_strategy(name: str, spot: float, step: int, days: float, iv: float,
                   chain: pd.DataFrame | None = None, width: int = 4) -> list[dict]:
    """Legs: dicts with side (+1 buy / -1 sell), kind (CE/PE), strike, premium."""
    atm = round(spot / step) * step
    sd_pts = spot * iv * math.sqrt(max(days, 1) / 365)  # one standard-deviation move by expiry
    far = max(step, round(sd_pts / step) * step)

    def leg(side, kind, k):
        return {"side": side, "kind": kind, "strike": float(k),
                "premium": premium(float(k), kind, spot, days, iv, chain)}
    if name == "Bull call spread":
        return [leg(1, "CE", atm), leg(-1, "CE", atm + width * step)]
    if name == "Bear put spread":
        return [leg(1, "PE", atm), leg(-1, "PE", atm - width * step)]
    if name == "Iron condor":
        return [leg(-1, "CE", atm + far), leg(1, "CE", atm + far + width * step),
                leg(-1, "PE", atm - far), leg(1, "PE", atm - far - width * step)]
    if name == "Long straddle":
        return [leg(1, "CE", atm), leg(1, "PE", atm)]
    raise ValueError(name)


def payoff(legs: list[dict], prices: np.ndarray) -> np.ndarray:
    """Profit per unit at expiry for each index price."""
    total = np.zeros_like(prices, dtype=float)
    for l in legs:
        intrinsic = np.maximum(prices - l["strike"], 0) if l["kind"] == "CE" else np.maximum(l["strike"] - prices, 0)
        total += l["side"] * (intrinsic - l["premium"])
    return total


def summary(legs: list[dict], spot: float, lot: int) -> dict:
    lo, hi = spot * 0.6, spot * 1.4
    # include the strikes themselves: max profit / loss sit exactly there
    px = np.union1d(np.linspace(lo, hi, 4001), [l["strike"] for l in legs])
    pl = payoff(legs, px)
    net = -sum(l["side"] * l["premium"] for l in legs)  # + = credit received
    unlimited_up = sum(l["side"] for l in legs if l["kind"] == "CE") > 0
    sign = np.sign(pl)
    be = [float(px[i] + (px[i + 1] - px[i]) * (-pl[i]) / (pl[i + 1] - pl[i]))
          for i in range(len(px) - 1) if sign[i] != sign[i + 1] and sign[i] != 0]
    return {"net_premium": net, "max_profit": None if unlimited_up else float(pl.max()) * lot,
            "max_loss": float(pl.min()) * lot, "breakevens": [round(b, 0) for b in be], "prices": px, "pl": pl}


# ------------------------------------------------------------------ suggested view (description, not forecast)
def suggest_view(index_df: pd.DataFrame, vix: float | None, pcr: float | None) -> tuple[str, list[str]]:
    c = index_df["Close"]
    ema20, ema50 = c.ewm(span=20, adjust=False).mean().iloc[-1], c.ewm(span=50, adjust=False).mean().iloc[-1]
    last = c.iloc[-1]
    why = [f"Index {last:,.0f} vs 20-day average {ema20:,.0f} and 50-day {ema50:,.0f}"]
    if vix is not None and not pd.isna(vix):
        why.append(f"India VIX {vix:.1f} ({'high: big swings priced in' if vix >= 18 else 'low: calm market' if vix <= 13 else 'normal'})")
    if pcr is not None and not pd.isna(pcr):
        why.append(f"Put-call ratio {pcr:.2f} ({'more puts written: traders see support' if pcr > 1.2 else 'more calls written: traders see a ceiling' if pcr < 0.8 else 'balanced'})")
    if vix is not None and vix >= 20:
        return "Big move, direction unknown", why
    if last > ema20 > ema50:
        return "Bullish (expect a rise)", why
    if last < ema20 < ema50:
        return "Bearish (expect a fall)", why
    return "Range-bound (expect little movement)", why


# ------------------------------------------------------------------ history check
def expected_move_stats(index_df: pd.DataFrame, vix_df: pd.DataFrame, days: int = 5) -> dict:
    """How often the index ended `days` trading days later inside the ±1 SD range implied by India VIX."""
    c = index_df["Close"]
    v = vix_df["Close"].reindex(c.index).ffill() / 100
    move = v * np.sqrt(days / 252)
    fwd = c.shift(-days) / c - 1
    d = pd.DataFrame({"move": move, "fwd": fwd}).dropna()
    inside = (d.fwd.abs() <= d.move)
    half = (d.fwd.abs() <= d.move * 0.5)
    return {"n": int(len(d)), "inside_1sd": float(inside.mean()), "inside_half_sd": float(half.mean()),
            "avg_implied": float(d.move.mean()), "avg_actual": float(d.fwd.abs().mean()),
            "from": d.index[0].date().isoformat() if len(d) else None}
