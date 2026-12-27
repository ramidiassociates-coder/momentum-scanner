"""Daily practice: a market diary, a 2-minute market story, a daily quiz and a 30-day word list.

Goal: someone who opens the app every day for a month should be able to explain what the Indian market did,
why it probably did it, and back it with numbers in any discussion or contest, while practising swing
trading on real past charts.

results/market_diary.csv gets one row per NSE trading day (built by the evening GitHub Action with
`python daily.py`, and back-filled from price history the first time). The app reads the diary and, during
the day, adds a fresh row for today from live prices.
"""
from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
DIARY = RESULTS / "market_diary.csv"

# what we follow every day (Yahoo symbols)
CORE = {"nifty": "^NSEI", "banknifty": "^NSEBANK", "midcap": "^NSEMDCP50", "smallcap": "HDFCSML250.NS",
        "vix": "^INDIAVIX", "usdinr": "USDINR=X", "crude": "BZ=F", "gold": "GC=F", "sp500": "^GSPC"}
INDIAN = {"banknifty", "midcap", "smallcap", "vix"}   # trade on the same days as the Nifty
MIN_SECTORS = 8   # name a best and worst sector only when at least this many of the 14 have the day's price
GLOBAL_OVERNIGHT = {"sp500"}   # US closes after India: for an Indian day, use the US session before it

DIARY_COLS = ["date", "nifty", "nifty_chg", "nifty_vs_ema50", "nifty_vs_sma200", "banknifty_chg", "midcap_chg",
              "smallcap_chg", "vix", "vix_chg", "usdinr", "usdinr_chg", "crude", "crude_chg", "gold_chg",
              "sp500_chg", "best_sector", "best_sector_chg", "worst_sector", "worst_sector_chg", "sectors_up",
              "sectors_total", "sector_moves", "pct_above_50", "pct_above_200", "advancers", "decliners",
              "new_highs", "new_lows", "news_good", "news_bad", "top_news"]

# Why a sector usually moves: plain-language drivers, used as "possible reasons" (never stated as certain)
SECTOR_WHY = {
    "IT": "IT companies earn mostly in dollars from US and European clients, so they react to the rupee, "
          "US tech spending and US interest-rate news",
    "Bank": "banks move with interest-rate expectations, loan growth and bad-loan worries; they are the "
            "biggest weight in the Nifty",
    "PSU Bank": "government-owned banks swing harder than private banks on rate news, government policy and "
                "bad-loan news",
    "Financial Services": "lenders, insurers and brokers follow interest rates and credit growth",
    "Auto": "car and bike makers react to monthly sales numbers (out on the 1st of each month), fuel and "
            "metal costs, and festival demand",
    "Pharma": "pharma is a 'safe' sector that often holds up on bad days; it also reacts to US FDA news and "
              "the rupee (exports)",
    "FMCG": "soap, food and drinks companies are 'defensive': people buy them in good and bad times, so money "
            "moves here when traders are nervous",
    "Metal": "metal companies follow global metal prices, which mostly depend on demand from China",
    "Realty": "property companies are very sensitive to interest rates (home loans) and swing the most",
    "Energy": "energy stocks follow crude oil and gas prices and government fuel-price decisions",
    "Infra": "infrastructure follows government spending, orders and interest rates",
    "PSE": "government-owned companies move on government policy, orders and dividend hopes",
    "Consumption": "consumption stocks follow how much Indians are spending: festivals, rural income, prices",
    "MNC": "Indian arms of global companies are steady, 'quality' stocks that investors buy for safety",
}

