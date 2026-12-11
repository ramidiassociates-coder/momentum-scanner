"""Daily e-mail update and festival greetings for people who signed up in the app.

Content rule: the message gives the market picture and counts only (no stock names, prices or buy/sell
calls) and links to the app. Naming stocks to a mailing list can count as a research recommendation under
SEBI rules.

Run after the daily scan (the GitHub Action does this):
    python notify.py --preview      # print today's message
    python notify.py --send         # send the daily update to subscribers (needs the settings below)
    python notify.py --greet        # send a festival greeting if festivals.csv lists today

Settings (GitHub repository secrets, also in Streamlit secrets for the sign-up form):
    SUBSCRIBERS_URL   web-app URL of the Google Apps Script attached to your private sign-up Google Sheet
    SUBSCRIBERS_KEY   the secret key you set in that script
    SMTP_USER         the Gmail address that sends the mail
    SMTP_PASS         its 16-letter Gmail *app password* (not your normal password)
    SMTP_HOST / SMTP_PORT   optional, default smtp.gmail.com / 587 (Brevo: smtp-relay.brevo.com / 587)
    APP_URL           the public link of the app
    UNSUB_SECRET      any long random text (signs the unsubscribe links)
    DAILY_LIMIT       optional, default 450 (Gmail allows about 500 recipients a day)
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import hmac
import json
import os
import smtplib
import sys
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
FESTIVALS = ROOT / "festivals.csv"
DISCLAIMER = ("Aasha Signals is a free screening tool for learning, not investment advice or a recommendation to "
              "buy or sell. Markets carry risk; please decide for yourself or consult a SEBI-registered adviser.")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# ------------------------------------------------------------------ unsubscribe links
def unsub_token(email: str, secret: str | None = None) -> str:
    secret = secret if secret is not None else env("UNSUB_SECRET")
    return hmac.new(secret.encode(), email.strip().lower().encode(), hashlib.sha256).hexdigest()[:20]


def unsub_link(email: str, app_url: str | None = None) -> str:
    from urllib.parse import quote
    app_url = (app_url or env("APP_URL")).rstrip("/")
    return f"{app_url}/?unsubscribe={quote(email.strip().lower())}&t={unsub_token(email)}"


# ------------------------------------------------------------------ subscribers (private Google Sheet)
def subscribers() -> list[dict]:
    import requests
    url, key = env("SUBSCRIBERS_URL"), env("SUBSCRIBERS_KEY")
    if not url:
        return []
    r = requests.get(url, params={"key": key, "action": "list"}, timeout=60)
    r.raise_for_status()
    return [s for s in r.json().get("subscribers", []) if s.get("email")]


def save_signup(url: str, key: str, name: str, email: str, phone: str = "", action: str = "subscribe") -> bool:
    import requests
    r = requests.post(url, json={"key": key, "action": action, "name": name, "email": email.strip().lower(),
                                 "phone": phone, "time": dt.datetime.now().isoformat(timespec="seconds")},
                      timeout=30)
    return r.ok and '"ok":true' in r.text.replace(" ", "")


# ------------------------------------------------------------------ message content
def daily_summary() -> dict:
    """Market picture and counts from today's scan files (no stock names)."""
    out = {"date": dt.date.today().strftime("%d %b %Y")}
    try:
        b = json.loads((RESULTS / "breadth.json").read_text())
        p200 = b["pct_above_200"]
        out["mood"] = ("Healthy" if p200 >= 0.6 else "Weak" if p200 < 0.4 else "Mixed")
        out["breadth"] = (f"{p200:.0%} of NSE stocks are above their 200-day average; "
                          f"{b['advancers']:,} rose and {b['decliners']:,} fell today; "
                          f"{b['new_highs']} new 52-week highs.")
        out["date"] = dt.date.fromisoformat(b["date"]).strftime("%d %b %Y")
    except Exception:
        pass
    try:
        lt = pd.read_csv(RESULTS / "latest.csv")
        out["picks"] = int(lt.qualified.sum())
        out["new_picks"] = int((lt.qualified & lt.get("new_today", False)).sum())
    except Exception:
        pass
    try:
        sw = pd.read_csv(RESULTS / "swing_latest.csv")
        ok = sw[~sw.get("watch_only", False).fillna(False).astype(bool)] if not sw.empty else sw
        if "genuine" in ok:
            ok = ok[ok.genuine.fillna("") != "High risk"]
        out["setups"] = int(len(ok))
    except Exception:
        pass
    try:
        from market import overview
        sec = overview()[1]
        if not sec.empty:
            top = sec.sort_values("1M", ascending=False).head(2)
            out["sectors"] = ", ".join(top["name"])
    except Exception:
        pass
    return out


def daily_message(app_url: str | None = None) -> tuple[str, str, str]:
    """(subject, plain text, html) for today's update."""
    s = daily_summary()
    app_url = app_url or env("APP_URL") or "(app link)"
    lines = [f"Aasha Signals: market update, {s['date']}", ""]
    if "mood" in s:
        lines.append(f"Market mood: {s['mood']}. {s.get('breadth', '')}")
    if "setups" in s:
        lines.append(f"Swing setups found today: {s['setups']}")
    if "picks" in s:
        lines.append(f"Stocks in strong momentum: {s['picks']} ({s.get('new_picks', 0)} new today)")
    if s.get("sectors"):
        lines.append(f"Leading sectors this month: {s['sectors']}")
    lines += ["", f"See the full lists, charts and checks in the app: {app_url}", "", DISCLAIMER]
    text = "\n".join(lines)
    subject = f"Aasha Signals · {s['date']} · Market {s.get('mood', 'update')}"
    return subject, text, _html(text, app_url)


