"""When is the Indian stock market (NSE and BSE, equity) open? Weekends and exchange holidays, in plain words.

Used by the app (the "market closed today" strip at the top) and by closed_day.py / the workflows, so that on
Saturdays, Sundays and holidays the app says clearly that the market is shut and when it opens again, instead of
quietly showing the last trading day's picture as if it were today.

Holidays come from NSE's circular for the year (equity / F&O segment). NSE publishes next year's list around
mid-December: add it to NSE_HOLIDAYS below when it comes out. Until then the year is treated as weekends only.

Run: python market_calendar.py              (today's status)
     python market_calendar.py --need-scan  (exit 0 if a scheduled scan should run now, 1 if the market is open
                                             or the last finished trading day is already scanned; used by the
                                             daily-scan workflow)
     python market_calendar.py --last-scan  (prints the scan_date of results/latest.csv)
     python market_calendar.py --closed     (exit 0 if the market is closed all day today, else 1)
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OPEN_TIME, CLOSE_TIME = dt.time(9, 15), dt.time(15, 30)

# NSE circulars NSE/FAOP/71777 (2026) and NSE/CMTR/78111 (2027), equity and F&O trading holidays. Holidays that fall on a Saturday or
# Sunday are left out: the market is shut on those days anyway.
NSE_HOLIDAYS: dict[dt.date, str] = {
    dt.date(2026, 1, 26): "Republic Day",
    dt.date(2026, 3, 3): "Holi",
    dt.date(2026, 3, 26): "Shri Ram Navami",
    dt.date(2026, 3, 31): "Shri Mahavir Jayanti",
    dt.date(2026, 4, 3): "Good Friday",
    dt.date(2026, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    dt.date(2026, 5, 1): "Maharashtra Day",
    dt.date(2026, 5, 28): "Bakri Id",
    dt.date(2026, 6, 26): "Muharram",
    dt.date(2026, 9, 14): "Ganesh Chaturthi",
    dt.date(2026, 10, 2): "Mahatma Gandhi Jayanti",
    dt.date(2026, 10, 20): "Dussehra",
    dt.date(2026, 11, 10): "Diwali Balipratipada",
    dt.date(2026, 11, 24): "Guru Nanak Jayanti (Prakash Gurpurb)",
    dt.date(2026, 12, 25): "Christmas",
    dt.date(2027, 1, 26): "Republic Day",
    dt.date(2027, 3, 10): "Id-Ul-Fitr (Ramzan Eid)",
    dt.date(2027, 3, 22): "Holi",
    dt.date(2027, 3, 26): "Good Friday",
    dt.date(2027, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    dt.date(2027, 4, 15): "Shri Ram Navami",
    dt.date(2027, 4, 19): "Shri Mahavir Jayanti",
    dt.date(2027, 5, 17): "Bakri Id",
    dt.date(2027, 6, 16): "Muharram",
    dt.date(2027, 10, 29): "Diwali Laxmi Pujan",   # one-hour Muhurat trading in the evening (NSE announces the time)
}
YEARS_KNOWN = {d.year for d in NSE_HOLIDAYS}


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def closed_reason(d: dt.date) -> str | None:
    """'Saturday', 'Sunday' or the holiday's name if the market is shut all day on `d`, else None."""
    if d.weekday() == 5:
        return "Saturday"
    if d.weekday() == 6:
        return "Sunday"
    return NSE_HOLIDAYS.get(d)


def is_trading_day(d: dt.date) -> bool:
    return closed_reason(d) is None


def next_trading_day(d: dt.date) -> dt.date:
    """The first trading day after `d`."""
    n = d + dt.timedelta(days=1)
    while not is_trading_day(n):
        n += dt.timedelta(days=1)
    return n


def prev_trading_day(d: dt.date) -> dt.date:
    """The last trading day before `d`."""
    p = d - dt.timedelta(days=1)
    while not is_trading_day(p):
        p -= dt.timedelta(days=1)
    return p


def closed_stretch(d: dt.date) -> list[tuple[dt.date, str]]:
    """All the closed days around `d` (e.g. Saturday and Sunday, or a Friday holiday plus the weekend)."""
    if is_trading_day(d):
        return []
    start = prev_trading_day(d) + dt.timedelta(days=1)
    end = next_trading_day(d) - dt.timedelta(days=1)
    out, x = [], start
    while x <= end:
        out.append((x, closed_reason(x) or ""))
        x += dt.timedelta(days=1)
    return out


def day_name(d: dt.date, today: dt.date) -> str:
    """'today', 'tomorrow', 'Monday, 14 Dec' in plain words."""
    if d == today:
        return "today"
    if d == today + dt.timedelta(days=1):
        return f"tomorrow ({d:%A}, {d.day} {d:%b})"
    return f"{d:%A}, {d.day} {d:%b}"