# ------------------------------------------------------------------ 30 words for 30 days
# (term, plain meaning, why it matters / how to use it in a discussion, quiz)
WORDS = [
    ("FII / FPI", "Foreign investors (funds from outside India) buying or selling Indian shares.",
     "When FIIs sell heavily, big Nifty stocks usually fall, even if the economy is fine. Their flows are "
     "published by NSE every evening.",
     ("FIIs sold ₹5,000 crore of Indian shares today. What usually happens to large-cap stocks?",
      ["They tend to fall", "They tend to rise", "No effect"], 0,
      "Heavy foreign selling usually pushes large caps down, because FIIs own big chunks of them.")),
    ("DII", "Domestic institutional investors: Indian mutual funds, LIC, insurers, pension funds.",
     "Monthly SIP money (over ₹25,000 crore a month) gives DIIs steady cash to buy, so they often buy when "
     "FIIs sell. That is why Indian markets fall less than before on foreign selling.",
     ("Who mainly gives DIIs money to buy every month?",
      ["Foreign banks", "SIPs from Indian investors", "The RBI"], 1,
      "SIPs. Millions of small monthly investments flow into mutual funds, which then buy shares.")),
    ("India VIX", "The 'fear gauge': how much movement traders expect in the Nifty over the next 30 days.",
     "Below about 13 = calm market; above about 20 = nervous market with big daily swings. VIX usually jumps "
     "when the market falls fast.",
     ("India VIX jumps from 12 to 22. What does it tell you?",
      ["Traders expect bigger swings", "The Nifty will surely rise", "Companies made more profit"], 0,
      "VIX measures expected movement (fear), not direction.")),
    ("Market breadth", "How many stocks are rising versus falling, not just the index.",
     "If the Nifty rises but most stocks fall, the rally is 'narrow' (a few giants are carrying it), which "
     "is a warning sign. Strong markets have broad participation.",
     ("Nifty is up 0.5% but 1,400 stocks fell and 700 rose. This rally is...",
      ["Broad and healthy", "Narrow: a few big stocks are carrying it", "Impossible"], 1,
      "Narrow. The index is held up by a few heavyweights while most stocks fell.")),
    ("Repo rate", "The interest rate at which the RBI lends money to banks.",
     "A repo rate cut makes loans cheaper: usually good for banks, autos and real estate. A hike does the "
     "opposite. The RBI's Monetary Policy Committee decides it about every two months.",
     ("The RBI cuts the repo rate. Which sector usually cheers the most?",
      ["Real estate", "Gold miners", "IT exporters"], 0,
      "Real estate (and autos, banks): cheaper home and vehicle loans boost demand.")),
    ("CPI inflation", "How fast prices of everyday things (food, fuel, rent) are rising, released monthly.",
     "The RBI aims for 4% inflation. High inflation means rate cuts are less likely, which markets dislike.",
     ("Inflation comes in much higher than expected. What does the market usually fear?",
      ["Rate cuts", "No rate cuts, or even hikes", "A stock split"], 1,
      "High inflation keeps the RBI from cutting rates, which weighs on rate-sensitive stocks.")),
    ("GDP growth", "How fast India's economy (total goods and services) is growing, released every quarter.",
     "Faster GDP growth supports company profits over time. India is among the fastest-growing large economies, "
     "which is a big reason foreign investors want to own Indian shares.",
     ("Why does GDP growth matter for the stock market over the long run?",
      ["It sets the repo rate", "It supports company sales and profits", "It fixes the VIX"], 1,
      "A growing economy means more sales and profits, and profits drive share prices over time.")),
    ("Quarterly results", "Every 3 months, listed companies report sales, profit and margins.",
     "Prices move on results versus expectations, not on the number alone. 'Profit up 20%' can still fall if "
     "the market expected 30%.",
     ("Profit rose 15%, but analysts expected 25%. The share price will most likely...",
      ["Rise because profit grew", "Fall because it missed expectations", "Stay exactly the same"], 1,
      "Markets trade on surprises. A miss versus expectations often sends the price down.")),
    ("Order win", "A company announces it has won a contract (common for infra, defence, capital goods).",
     "Compare the order size with the company's yearly sales: a ₹500 crore order matters a lot for a ₹1,000 "
     "crore company and almost nothing for a ₹1 lakh crore company.",
     ("A ₹300 crore order is biggest news for which company?",
      ["One with ₹600 crore yearly sales", "One with ₹60,000 crore yearly sales", "Same for both"], 0,
      "For the small company it is half a year's sales; for the giant it is a rounding error.")),
    ("P/E ratio", "Price ÷ earnings per share: how many years of today's profit you pay for the share.",
     "A high P/E means investors expect fast growth. Compare P/E with the company's own history and its "
     "sector, not across sectors.",
     ("A stock trades at ₹500 and earned ₹25 per share last year. Its P/E is...",
      ["12.5", "20", "25"], 1, "500 ÷ 25 = 20.")),
    ("Support and resistance", "Support: a price where buyers stepped in before. Resistance: where sellers did.",
     "Swing traders buy near support with a stop just below it, and expect selling near resistance. A clean "
     "break above resistance on high volume is a breakout.",
     ("A stock bounced from ₹200 three times. ₹200 is its...",
      ["Resistance", "Support", "Target"], 1, "Support: buyers have defended that level repeatedly.")),
    ("Volume", "How many shares changed hands in a day.",
     "Price moves on high volume are more trustworthy: big investors are involved. A breakout on low volume "
     "often fails.",
     ("A breakout happens on volume 3× the 20-day average. That is a sign of...",
      ["Weak interest", "Strong buying interest", "A data error"], 1,
      "High volume shows real buying, often by institutions.")),
    ("Moving averages", "The average closing price over the last N days (50-day, 200-day).",
     "Price above a rising 200-day average = long-term uptrend. The 50-day shows the medium-term trend. "
     "Professionals avoid buying stocks below a falling 200-day average.",
     ("A stock is below its falling 200-day average. A swing trader usually...",
      ["Buys it aggressively", "Avoids it or waits", "Doubles the position size"], 1,
      "Below a falling 200-day average the long-term trend is down; most setups fail there.")),
    ("RSI", "Relative Strength Index (0-100): how strong recent up-moves are compared with down-moves.",
     "Above 70 = stretched after a sharp rise; below 30 = stretched after a sharp fall. In strong uptrends RSI "
     "can stay above 70 for weeks, so it is not a sell signal on its own.",
     ("RSI is 78 in a strong uptrend. Is that alone a reason to sell?",
      ["Yes, always", "No, strong trends can stay above 70", "Only on Mondays"], 1,
      "Overbought can stay overbought. Use it with trend and price, not alone.")),
    ("Risk-reward", "How much you can gain versus how much you risk on a trade.",
     "With a 1:2 risk-reward you can be wrong more than half the time and still make money. That is why the "
     "app plans targets 2× and 3× the risk.",
     ("You risk ₹10 a share to make ₹30. Your risk-reward is...",
      ["1:3", "3:1", "1:1"], 0, "Risk 10, reward 30 = 1:3.")),
    ("Rupee and the dollar (USD/INR)", "How many rupees one US dollar costs.",
     "USD/INR going up = rupee weaker. A weak rupee helps exporters (IT, pharma) and hurts importers (oil "
     "companies, airlines) and makes imported goods costlier.",
     ("USD/INR moves from 84 to 86. Who usually benefits?",
      ["Oil importers", "IT exporters", "Airlines"], 1,
      "IT exporters: each dollar they earn now converts to more rupees.")),
    ("Crude oil", "The price of oil; India imports most of its oil (around 85%).",
     "Costlier crude hurts India: higher fuel costs, inflation and a weaker rupee. Paint, tyre, airline and "
     "oil-marketing companies feel it most. Cheaper crude is good news for India.",
     ("Crude oil jumps 8% in a week. Which stocks usually suffer?",
      ["Paint and airline companies", "Oil exploration companies", "Gold ETFs"], 0,
      "Oil is a big raw material for paints and fuel cost for airlines.")),
    ("Gold", "A safe-haven asset people buy when they are worried.",
     "Gold often rises when stock markets or the world economy look shaky, and when the dollar weakens. "
     "Indians also buy for weddings and festivals.",
     ("Stock markets fall sharply on war news. Gold usually...",
      ["Falls too", "Rises as a safe haven", "Is not traded"], 1,
      "Worried investors move money to gold.")),
    ("US Fed", "America's central bank, which sets US interest rates.",
     "When the Fed cuts rates, money tends to flow into emerging markets like India (good for FIIs buying). "
     "Rate hikes pull money back to the US.",
     ("The US Fed raises rates sharply. What usually happens to FII flows into India?",
      ["They rise", "They fall as money returns to the US", "No link"], 1,
      "Higher US rates make US bonds attractive, so foreign money often leaves emerging markets.")),
    ("Large, mid and small caps", "Companies grouped by size (market value): top 100, next 150, and the rest.",
     "Small caps rise faster in good times and fall harder in bad times. When small caps beat the Nifty, "
     "traders are in a risk-taking mood.",
     ("Small caps fell 3% while the Nifty fell 0.5%. What does this show?",
      ["Traders are cutting risk", "Small caps are safer", "Nothing"], 0,
      "Risky small caps get sold first when traders get nervous.")),
    ("Block and bulk deals", "Large trades by big investors, disclosed by the exchanges.",
     "A well-known fund buying a big block can signal confidence; promoters selling a large stake can be a "
     "warning. Always check who bought and who sold.",
     ("A promoter sells 10% of their stake in a bulk deal. A careful investor should...",
      ["Ignore it", "Find out why before buying", "Buy immediately"], 1,
      "Promoters know the business best; ask why they are selling.")),
    ("Promoter pledging", "Promoters borrowing money by pledging their shares as security.",
     "High pledging is risky: if the share falls, lenders may sell the pledged shares, pushing the price down "
     "further.",
     ("Why is a high promoter pledge risky?",
      ["Lenders may sell shares if the price falls", "It raises dividends", "It is illegal"], 0,
      "A falling price can trigger forced selling by lenders.")),
    ("ASM / GSM lists", "Exchange surveillance lists for stocks with unusual price moves or weak finances.",
     "Stocks on these lists have extra trading restrictions. The app flags them as high risk.",
     ("A stock is on the NSE ASM list. What does that mean?",
      ["The exchange is watching it for unusual moves", "It is in the Nifty 50", "It pays a dividend"], 0,
      "Surveillance lists are a caution sign.")),
    ("Dividend and record date", "A cash payout to shareholders; you must own the share before the record date.",
     "On the ex-dividend date the share price drops by about the dividend amount, so buying just for the "
     "dividend gains nothing.",
     ("A stock pays a ₹10 dividend. On the ex-date the price usually...",
      ["Rises ₹10", "Falls about ₹10", "Doesn't change"], 1,
      "The cash leaves the company, so the price adjusts down.")),
    ("Bonus and split", "Extra free shares (bonus) or dividing each share into smaller ones (split).",
     "Neither changes the company's value: you get more shares at a lower price. They make shares more "
     "affordable and are a sign of management confidence, not free money.",
     ("You own 100 shares at ₹1,000 and there's a 1:1 bonus. You now have...",
      ["100 shares at ₹2,000", "200 shares at about ₹500", "200 shares at ₹1,000"], 1,
      "Twice the shares at half the price: the value stays about ₹1 lakh.")),
    ("Budget day", "The Union Budget (usually 1 February): government spending and tax plans for the year.",
     "Sectors that get more spending (infra, defence, railways) often rally; tax changes hit specific stocks. "
     "Expect big swings that day.",
     ("The budget raises spending on railways sharply. Which stocks may react first?",
      ["Railway and infra stocks", "IT services", "FMCG"], 0, "More government orders for those companies.")),
    ("F&O expiry", "The day futures and options contracts end (weekly for indices).",
     "Expiry days can bring sharp, odd moves as traders close positions. Swing traders shouldn't read too much "
     "into one expiry-day move.",
     ("Why can the market move sharply on F&O expiry days?",
      ["Traders close or roll big positions", "Companies announce results", "The RBI meets"], 0,
      "Large positions being closed can push prices around.")),
    ("Sector rotation", "Money moving from one sector to another as conditions change.",
     "When IT falls and banks rise on the same day, money is rotating, not leaving the market. Spotting which "
     "sector money moves into is a key skill.",
     ("IT falls 2%, banks rise 2%, Nifty flat. Best description?",
      ["Panic selling", "Sector rotation", "A market holiday"], 1,
      "Money moved from IT into banks; the total barely changed.")),
    ("Bull and bear market", "Bull: prices rising over months. Bear: falling 20% or more from the top.",
     "A 10% fall is called a correction. Most of the time markets go up, but bear markets come every few "
     "years; stop-losses protect you.",
     ("The Nifty falls 12% from its peak. This is usually called...",
      ["A bear market", "A correction", "A bull run"], 1, "10-20% = correction; 20%+ = bear market.")),
    ("Trailing stop-loss", "A stop that moves up as the price rises, locking in profit.",
     "After Target 1, the app moves the stop to your buy price, so the rest of the trade can't turn into a "
     "loss. Never move a stop down.",
     ("You bought at ₹100 and the price is ₹120. Moving your stop to ₹100 means...",
      ["The trade can no longer lose", "You must sell now", "You doubled your risk"], 0,
      "A stop at the buy price makes it a risk-free trade (apart from costs and gaps).")),
]