def _html(text: str, app_url: str) -> str:
    from html import escape
    body = "<br>".join(escape(l) for l in text.split("\n"))
    return (f"<div style='font-family:Arial,sans-serif;font-size:15px;color:#0f172a;max-width:560px'>"
            f"<div style='font-size:22px;font-weight:800;color:#b45309'>Aasha Signals</div>"
            f"<div style='color:#64748b;margin-bottom:12px'>by Aasha Anna</div>{body}"
            f"<p><a href='{escape(app_url)}' style='background:#facc15;color:#0f172a;padding:10px 16px;"
            f"border-radius:8px;text-decoration:none;font-weight:700'>Open Aasha Signals</a></p></div>")


def festival_today(today: dt.date | None = None) -> str | None:
    today = today or dt.date.today()
    if not FESTIVALS.exists():
        return None
    with open(FESTIVALS, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("date") == today.isoformat():
                return row.get("greeting") or f"Happy {row.get('festival')}!"
    return None


def greeting_message(greeting: str, app_url: str | None = None) -> tuple[str, str, str]:
    app_url = app_url or env("APP_URL") or ""
    text = f"{greeting}\n\nWarm wishes to you and your family from Aasha Signals.\n\n{app_url}"
    return greeting.split("!")[0] + " · Aasha Signals", text, _html(text, app_url)


# ------------------------------------------------------------------ sending
def send_all(subject: str, text: str, html: str, people: list[dict]) -> int:
    user, pw = env("SMTP_USER"), env("SMTP_PASS")
    host, port = env("SMTP_HOST", "smtp.gmail.com"), int(env("SMTP_PORT", "587"))
    limit = int(env("DAILY_LIMIT", "450"))
    if not (user and pw):
        print("[notify] SMTP_USER / SMTP_PASS not set: nothing sent")
        return 0
    sent = 0
    with smtplib.SMTP(host, port, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(user, pw)
        for p in people[:limit]:
            to = p["email"]
            link = unsub_link(to)
            msg = MIMEMultipart("alternative")
            msg["Subject"], msg["From"], msg["To"] = subject, f"Aasha Signals <{user}>", to
            msg["List-Unsubscribe"] = f"<{link}>"
            hello = f"Hi {p.get('name') or 'there'},\n\n"
            foot = f"\n\nTo stop these e-mails: {link}"
            msg.attach(MIMEText(hello + text + foot, "plain", "utf-8"))
            msg.attach(MIMEText(html.replace("<div style='font-family", f"<div style='font-family", 1)
                                + f"<p style='font-size:12px;color:#64748b'>Don't want these? "
                                  f"<a href='{link}'>Unsubscribe</a></p>", "html", "utf-8"))
            try:
                smtp.sendmail(user, [to], msg.as_string())
                sent += 1
            except Exception as e:
                print(f"[notify] {to}: {e}")
            time.sleep(1)  # stay well inside provider rate limits
    if len(people) > limit:
        print(f"[notify] daily limit {limit} reached; {len(people) - limit} not sent today")
    return sent


if __name__ == "__main__":
    if "--preview" in sys.argv or len(sys.argv) == 1:
        subj, text, _ = daily_message()
        print(subj)
        print(text)
        g = festival_today()
        if g:
            print("\nFestival today:", g)
    if "--check" in sys.argv:   # is the sheet script up to date? (no personal data printed)
        import requests
        url, key = env("SUBSCRIBERS_URL"), env("SUBSCRIBERS_KEY")
        print("[check] version:", requests.get(url, params={"key": key, "action": "version"}, timeout=60).json())
        print("[check] users:", requests.get(url, params={"key": key, "action": "users"}, timeout=60).json())
        import paper
        tk = "c0ffee" + "a" * 26  # letters: Sheets would turn an all-digit key into a number
        paper.save(tk, {"name": "check", "cash": 1, "positions": {}, "trades": []}, url, key)
        print("[check] paper round-trip:", (paper.load(tk, url, key) or {}).get("name") == "check")
        try:
            print("[check] leaderboard portfolios:", len(paper.all_portfolios(url, key)))
        except Exception as e:
            print("[check] leaderboard: FAILED", e)
        import alerts
        em = "check@example.invalid"
        print("[check] alert add:", alerts.add(url, key, em, "TCS.NS", "above", 999999))
        got = [a for a in alerts.mine(url, key, em) if a.get("ticker") == "TCS.NS"]
        print("[check] alert listed:", bool(got))
        print("[check] alert delete:", all(alerts.set_status(url, key, a["id"], "deleted", em) for a in got))
        print("[check] alerts left for test address:", len(alerts.mine(url, key, em)))
    if "--list" in sys.argv:   # check the sign-up list without sending (addresses masked in the log)
        people = subscribers()
        print(f"[notify] {len(people)} subscribers:")
        for p in people:
            u, _, d = p["email"].partition("@")
            print(f"  {u[:3]}***@{d}")
    if "--send" in sys.argv or "--greet" in sys.argv:
        if not (env("SUBSCRIBERS_URL") and env("SMTP_USER")):
            print("[notify] e-mail not set up yet (see notify.py): skipped")
            raise SystemExit(0)
        if "--greet" in sys.argv:   # morning job, every day including weekends
            g = festival_today()
            if g:
                people = subscribers()
                print(f"[notify] festival greeting to {len(people)}:", send_all(*greeting_message(g), people))
            else:
                print("[notify] no festival today")
        elif dt.date.today().weekday() < 5 or "--force" in sys.argv:
            people = subscribers()
            only = env("ONLY_PREFIX").lower()   # test runs: send only to addresses starting with this
            if only:
                people = [p for p in people if p["email"].lower().startswith(only)]
            print(f"[notify] daily update to {len(people)}:", send_all(*daily_message(), people))
