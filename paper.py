"""Paper (virtual) trading: a ₹10 lakh practice portfolio per person, saved privately.

Storage, in order of preference:
  1. the author's private Google Sheet, through the same Apps Script as the e-mail sign-ups
     (actions pt_get / pt_save, tab "Paper"); the row key is a hash of name + PIN, never the PIN itself
  2. a local file (data/paper/<key>.json) when the app runs on a PC without the sheet set up
Nothing about portfolios is stored in the public repository.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

START_CASH = 10_00_000.0
COST_PCT = 0.001          # 0.1% per side: brokerage, STT, charges (rough)
MAX_TRADES_KEPT = 400
LOCAL_DIR = Path(__file__).parent / "data" / "paper"


def inr(x: float, sign: bool = False) -> str:
    """Indian grouping: ₹10,00,000."""
    neg = x < 0
    n = f"{abs(x):.0f}"
    if len(n) > 3:
        head, tail = n[:-3], n[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        n = ",".join(parts) + "," + tail
    return ("-" if neg else ("+" if sign else "")) + "₹" + n


def user_key(name: str, pin: str, salt: str = "") -> str:
    raw = f"{name.strip().lower()}|{pin.strip()}|{salt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def new_portfolio(name: str) -> dict:
    return {"name": name.strip(), "cash": START_CASH, "positions": {}, "trades": [],
            "created": dt.date.today().isoformat()}


# ------------------------------------------------------------------ trading
def _now() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M")


def buy(pf: dict, ticker: str, qty: int, price: float, stop: float | None = None, target: float | None = None,
        note: str = "") -> str:
    qty = int(qty)
    if qty <= 0 or price <= 0:
        return "Enter a quantity above zero."
    cost = qty * price * (1 + COST_PCT)
    if cost > pf["cash"] + 1e-6:
        return f"Not enough virtual cash: need ₹{cost:,.0f}, have ₹{pf['cash']:,.0f}."
    pos = pf["positions"].get(ticker)
    if pos:
        tot = pos["qty"] + qty
        pos["avg"] = (pos["avg"] * pos["qty"] + price * qty) / tot
        pos["qty"] = tot
        if stop:
            pos["stop"] = stop
        if target:
            pos["target"] = target
    else:
        pf["positions"][ticker] = {"qty": qty, "avg": price, "stop": stop or None, "target": target or None,
                                   "opened": _now(), "note": note}
    pf["cash"] -= cost
    pf["trades"].append({"time": _now(), "ticker": ticker, "side": "BUY", "qty": qty, "price": round(price, 2),
                         "pnl": None, "note": note})
    pf["trades"] = pf["trades"][-MAX_TRADES_KEPT:]
    return ""


def sell(pf: dict, ticker: str, qty: int, price: float, reason: str = "") -> str:
    pos = pf["positions"].get(ticker)
    qty = int(qty)
    if not pos:
        return "You don't hold this stock."
    if qty <= 0 or qty > pos["qty"]:
        return f"You can sell between 1 and {pos['qty']} shares."
    proceeds = qty * price * (1 - COST_PCT)
    pnl = proceeds - qty * pos["avg"] * (1 + COST_PCT)
    pf["cash"] += proceeds
    pos["qty"] -= qty
    if pos["qty"] == 0:
        del pf["positions"][ticker]
    pf["trades"].append({"time": _now(), "ticker": ticker, "side": "SELL", "qty": qty, "price": round(price, 2),
                         "pnl": round(pnl, 2), "note": reason})
    pf["trades"] = pf["trades"][-MAX_TRADES_KEPT:]
    return ""


def check_exits(pf: dict, prices: dict[str, float]) -> list[str]:
    """Close positions whose stop-loss or target was reached. A target sells at the target price; a stop-loss
    sells at the stop, or at the current price if it has already fallen further (a real stop-loss order cannot
    get a better price than the market after a gap down)."""
    done = []
    for tk, pos in list(pf["positions"].items()):
        px = prices.get(tk)
        if not px:
            continue
        if pos.get("stop") and px <= pos["stop"]:
            fill = min(px, pos["stop"])
            sell(pf, tk, pos["qty"], fill, "Stop-loss hit")
            done.append(f"{tk.split('.')[0]}: stop-loss hit, sold at ₹{fill:,.2f}")
        elif pos.get("target") and px >= pos["target"]:
            sell(pf, tk, pos["qty"], pos["target"], "Target hit")
            done.append(f"{tk.split('.')[0]}: target hit at ₹{pos['target']:,.2f}")
    return done


def summary(pf: dict, prices: dict[str, float]) -> dict:
    invested = value = 0.0
    for tk, pos in pf["positions"].items():
        px = prices.get(tk) or pos["avg"]
        invested += pos["qty"] * pos["avg"]
        value += pos["qty"] * px
    closed = [t for t in pf["trades"] if t["side"] == "SELL" and t.get("pnl") is not None]
    wins = [t for t in closed if t["pnl"] > 0]
    realised = sum(t["pnl"] for t in closed)
    equity = pf["cash"] + value
    return {"equity": equity, "cash": pf["cash"], "invested": invested, "value": value,
            "unrealised": value - invested, "realised": realised, "total_pnl": equity - START_CASH,
            "return_pct": equity / START_CASH - 1, "closed": len(closed),
            "win_rate": (len(wins) / len(closed)) if closed else None}


# ------------------------------------------------------------------ storage
def load(key: str, url: str = "", skey: str = "") -> dict | None:
    if url:
        import requests
        r = requests.get(url, params={"key": skey, "action": "pt_get", "user": key}, timeout=30)
        r.raise_for_status()
        js = r.json()
        if not js.get("ok"):
            raise RuntimeError(js.get("error", "sheet error"))
        return json.loads(js["data"]) if js.get("data") else None
    f = LOCAL_DIR / f"{key}.json"
    return json.loads(f.read_text()) if f.exists() else None


def save(key: str, pf: dict, url: str = "", skey: str = "") -> None:
    data = json.dumps(pf, separators=(",", ":"))
    if url:
        import requests
        r = requests.post(url, json={"key": skey, "action": "pt_save", "user": key, "data": data}, timeout=30)
        if not (r.ok and '"ok":true' in r.text.replace(" ", "")):
            raise RuntimeError("couldn't save to the sheet (is the updated Apps Script deployed?)")
        return
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    (LOCAL_DIR / f"{key}.json").write_text(data)


def all_portfolios(url: str, skey: str) -> list[dict]:
    """Every saved portfolio (for the leaderboard). Needs Apps Script v3."""
    import requests
    r = requests.get(url, params={"key": skey, "action": "pt_all"}, timeout=60)
    r.raise_for_status()
    js = r.json()
    if "portfolios" not in js:
        raise RuntimeError("the sheet script needs the v3 update")
    out = []
    for d in js["portfolios"]:
        try:
            out.append(json.loads(d))
        except Exception:
            pass
    return out


def display_name(name: str) -> str:
    """First name + initial only, e.g. 'Santhosh R.'"""
    parts = [p for p in str(name).replace("@", " ").split() if p]
    if not parts:
        return "Trader"
    first = parts[0].capitalize()[:14]
    return f"{first} {parts[1][0].upper()}." if len(parts) > 1 else first
