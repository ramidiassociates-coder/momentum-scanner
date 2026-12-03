"""Price alerts by e-mail: people set "tell me when X goes above / below ₹N" in the app.

Alerts live in the "Alerts" tab of the private sign-up sheet (Apps Script v3). A GitHub Action checks them every
30 minutes during market hours (python alerts.py --check) and e-mails whoever's price was reached, once.
"""
from __future__ import annotations

import sys

import notify


def _req():
    import requests
    return requests


def add(url: str, key: str, email: str, ticker: str, cond: str, price: float) -> bool:
    r = _req().post(url, json={"key": key, "action": "alert_add", "email": email, "ticker": ticker,
                               "cond": cond, "price": float(price)}, timeout=30)
    return r.ok and '"ok":true' in r.text.replace(" ", "")


def mine(url: str, key: str, email: str) -> list[dict]:
    r = _req().get(url, params={"key": key, "action": "alerts", "email": email}, timeout=30)
    r.raise_for_status()
    return r.json().get("alerts", [])


def set_status(url: str, key: str, alert_id: str, status: str, email: str = "") -> bool:
    r = _req().post(url, json={"key": key, "action": "alert_set", "id": alert_id, "status": status,
                               "email": email}, timeout=30)
    return r.ok and '"ok":true' in r.text.replace(" ", "")


def check() -> None:
    import pandas as pd
    import yfinance as yf
    url, key = notify.env("SUBSCRIBERS_URL"), notify.env("SUBSCRIBERS_KEY")
    if not url:
        print("[alerts] not set up")
        return
    r = _req().get(url, params={"key": key, "action": "alerts"}, timeout=60).json()
    if not r.get("ok") or "alerts" not in r:
        print("[alerts] the sheet script needs the v3 update (docs/subscribers_apps_script.gs)")
        return
    al = r.get("alerts", [])
    print(f"[alerts] {len(al)} active")
    if not al:
        return
    tickers = sorted({a["ticker"] for a in al})
    raw = yf.download(tickers, period="1d", interval="5m", group_by="ticker", auto_adjust=True, progress=False)
    hi, lo, last = {}, {}, {}
    for t in tickers:
        try:
            d = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
            hi[t], lo[t], last[t] = float(d.High.max()), float(d.Low.min()), float(d.Close.iloc[-1])
        except Exception:
            pass
    app_url = notify.env("APP_URL")
    for a in al:
        t, px = a["ticker"], float(a["price"])
        hit = (a["cond"] == "above" and hi.get(t, 0) >= px) or (a["cond"] == "below" and lo.get(t, 1e18) <= px)
        if not hit:
            continue
        sym = t.replace(".NS", "").replace(".BO", "")
        word = "rose to" if a["cond"] == "above" else "fell to"
        subj = f"🔔 {sym} {word} ₹{px:,.2f} · Aasha Signals alert"
        text = (f"Your price alert was reached: {sym} {word} ₹{px:,.2f} today "
                f"(last price ₹{last.get(t, px):,.2f}).\n\nOpen the app for the chart and rating: {app_url}\n\n"
                f"This alert is now switched off. {notify.DISCLAIMER}")
        sent = notify.send_all(subj, text, notify._html(text, app_url or ""), [{"email": a["email"], "name": ""}])
        if sent:
            set_status(url, key, a["id"], "done")
            print(f"[alerts] sent {sym} {a['cond']} {px}")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