# ------------------------------------------------------------------ helpers
def pct(x, d: int = 1) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:+.{d}f}%"


def _num(x, d: int = 0) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:,.{d}f}"


def size_word(chg: float) -> str:
    a = abs(chg)
    if a < 0.0025:
        return "flat"
    if a < 0.0075:
        return "small"
    if a < 0.015:
        return "solid"
    if a < 0.025:
        return "big"
    return "very big"


def word_for(date: str) -> tuple:
    """Word of the day: walks through the 30 words, one per trading day."""
    d = dt.date.fromisoformat(str(date)[:10])
    return WORDS[np.busday_count(dt.date(2026, 1, 1), d) % len(WORDS)]


# ------------------------------------------------------------------ building diary rows
def _download(period: str = "3mo") -> dict[str, pd.DataFrame]:
    from market import SECTORS, download_fresh
    tick = list(dict.fromkeys(list(CORE.values()) + list(SECTORS.values())))
    raw = download_fresh(tick, period)   # years cached for 6 hours in the app; only recent days re-downloaded
    out = {}
    for t in tick:
        try:
            df = raw[t].dropna(subset=["Close"])
            if len(df):
                df = df.copy()
                df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
                out[t] = df
        except KeyError:
            pass
    return out


def rows_from_prices(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One diary row per Nifty trading day, from index, sector and global prices."""
    from market import SECTORS
    nifty = data.get(CORE["nifty"])
    if nifty is None or len(nifty) < 3:
        return pd.DataFrame(columns=DIARY_COLS)
    c = nifty.Close
    ema50 = c.ewm(span=50, adjust=False).mean()
    sma200 = c.rolling(200, min_periods=60).mean()

    def same_days(s: pd.Series) -> pd.Series:
        """Day change on the Nifty's own trading days: blank when Yahoo has no price for that day or the day
        before, so an old move is never shown as today's."""
        return s.reindex(c.index).pct_change(fill_method=None)

    chg = {k: (same_days(data[t].Close) if k in INDIAN else data[t].Close.pct_change()) if t in data else None
           for k, t in CORE.items()}
    lvl = {k: (data[t].Close if t in data else None) for k, t in CORE.items()}
    sec_chg = {name: same_days(data[t].Close) for name, t in SECTORS.items() if t in data}
    rows = []
    for d in c.index[1:]:
        r = {"date": d.date().isoformat(), "nifty": float(c.loc[d]), "nifty_chg": float(chg["nifty"].loc[d]),
             "nifty_vs_ema50": float(c.loc[d] / ema50.loc[d] - 1),
             "nifty_vs_sma200": float(c.loc[d] / sma200.loc[d] - 1) if pd.notna(sma200.loc[d]) else np.nan}
        for k in ("banknifty", "midcap", "smallcap", "vix", "usdinr", "crude", "gold", "sp500"):
            s = chg[k]
            if s is None:
                continue
            if k in INDIAN:
                r[f"{k}_chg"] = float(s.loc[d])
                if k == "vix":
                    r[k] = float(lvl[k].reindex(c.index).loc[d])
            elif k in GLOBAL_OVERNIGHT:
                prior = s[s.index < d].dropna()      # the US session that ended before India opened
                r[f"{k}_chg"] = float(prior.iloc[-1]) if len(prior) else np.nan
            else:
                ss = s[s.index <= d].dropna()         # FX and commodities trade on other calendars
                r[f"{k}_chg"] = float(ss.iloc[-1]) if len(ss) and (d - ss.index[-1]).days <= 4 else np.nan
                if k in ("usdinr", "crude"):
                    lv = lvl[k][lvl[k].index <= d].dropna()
                    r[k] = float(lv.iloc[-1]) if len(lv) else np.nan
        moves = {n: float(s.loc[d]) for n, s in sec_chg.items() if d in s.index and pd.notna(s.loc[d])}
        if len(moves) >= MIN_SECTORS:
            best = max(moves, key=moves.get)
            worst = min(moves, key=moves.get)
            r.update(best_sector=best, best_sector_chg=moves[best], worst_sector=worst,
                     worst_sector_chg=moves[worst], sectors_up=sum(v > 0 for v in moves.values()),
                     sectors_total=len(moves),
                     sector_moves=json.dumps({k: round(v, 5) for k, v in moves.items()}))
        rows.append(r)
    return pd.DataFrame(rows).reindex(columns=DIARY_COLS)


def add_breadth_and_news(rows: pd.DataFrame) -> pd.DataFrame:
    """Today's breadth (from the evening scan) and company-news counts for each date we have news for."""
    rows = rows.copy()
    rows["top_news"] = rows["top_news"].astype(object)
    bf = RESULTS / "breadth.json"
    if bf.exists() and len(rows):
        b = json.loads(bf.read_text())
        m = rows.date == b.get("date")
        for k in ("pct_above_50", "pct_above_200", "advancers", "decliners", "new_highs", "new_lows"):
            if k in b:
                rows.loc[m, k] = b[k]
    nf = RESULTS / "company_news.csv"
    if nf.exists() and len(rows):
        try:
            n = pd.read_csv(nf)
            n["d"] = n.published.astype(str).str[:10]
            for d, g in n.groupby("d"):
                m = rows.date == d
                if not m.any():
                    continue
                rows.loc[m, "news_good"] = int((g.tone == "positive").sum())
                rows.loc[m, "news_bad"] = int((g.tone == "negative").sum())
                top = g[g.what.isin(["Results out", "Order win", "Acquisition / merger", "Default / insolvency",
                                     "Regulator action", "Rating upgrade", "Fund raise"])]
                top = top.drop_duplicates("company").head(3)
                rows.loc[m, "top_news"] = " ;; ".join(f"{r.company}|{r.what}|{r.tone}" for r in top.itertuples())
        except Exception as e:
            print("[daily] news:", e)
    return rows


def merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """New price rows win, but keep breadth/news values only the old row had (breadth can't be rebuilt)."""
    if old is None or old.empty:
        return new.reindex(columns=DIARY_COLS)
    if new is None or new.empty:
        return old.reindex(columns=DIARY_COLS)
    o = old.set_index("date").reindex(columns=DIARY_COLS[1:])
    n = new.set_index("date").reindex(columns=DIARY_COLS[1:])
    keep = ["pct_above_50", "pct_above_200", "advancers", "decliners", "new_highs", "new_lows", "news_good",
            "news_bad", "top_news"]
    o_same = o.loc[o.index.isin(n.index), keep]
    n[keep] = n[keep].astype(object).combine_first(o_same.astype(object)).reindex(n.index)[keep]
    out = pd.concat([o[~o.index.isin(n.index)], n]).sort_index()
    return out.reset_index().rename(columns={"index": "date"}).reindex(columns=DIARY_COLS)


def load_diary() -> pd.DataFrame:
    if DIARY.exists():
        try:
            return pd.read_csv(DIARY, dtype={"date": str}).reindex(columns=DIARY_COLS)
        except Exception:
            pass
    return pd.DataFrame(columns=DIARY_COLS)


def update(period: str = "3mo") -> pd.DataFrame:
    """Evening job: rebuild recent rows from prices, add breadth/news, save."""
    rows = add_breadth_and_news(rows_from_prices(_download(period)))
    d = merge(load_diary(), rows)
    RESULTS.mkdir(exist_ok=True)
    d.to_csv(DIARY, index=False, float_format="%.6g")
    return d


# ------------------------------------------------------------------ the 2-minute story
def _f(r, k):
    v = r.get(k) if hasattr(r, "get") else None
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


def story(r: pd.Series, hist: pd.DataFrame) -> dict:
    """Plain-language story of one day. Returns sections as markdown strings."""
    out = {}
    nc = _f(r, "nifty_chg") or 0.0
    up = nc > 0
    word = size_word(nc)
    best, worst = _f(r, "best_sector"), _f(r, "worst_sector")
    if word == "flat":
        head = f"The Nifty ended almost unchanged ({pct(nc, 2)}) at {_num(_f(r, 'nifty'))}."
    else:
        head = (f"A {word} {'up' if up else 'down'} day: the Nifty {'rose' if up else 'fell'} {pct(abs(nc), 2)[1:]} "
                f"to {_num(_f(r, 'nifty'))}.")
    if best and worst:
        head += f" **{best}** did best ({pct(_f(r, 'best_sector_chg'))}), **{worst}** did worst ({pct(_f(r, 'worst_sector_chg'))})."
    out["headline"] = head

    # what happened
    w = []
    bn, mid, sm = _f(r, "banknifty_chg"), _f(r, "midcap_chg"), _f(r, "smallcap_chg")
    if bn is not None:
        w.append(f"**Banks** (Bank Nifty) {pct(bn)}. Banks are about a third of the Nifty, so they often decide "
                 "its direction.")
    if mid is not None and sm is not None:
        small_better = (mid + sm) / 2 - nc
        tone = ("Smaller companies did **better** than the big ones: traders were willing to take risk."
                if small_better > 0.003 else
                "Smaller companies did **worse** than the big ones: traders were cutting risk."
                if small_better < -0.003 else "Small, mid and large companies moved roughly together.")
        w.append(f"**Midcaps** {pct(mid)}, **smallcaps** {pct(sm)}. {tone}")
    su, stt = _f(r, "sectors_up"), _f(r, "sectors_total")
    if su is not None and stt:
        w.append(f"**{int(su)} of {int(stt)} sectors** rose.")
    adv, dec = _f(r, "advancers"), _f(r, "decliners")
    if adv is not None and dec is not None and adv + dec > 0:
        ratio = (adv / dec) if dec else np.inf
        line = f"**Breadth:** {int(adv):,} stocks rose and {int(dec):,} fell"
        if nc > 0.0025 and dec > adv:
            line += (". The Nifty rose but **most stocks fell**: a *narrow* rally carried by a few big names. "
                     "That is weaker than it looks.")
        elif nc < -0.0025 and adv > dec:
            line += (". The Nifty fell but **most stocks rose**: the selling was limited to a few heavyweights, "
                     "so the market underneath was healthier than the index.")
        elif ratio >= 2 or ratio <= 0.5:
            line += f". That is a lopsided day ({'broad buying' if ratio >= 2 else 'broad selling'})."
        else:
            line += "."
        w.append(line)
    vix, vc = _f(r, "vix"), _f(r, "vix_chg")
    if vix is not None:
        mood = "calm" if vix < 13 else "normal" if vix < 18 else "nervous" if vix < 25 else "fearful"
        w.append(f"**India VIX** (the fear gauge) is {vix:.1f}{f' ({pct(vc)})' if vc is not None else ''}: "
                 f"a **{mood}** market.")
    out["what"] = w

    # possible reasons
    why = []
    sp = _f(r, "sp500_chg")
    if sp is not None and abs(sp) >= 0.007:
        why.append(f"**Global cue:** the US market (S&P 500) {'rose' if sp > 0 else 'fell'} {pct(abs(sp))[1:]} the "
                   "night before. Indian markets often open in the same direction.")
    cr, crc = _f(r, "crude"), _f(r, "crude_chg")
    if crc is not None and abs(crc) >= 0.015:
        why.append(f"**Crude oil** {'jumped' if crc > 0 else 'fell'} {pct(abs(crc))[1:]} (Brent ${_num(cr, 1)}). "
                   + ("India imports most of its oil, so costlier crude is bad news: it raises costs and inflation."
                      if crc > 0 else "Cheaper oil is good news for India: lower costs and inflation."))
    fx, fxc = _f(r, "usdinr"), _f(r, "usdinr_chg")
    if fxc is not None and abs(fxc) >= 0.002:
        why.append(f"**Rupee** {'weakened' if fxc > 0 else 'strengthened'} to {_num(fx, 2)} per dollar. "
                   + ("A weaker rupee helps exporters such as IT and pharma, and often goes with foreign "
                      "investors selling." if fxc > 0 else
                      "A stronger rupee often goes with foreign money coming in."))
    gc = _f(r, "gold_chg")
    if gc is not None and abs(gc) >= 0.01:
        why.append(f"**Gold** {pct(gc)}: " + ("investors looking for safety." if gc > 0 else
                                               "less demand for safety."))
    if best and abs(_f(r, "best_sector_chg") or 0) >= 0.005 and best in SECTOR_WHY:
        why.append(f"**Why {best} could move:** {SECTOR_WHY[best]}.")
    if worst and worst != best and abs(_f(r, "worst_sector_chg") or 0) >= 0.005 and worst in SECTOR_WHY:
        why.append(f"**Why {worst} could move:** {SECTOR_WHY[worst]}.")
    tn = _f(r, "top_news")
    if tn:
        items = [x.split("|") for x in str(tn).split(" ;; ") if x.count("|") == 2]
        if items:
            why.append("**Company news in focus:** " + "; ".join(
                f"{'🟢' if t == 'positive' else '🔴' if t == 'negative' else '⚪'} {c} ({wh.lower()})"
                for c, wh, t in items) + ". See the Company news tab for what each one means.")
    if not why:
        why.append("No big global or currency move today: the market moved mostly on its own flows and "
                   "stock-specific news.")
    out["why"] = why

    # trend & what it means for swing traders
    t = []
    e50, s200 = _f(r, "nifty_vs_ema50"), _f(r, "nifty_vs_sma200")
    if e50 is not None:
        t.append(f"The Nifty is **{abs(e50):.1%} {'above' if e50 > 0 else 'below'} its 50-day average** "
                 f"({'medium-term uptrend' if e50 > 0 else 'medium-term downtrend'})"
                 + (f" and {abs(s200):.1%} {'above' if s200 > 0 else 'below'} its 200-day average." if s200 is not None else "."))
    h = hist[hist.date <= r["date"]].tail(21) if len(hist) else hist
    if len(h) >= 5 and pd.notna(h.nifty.iloc[-1]):
        wk = h.nifty.iloc[-1] / h.nifty.iloc[-min(6, len(h))] - 1
        mo = h.nifty.iloc[-1] / h.nifty.iloc[0] - 1
        upd = int((h.nifty_chg > 0).sum())
        t.append(f"Last 5 sessions: {pct(wk)}. Last {len(h)} sessions: {pct(mo)}, with {upd} up days.")
    p50 = _f(r, "pct_above_50")
    from swing import MIN_BREADTH
    if p50 is not None and e50 is not None:
        ok = p50 * 100 >= MIN_BREADTH and e50 > 0
        t.append(f"**For swing traders:** {p50:.0%} of stocks are above their 50-day average and the Nifty is "
                 f"{'above' if e50 > 0 else 'below'} its own. "
                 + ("Conditions allow new swing trades: most stocks are trending up." if ok else
                    f"The app holds back new swing trades until at least {MIN_BREADTH:.0f}% of stocks are above "
                    "their 50-day average and the Nifty is above its own, because most setups fail in weak "
                    "markets. Use this time to practise."))
    out["trend"] = t

    # debate facts
    f = [f"Nifty: {_num(_f(r, 'nifty'))} ({pct(nc, 2)} today)"]
    if best:
        f.append(f"Best sector: {best} {pct(_f(r, 'best_sector_chg'))}; worst: {worst} {pct(_f(r, 'worst_sector_chg'))}")
    if adv is not None and dec is not None:
        f.append(f"Breadth: {int(adv):,} up vs {int(dec):,} down")
    elif vix is not None:
        f.append(f"India VIX: {vix:.1f}")
    if len(h) >= 5:
        f.append(f"Nifty over the last {len(h)} sessions: {pct(h.nifty.iloc[-1] / h.nifty.iloc[0] - 1)}")
    out["facts"] = f[:4]
    return out


def weekly_recap(hist: pd.DataFrame, n: int = 5) -> dict | None:
    h = hist.dropna(subset=["nifty"]).tail(n + 1)
    if len(h) < 3:
        return None
    w = h.iloc[1:]
    out = {"from": w.date.iloc[0], "to": w.date.iloc[-1],
           "nifty": h.nifty.iloc[-1] / h.nifty.iloc[0] - 1,
           "best_day": (w.date.loc[w.nifty_chg.idxmax()], w.nifty_chg.max()),
           "worst_day": (w.date.loc[w.nifty_chg.idxmin()], w.nifty_chg.min()),
           "up_days": int((w.nifty_chg > 0).sum()), "days": len(w)}
    tot: dict[str, float] = {}
    for s in w.sector_moves.dropna():
        for k, v in json.loads(s).items():
            tot[k] = (1 + tot.get(k, 0)) * (1 + v) - 1
    if tot:
        out["best_sector"] = max(tot.items(), key=lambda kv: kv[1])
        out["worst_sector"] = min(tot.items(), key=lambda kv: kv[1])
    for k in ("usdinr", "crude", "vix"):
        s = h[k].dropna()
        if len(s) >= 2:
            out[k] = (s.iloc[0], s.iloc[-1])
    return out


# ------------------------------------------------------------------ daily quiz
def quiz(r: pd.Series, hist: pd.DataFrame, n: int = 5) -> list[tuple[str, list[str], int, str]]:
    """Questions about the day, the word of the day, and one memory question from about a week ago.
    Same questions for everyone on the same day (seeded by the date)."""
    rnd = random.Random(f"aasha-{r['date']}")
    qs: list[tuple[str, list[str], int, str]] = []

    def add(q, correct, wrong, why):
        opts = [correct] + [w for w in wrong if w != correct][:3]
        rnd.shuffle(opts)
        qs.append((q, opts, opts.index(correct), why))

    nc = _f(r, "nifty_chg")
    if nc is not None:
        buckets = ["Fell more than 1%", "Fell 0.25-1%", "Almost flat (within ±0.25%)", "Rose 0.25-1%",
                   "Rose more than 1%"]
        b = 0 if nc < -0.01 else 1 if nc < -0.0025 else 2 if nc <= 0.0025 else 3 if nc <= 0.01 else 4
        add("How did the Nifty 50 do on this day?", buckets[b], [x for x in buckets if x != buckets[b]][:3],
            f"It moved {pct(nc, 2)}. Knowing the day's move to the nearest half percent is the first thing "
            "people ask in any market discussion.")
    from market import SECTORS
    best = _f(r, "best_sector")
    if best:
        others = [s for s in SECTORS if s != best]
        rnd.shuffle(others)
        add("Which sector did best?", best, others[:3],
            f"{best} {pct(_f(r, 'best_sector_chg'))}. " + (SECTOR_WHY[best][0].upper() + SECTOR_WHY[best][1:] + "."
                                                            if best in SECTOR_WHY else ""))
    adv, dec = _f(r, "advancers"), _f(r, "decliners")
    if adv is not None and dec is not None:
        more_up = adv > dec
        add("Under the surface, were more stocks rising or falling?",
            "More stocks rose" if more_up else "More stocks fell",
            ["More stocks fell" if more_up else "More stocks rose", "Exactly equal"],
            f"{int(adv):,} rose and {int(dec):,} fell. The index can hide what most stocks are doing; breadth "
            "shows the real mood.")
    fxc, crc = _f(r, "usdinr_chg"), _f(r, "crude_chg")
    if fxc is not None and abs(fxc) >= 0.001:
        weaker = fxc > 0
        add(f"USD/INR moved {pct(fxc, 2)} to {_num(_f(r, 'usdinr'), 2)}. What happened to the rupee?",
            "It got weaker" if weaker else "It got stronger",
            ["It got stronger" if weaker else "It got weaker", "No change"],
            "More rupees per dollar = weaker rupee. " + ("Good for IT and pharma exporters, bad for oil importers."
                                                         if weaker else "Imports get cheaper; exporters earn a little less."))
    elif crc is not None:
        add(f"Brent crude moved {pct(crc)}. For India, costlier oil is generally...",
            "Bad: India imports most of its oil", ["Good: India exports most of its oil", "Irrelevant"],
            "India imports around 85% of its crude, so higher prices raise costs, inflation and the import bill.")
    vix = _f(r, "vix")
    if vix is not None and len(qs) < n - 1:
        mood = "Calm" if vix < 13 else "Normal" if vix < 18 else "Nervous"
        add(f"India VIX is {vix:.1f}. How would you describe the market mood?", mood,
            [m for m in ["Calm", "Normal", "Nervous"] if m != mood],
            "Rough guide: below 13 calm, 13-18 normal, above 18 nervous.")
    term, meaning, _, wq = word_for(r["date"])
    q, opts, a, why = wq
    qs.append((f"Word of the day, {term}: {q}", list(opts), a, why))
    # memory: about a week ago
    past = hist[(hist.date < r["date"])].dropna(subset=["nifty_chg"]).tail(6)
    if len(past) >= 5 and pd.notna(past.best_sector.iloc[0]):
        p = past.iloc[0]
        others = [s for s in SECTORS if s != p.best_sector]
        rnd.shuffle(others)
        add(f"Memory check: on {p.date}, which sector led the market?", p.best_sector, others[:2],
            f"{p.best_sector} ({pct(p.best_sector_chg)}), and the Nifty moved {pct(p.nifty_chg, 2)}. "
            "Remembering a few past days gives you examples to back your points.")
    return qs[: n + 1]


if __name__ == "__main__":
    d = update()
    print(f"[daily] diary has {len(d)} days, latest {d.date.max() if len(d) else '-'}")