def short_day(d: dt.date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _join(names: list[str]) -> str:
    """['Friday', 'Saturday', 'Sunday'] -> 'Friday, Saturday and Sunday'."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _why(reason: str) -> str:
    return "" if reason in ("Saturday", "Sunday") else f" ({reason})"


def status(now: dt.datetime | None = None) -> dict:
    """Everything the app needs to tell people whether the market is open, in plain words.

    state: 'closed_day' (weekend or holiday), 'before_open', 'open', 'after_close'.
    """
    now = now or now_ist()
    today = now.date()
    reason = closed_reason(today)
    nxt = next_trading_day(today) if reason or now.time() >= CLOSE_TIME else today
    last = prev_trading_day(today) if reason or now.time() < OPEN_TIME else today
    out = {"date": today.isoformat(), "reason": reason, "next_trading_day": nxt.isoformat(),
           "last_trading_day": last.isoformat(), "year_known": today.year in YEARS_KNOWN}
    if reason:
        stretch = closed_stretch(today)
        out["state"] = "closed_day"
        out["stretch"] = [(d.isoformat(), r) for d, r in stretch]
        if reason in ("Saturday", "Sunday"):
            title = f"Market holiday today: it is {reason}"
        else:
            title = f"Market holiday today: {reason}"
        others = [f"{d:%A}{_why(r)}" for d, r in stretch if d != today]
        before = [f"{d:%A}{_why(r)}" for d, r in stretch if d < today]
        after = [f"{d:%A}{_why(r)}" for d, r in stretch if d > today]
        if reason in ("Saturday", "Sunday") and len(stretch) == 2:
            # the usual weekend: say plainly that both days are holidays
            line = ("NSE and BSE are closed on Saturday and Sunday. "
                    + ("Tomorrow, Sunday, is also a holiday. " if reason == "Saturday"
                       else "Yesterday, Saturday, was also a holiday. "))
        else:
            line = "NSE and BSE are closed today. "
            if after:
                line += f"{_join(after)} {'is also a holiday' if len(after) == 1 else 'are also holidays'}. "
            if before:
                line += f"{_join(before)} {'was also a holiday' if len(before) == 1 else 'were also holidays'}. "
        line += f"Trading starts again {day_name(nxt, today)} at 9:15 AM."
        out.update(title=title, line=line, others=others,
                   since=f"Prices and stock lists are from the last trading day, {last:%A}, {last.day} {last:%b}.")
    elif now.time() < OPEN_TIME:
        out.update(state="before_open", title="Market opens at 9:15 AM today",
                   line=f"Until then, prices are from the last trading day, {last:%A}, {last.day} {last:%b}.")
    elif now.time() < CLOSE_TIME:
        out.update(state="open", title="Market is open now", line="NSE and BSE trade from 9:15 AM to 3:30 PM.")
    else:
        out.update(state="after_close", title="Market closed for the day at 3:30 PM",
                   line=f"Next trading day: {day_name(nxt, today)}, 9:15 AM.")
        gap = closed_stretch(today + dt.timedelta(days=1))
        if gap:   # e.g. Friday evening: say that Saturday and Sunday are holidays
            names = [f"{d:%A}{_why(r)}" for d, r in gap]
            out["coming_holidays"] = (f"The market is closed {_join(names)}. "
                                      f"It opens again {day_name(nxt, today)} at 9:15 AM.")
    return out


def _latest_scan_date() -> str:
    """scan_date of results/latest.csv ('' if missing)."""
    try:
        with open(Path(__file__).parent / "results" / "latest.csv", encoding="utf-8") as f:
            head = f.readline().strip().split(",")
            row = f.readline().strip().split(",")
        return row[head.index("scan_date")] if "scan_date" in head else row[0]
    except Exception:
        return ""


SCAN_AFTER = dt.time(15, 40)   # the day's closing prices are in by then


def scan_target(now: dt.datetime | None = None) -> dt.date:
    """The trading day whose closing prices the scan should have now: today after the close on a trading day,
    otherwise the last trading day before today."""
    now = now or now_ist()
    today = now.date()
    if is_trading_day(today) and now.time() >= SCAN_AFTER:
        return today
    return prev_trading_day(today)


def need_scan(now: dt.datetime | None = None) -> bool:
    """Should a scheduled scan run now? GitHub often starts scheduled runs hours late or drops them, so the
    workflow tries every hour. A try scans only if the last finished trading day is not scanned yet. A try during
    market hours is fine: with CLOSED_BARS_ONLY=1 the scan drops today's unfinished price bar (see
    drop_unfinished_day), so it uses the last full day's closing prices."""
    return _latest_scan_date() < scan_target(now).isoformat()


def drop_unfinished_day(df, now: dt.datetime | None = None):
    """Remove today's daily price bar while today's trading is not finished (before 3:40 PM IST on a trading
    day), so a scan that runs during market hours uses only full days' closing prices. Only when the
    CLOSED_BARS_ONLY environment variable is 1 (set by the daily-scan workflow); the app's live views keep
    today's moving bar. Works on one price table or a dict of them."""
    import os
    if os.environ.get("CLOSED_BARS_ONLY") != "1":
        return df
    now = now or now_ist()
    if not is_trading_day(now.date()) or now.time() >= SCAN_AFTER:
        return df
    if isinstance(df, dict):
        return {k: drop_unfinished_day(v, now) for k, v in df.items()}
    if df is None or not len(df):
        return df
    days = [getattr(i, "date", lambda: i)() for i in df.index]
    keep = [d != now.date() for d in days]
    return df[keep]


if __name__ == "__main__":
    t = now_ist()
    if "--last-scan" in sys.argv:
        print(_latest_scan_date())
        sys.exit(0)
    if "--need-scan" in sys.argv:
        ok = need_scan(t)
        print(f"[calendar] {t:%a %d %b %H:%M} IST, last scan {_latest_scan_date() or 'none'}: "
              f"{'scan needed for ' + scan_target(t).isoformat() if ok else 'nothing to do (market open, or ' + scan_target(t).isoformat() + ' is already scanned)'}")
        sys.exit(0 if ok else 1)
    if "--closed" in sys.argv:
        r = closed_reason(t.date())
        print(f"[calendar] {t:%a %d %b} IST: {'closed (' + r + ')' if r else 'trading day'}")
        sys.exit(0 if r else 1)
    s = status(t)
    if not s["year_known"]:
        print(f"[calendar] WARNING: NSE holidays for {t.year} are not in market_calendar.py yet (weekends only)")
    print(s["title"])
    print(s["line"])
    if s.get("coming_holidays"):
        print(s["coming_holidays"])
