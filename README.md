# Aasha Signals

*by Aasha Anna* · Made for Ruhi & Jai Veer


Scans every NSE stock once a day and lists the ones in a strong, sustained uptrend, the kind of
pattern SG Mart showed during its run. A dashboard shows the daily picks, charts, key company info
and a live tracker that refreshes every minute.

## 1. Install (one time)

You need Python 3.10 or newer (https://www.python.org/downloads/; on Windows tick "Add Python to PATH").

```
cd momentum-scanner
pip install -r requirements.txt
```

## 2. Open the dashboard

```
streamlit run app.py
```

Your browser opens at http://localhost:8501. Click **Run scan now** in the sidebar.
Try **Starter list** first (about 1 minute), then **Full NSE list** (about 2,000+ stocks, 5 to 10 minutes).

Tabs:
- **Today's picks**: stocks that pass the filters, sorted by score, with signals such as
  *52W breakout*, *Volume surge*, *Stage-2 trend*, *Multibagger pace*, and a **New** tick for
  stocks that qualified today but not in the previous scan.
- **Stock detail**: candlestick chart with 20/50 EMA and 200 SMA, volume, and key info
  (sector, market cap, P/E, ROE, debt/equity, growth). Type any ticker, e.g. `SGMART`.
- **Live tracker**: your watchlist plus today's top 10, refreshed every 60 seconds during market
  hours, with alerts when a stock is up more than your chosen % or hits a new 52-week high.
- **Consistency history**: after a few days of scans, shows which stocks keep qualifying day after
  day. Sustained momentum shows up here.

## 3. Run it every day automatically (optional)

The scan without the dashboard: `python scanner.py` (or `python scanner.py --starter`).
Results are saved in `results/latest.csv` and `results/scan_YYYY-MM-DD.csv`.

- **Windows**: Task Scheduler, Create Basic Task, Daily, 4:15 PM, weekdays, action: `run_daily.bat`.
- **Mac/Linux**: `crontab -e` and add `15 16 * * 1-5 /full/path/to/run_daily.sh`.

### Telegram alerts (optional)
Create a bot with @BotFather, get your chat id (message @userinfobot), then set two environment
variables before running the scan: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Each scan then sends
you the top 15 picks.

## How stocks are picked

Each stock gets a score out of 100:

| Part | Weight | What it measures |
|---|---|---|
| RS rating | 35% | Weighted 3/6/9/12-month return, ranked 1-99 against every stock scanned |
| Trend checks | 25% | 8 checks: price above 150 & 200 SMA, 150 > 200 SMA, 200 SMA rising, 50 EMA > 150 SMA, price above 50 EMA, 30%+ above 52W low, within 25% of 52W high, RS ≥ minimum |
| Near 52W high | 15% | Closer to the high scores more |
| Volume expansion | 10% | 20-day average volume vs 100-day |
| ADX | 10% | Trend strength |
| Up months | 5% | Share of the last 12 months that closed higher |

A stock **qualifies** when RS ≥ 70, at least 6 of 8 trend checks pass, price ≥ ₹1 and average daily
traded value ≥ ₹0.5 crore. All of these can be changed in the sidebar (or with `--min-price`,
`--min-turnover` on the command line). The minimum price is kept low on purpose so early-stage small
caps are not filtered out; the traded-value filter keeps out stocks too illiquid to buy or sell.

## Notes

- Data comes free from Yahoo Finance. Intraday prices can lag a few minutes, and occasionally a
  small cap has gaps. Stocks with less than about 6 months of history (recent IPOs) are skipped.
- BSE-only stocks: add the BSE code with `.BO` to `my_tickers.txt` (e.g. `512329.BO`). If a
  symbol shows no data on `.NS`, try its BSE code.
- The full NSE list is downloaded from NSE's site each run and cached; if that download fails, the
  scanner uses the last cached copy or the bundled list of ~300 stocks.
- This is a screening tool: it finds stocks already trending, it does not predict them.

## Desktop icon

- **Windows**: right-click `install_desktop_icon.ps1` > *Run with PowerShell*. A **Aasha Signals**
  icon appears on your desktop; double-click it to open the app.
- **Mac**: in Terminal, `bash install_desktop_icon_mac.sh`. A **Aasha Signals** app appears on your desktop.

## Fundamentals, shareholding and verdict

For the top picks (100 by default, set in the sidebar or with `--fund-top`), each scan also adds:
business brief and sector, market cap, P/E, ROE, ROCE, debt/equity, 3-year sales and profit growth,
promoter / FII / DII / public holding with the change over the last year, upcoming corporate actions
(dividend, bonus, split, board meetings, results date) and a strict **Strong / Average / Weak** verdict.
Data comes from screener.in, Yahoo Finance and NSE, and is cached for 3 days.
Test one stock: `python fundamentals.py SGMART.NS`

## Stock search

The **Stock search** tab: type any NSE company name or symbol (or a BSE code + `.BO`) to see
- **Trend stage**: Uptrend, Consolidation or Downtrend, with the reason, short/medium/long-term
  direction, support and resistance (40-day range) and how the stage changed month by month
- business description, full fundamentals, strict verdict, shareholding changes, quarterly results
- peers comparison (from screener.in)
- past performance: returns from 1 week to 5 years, max drawdown, calendar-year returns, and how the
  price moved after each of the last results
- future & plans: upcoming corporate actions, analyst targets (where available), recent NSE
  announcements about expansion, orders, acquisitions or fund raising, and links to concall
  transcripts and annual reports
Test one stock from the command line: `python stock_report.py SGMART`

## Mutual funds and bulk/block deals

- **MF %**: total holding of mutual fund schemes that each own at least 1% (screener.in only names
  holders above 1%), the change over a year, number of schemes and the top 3 funds.
- **Bulk / block deals**: from NSE, last 90 days in the picks table (count, net buy minus sell in
  ₹ crore, latest deal) and the last 12 months in Stock search > Bulk & block deals.
Test: `python deals.py SGMART`

## v5: swing trades, company red flags, commodities, market overview

- **Market** tab: Nifty, Bank Nifty, midcaps, smallcaps and India VIX with their trend stage; market
  breadth (share of stocks above their 200/50-day averages, new highs vs lows); sector strength.
- **Swing trades** tab: today's short-term setups (base breakout, pullback to 20 EMA, tight setup near
  highs, momentum burst, oversold in uptrend), each with entry, stop-loss, target, position size for
  your capital and risk %, and the setup's 2-year win rate on that stock and across all stocks.
- **Company check**: Clean / Caution / High risk, from NSE ASM/GSM surveillance lists, promoter pledging,
  operating cash flow vs profit, promoter selling, institutional presence, micro-cap size and extreme P/E.
- **Commodities** tab: gold, silver, crude, Brent, natural gas, copper, aluminium, platinum in ₹ (from
  international futures and USD/INR), plus Gold and Silver BeES, with trend stage and swing setups.
- The scan now covers the full NSE list and fetches company data for up to 400 picks.

## Share it with friends (free, online)

The repository includes a daily GitHub Action (`.github/workflows/daily-scan.yml`) that runs the full scan
after market close and saves the results here, so the online app always has fresh picks.

1. Go to https://share.streamlit.io and sign in with GitHub.
2. Click **Create app** > **Deploy a public app from GitHub**.
3. Repository: `ramidiassociates-coder/momentum-scanner`, branch `main`, main file `app.py`.
   Under *Advanced settings* pick Python 3.12. Click **Deploy**.
4. Share the link it gives you (`https://<name>.streamlit.app`).

To run the first scan right away: on GitHub open **Actions** > **Daily scan** > **Run workflow**.

## v6: same list for everyone, RSI divergence, mutual funds

**Same swing list for everyone.** The online app and the desktop app both read the shared daily scan
(`results/` in this repo, refreshed by the 4:45 PM IST GitHub Action). The sidebar toggle
"Use the shared daily scan" is on by default; turn it off only if you want to run a private scan on your PC.

**RSI bullish divergence setup.** Price makes a lower swing low while RSI(14) makes a higher low
(two completed swings, 5–60 sessions apart). It triggers only when a close breaks above the swing high
between the two lows, on at least 1.5x the 20-day average volume, with a real candle body (not a doji),
rising 50 EMA and close above the 20 EMA, and not more than 3% past the trigger. Stop goes under the
divergence low, target 2R. The swing checker also shows context: RSI level, 9/21 EMA, 50/200 golden or
death cross, bearish divergence warnings and doji days.

**Mutual fund screener.** Uses free AMFI NAV data for every open-ended growth scheme: 1M to 5Y returns,
rank inside its category, consistency, rolling 3-year returns, volatility, worst fall and Sharpe ratio.
Expense ratio is not in the free AMFI data, so check it on the AMC site.
Past returns don't guarantee future returns. In India, recommending mutual funds to clients
generally needs an AMFI ARN (distributor) or SEBI RIA registration.

## v7: Technical analysis tab and BUY / HOLD / SELL rating

A new **Technical analysis** tab: pick any stock and see price with 20/50/200-day averages, support and
resistance, volume, RSI, MACD and the rating history, each with a plain-language note on what it shows today.

The **BUY / HOLD / SELL rating** (also shown in Stock search and the swing checker) is a scorecard of 9 checks:
200-day trend (±2), golden/death cross, price vs 50 EMA, 20 EMA direction, MACD vs signal, RSI zone,
6-month return, distance from the 52-week high and up-day vs down-day volume (±1 each).
Score ≥ +6 is BUY, ≤ −4 is SELL, otherwise HOLD. A BUY becomes HOLD when the price is more than 20% above
its 50 EMA or RSI is above 80 (don't chase). `python technical.py --backtest` tests the rating on cached NSE
prices and saves `results/rating_backtest.csv`, which the app shows under each rating. Not investment advice.

## v8: mobile view

A "📱 Mobile view" switch at the top of the page (off by default, so the PC layout is unchanged) gives a compact
layout: short tab names, key table columns only, smaller charts, metrics two per row. Turning it on adds
`?mobile=1` to the link, so friends can bookmark or add that link to their home screen
(Android Chrome ⋮ → Add to Home screen; iPhone Safari Share → Add to Home Screen).

## v9: find any fund, best funds by category, auto-refresh

- **Find any fund**: search all ~3,600 open-ended growth schemes by name (old names like "Bluechip" map to the
  new "Large Cap" names), with 3Y rank inside the category and full risk details.
- **Best funds by category**: only funds with 5+ years of history, scored inside their category on 5Y and 3Y
  returns, typical and worst rolling 3-year returns over up to 10 years, worst fall, volatility and how often
  they beat the category's middle fund. Direct and Regular plans are ranked separately (`results/mf_best.csv`).
- AMFI's newer category headings ("Income/Debt Oriented Schemes - ...", "Index Funds - ...") are mapped onto
  the SEBI categories so every fund is ranked against all its real peers.
- The app refreshes itself every 5 minutes (sidebar switch). Prices and indices refresh; the scan lists
  change once a day after the 4:45 PM scan.

## v10: Derivatives (options strategy helper)

The **Derivatives** tab (F&O on mobile) shows the Nifty 50 / Bank Nifty option chain from NSE (refreshed every
30 seconds while open; PCR, max pain, biggest call/put OI, ATM IV) and builds defined-risk strategies for a chosen
view (bull call spread, bear put spread, iron condor, long straddle) with payoff chart, max profit/loss,
breakevens and lot size. If NSE blocks the request, premiums are estimated from India VIX (clearly labelled).
For tick-by-tick data, connect a broker API: keys go in `.streamlit/secrets.toml` (never commit it), see
`derivatives.py`. Showing real-time exchange data publicly may need an NSE licence. Not advice: SEBI found about
9 in 10 individual F&O traders lose money.

## v11: daily e-mail update and festival greetings

- Sign-up form (Market tab and How it works tab): name, e-mail, optional WhatsApp number, consent tick box.
  Sign-ups go to **your own private Google Sheet** through a small Apps Script (`docs/subscribers_apps_script.gs`);
  nothing about subscribers is stored in this repository.
- `notify.py` sends a short note every weekday after the scan (market mood, breadth, number of swing setups and
  momentum stocks, leading sectors, app link, disclaimer). **No stock names, prices or buy/sell calls.**
  `festivals.csv` lists greeting dates (add festivals that follow the lunar calendar each year); the
  "Festival greetings" workflow sends them at 8 AM IST, weekends included.
- Every e-mail has a one-click unsubscribe link (signed, so nobody can unsubscribe someone else).
- "Today's update (copy & forward)" box in How it works: the same note, ready to paste into WhatsApp.
- Secrets (GitHub > Settings > Secrets > Actions, and the same names in Streamlit secrets):
  `SUBSCRIBERS_URL`, `SUBSCRIBERS_KEY`, `SMTP_USER`, `SMTP_PASS` (Gmail app password), `APP_URL`, `UNSUB_SECRET`.
  Until they are added, sending is skipped and the form says "sign-ups open soon".
- Limits: Gmail sends to about 500 people a day, Brevo's free plan about 300. For 1,000+ people use a paid plan.

F&O: lot sizes updated to Nifty 65 / Bank Nifty 30 (NSE circular, Jan 2026 series); clearer message when NSE
blocks the option chain, and the refusal is remembered for 5 minutes; days to expiry defaults to the next real
expiry (Nifty weekly Tuesday, Bank Nifty last Tuesday of the month).

## v12: premium look

Hero header with an animated rising-chart backdrop and today's market chips (mood, rose/fell, new highs),
gold-on-navy theme, Inter font, pill-style tabs, card-style metrics, rounded tables/charts/expanders, and a
matching chart theme. Same layout and features on PC and in Mobile view; animations switch off for people who
turn on "reduce motion".

## v13: grand look

Full-screen chart backdrop that changes with each tab (candlesticks for Market, rising lines for Picks, swing
waves, magnifier for Search, RSI/MACD for Technical, payoff curves for F&O, gold bars for Commodities, growth
curves and coins for Funds, heartbeat for Live, heat-map calendar for History, formulas for Guide, scales for
About), behind a dark overlay so text stays readable. Vivid blue-purple-saffron hero with a glowing animated
border and sparkles, a scrolling index ticker, colourful metric cards, gradient headings and tab icons
(`theme.py`, pure SVG/CSS).

## v14: tap a stock to drill down

Tap any row in the sector lists (Market), Momentum picks, Swing trades (setups and watch list), Live tracker or
Consistency history and the app jumps to Stock search with that stock loaded (price chart, rating, trend stage,
fundamentals, red flags, results, news). A "← Back to …" button returns to where you were. On phones, tap a pick
and press "Full analysis".

## v15: launcher page (home-screen name and icon)

`site/` is a tiny page published by GitHub Pages (`.github/workflows/pages.yml`) at
https://ramidiassociates-coder.github.io/momentum-scanner/. It opens the Streamlit app full-screen and carries the
Aasha Signals name, gold icon and web-app manifest, so "Add to Home Screen" saves it properly (Streamlit's hosting
always shows its own icon). One-time: repo Settings > Pages > Source: **GitHub Actions**.

## v16: sign-in, paper trading, home-screen branding on the Streamlit link

- **Sign-in on first open** (only when the sheet secrets are set): name, e-mail (required), mobile (optional) and
  an opt-in tick box for the daily e-mail. Saved to the "Users" tab of the private sheet (count with
  `?action=users`). Remembered on the device (cookie on the app site; localStorage on the launcher page).
  Sidebar shows "Signed in as …" with Sign out.
- **Paper trading tab**: virtual ₹10 lakh per person (linked to their sign-in e-mail), buy any NSE stock or one of
  today's swing setups (stop and target pre-filled, quantity sized to risk 1%), automatic exit at stop/target,
  positions with P&L, trade history, win rate, reset. Saved in the "Paper" tab of the sheet (`paper.py`).
- The Streamlit page itself now carries the Aasha Signals title, apple-touch-icon and manifest, so "Add to Home
  Screen" from the old link also shows our name and icon where the browser allows.
- Needs the updated `docs/subscribers_apps_script.gs` deployed as a **new version** of the same deployment.

## v17: live track record, tax & money tools

- `track.py` logs every swing setup and every new momentum pick on the day it appears (results/signal_log.csv,
  committed daily) and the **Track record** tab (was Consistency history) follows each one with real prices:
  target hit / stop hit / time exit / open, win rate, average result vs the Nifty over the same days.
- **Tax & money tools** tab: capital gains tax on listed shares and equity funds (post-23 July 2024 rates,
  ₹1.25 lakh LTCG exemption, 2018 grandfathering, "hold N more days to save ₹X" hint), SIP & goal planner with
  yearly step-up and inflation, and a position-size calculator.

## v18: compare, price alerts, results calendar, leaderboard, Learn corner, Telugu / Hindi

- **Stock search → Compare 2-3 stocks**: rebased price chart and a side-by-side table of ratings and returns.
- **Price alerts by e-mail**: on any stock, "e-mail me when it reaches ₹N"; listed under Live → My price alerts.
  `alerts.py --check` runs every 30 minutes in market hours (`.github/workflows/alerts.yml`).
- **Results & dividends calendar**: `events.py` (in the daily scan) writes results/events.csv for large
  companies and today's picks; shown on the Market tab and on each stock.
- **Paper trading leaderboard**: opt-in, first name + initial only.
- **🎓 Learn corner** tab: 12 two-minute lessons (`learn.py`), each with a one-question quiz.
- **Language switch** (English / తెలుగు / हिंदी, `i18n.py`): tab names, hero, sign-in and key headings.
  Remembered per device (cookie) or set with `?lang=te` / `?lang=hi`.
- Alerts and the leaderboard need the **v3 Apps Script** (docs/subscribers_apps_script.gs): paste it, keep KEY,
  Deploy → Manage deployments → edit → New version.

## v19: Learn corner videos, What's new

- Each Learn corner lesson has a short narrated slide video (assets/learn/lesson_NN.mp4, about 1 minute,
  Aasha Signals branding, plays inside the app). Rebuild after editing learn.py with
  `python tools/make_learn_videos.py <voice.onnx>` (offline Piper TTS, voice "en-us-kathleen-low", CC0).
- "🆕 What's new" box at the top of the Market tab.

## v20: Long-term ideas tab, company info in Swing trades

- **🌳 Long-term ideas** tab: `longterm.py` (run in the daily scan) checks the ~350 most traded companies on
  nine plain rules (size, ROCE, ROE, debt, sales and profit growth, cash conversion, P/E, red flags) and ranks
  those that pass by a 0-100 quality score; size filter, near misses, tap a row for the full stock page.
- **Swing trades** table (PC and mobile) now shows Business, What they do, Size (large / mid / small cap) and
  market cap.
- Fixed: daily scan, price alert and greeting schedules re-saved under the owner's account so GitHub runs them.
- **Pop-up notices**: add an entry to `notices.json` (id, date, until, title, body in markdown) and every user sees
  it once, as a pop-up with an "OK, got it" button, between `date` and `until` (IST).
- **Automatic pop-ups** (`autonotices.py`, results/auto_notices.json; at most 3 a day, one per visit):
  8:45 AM results and ex-dividend dates today for the largest companies; 12:30 PM RBI policy decision from RBI's
  official press-release RSS feed (only on policy days); evening market wrap only on unusual days (Nifty ±1.5%+
  or very lopsided breadth). Nothing is guessed: if a source can't be read, no pop-up is made.

## v21: IPOs & GMP, IPO lesson

- **🆕 IPOs & GMP** tab: open, upcoming and recently listed IPOs (Mainboard / SME), price band, lot, minimum
  investment, GMP and GMP-based estimated listing price, listing gains. Data from the IPO Guru developer API
  (`ipo.py`, run with the pop-up workflow at 8:45 AM and 12:30 PM; needs the `IPOGURU_KEY` GitHub secret).
  Clear caution that GMP is unofficial and unregulated; attribution to IPO Guru as their terms require.
- Learn corner lesson 13: IPOs, how to apply and what GMP really means (with video).

## Keeping the app awake

Streamlit Community Cloud puts the app to sleep when nobody visits it for a while.
`.github/workflows/keep-awake.yml` runs every 6 hours, opens the app in a headless browser
(`tools/keep_awake.py`) and presses the "Yes, get this app back up!" button if the app is asleep.
To run it by hand: on GitHub open **Actions** > **Keep app awake** > **Run workflow**.

## Standard swing plan and option chain picker

- **One trade plan for every swing setup, stocks and commodities alike** (`swing.py`: `T1_R`, `T2_R`): stop-loss
  at the setup's chart level (never more than 10% below entry); **Target 1 = 2× the risk (1:2)**, sell half and
  move the stop on the rest to the buy price; **Target 2 = 3× the risk (1:3)**, sell the rest. The backtest
  follows the same plan, so win rate and average R reflect it. Older saved setup files are shown with the new
  targets too. The Commodities tab now lists entry, stop-loss, Target 1 and Target 2 for every commodity (the
  setup's levels when one fired today, otherwise a 2× ATR stop from today's close).
- **Option chain picker** (Derivatives tab): pick the index (Nifty 50, Bank Nifty, Fin Nifty, Midcap Nifty, Nifty
  Next 50), the expiry and a strike range (near the price, wider, widest, or your own range such as
  25,000–25,250). Every call and every put in that range is listed with expiry, premium, cost of one lot,
  breakeven, open interest and IV; tap one to see the cost, max loss, breakeven and payoff chart. Live premiums
  come from NSE when reachable, otherwise they are estimated from India VIX. To add another index with options,
  add a line to `INDEXES` in `derivatives.py`.

## Swing rules revised after a 6-year test (Dec 2026)

Live picks were hitting the stop-loss far more often than the targets, so every swing pattern was re-tested on
6 years of daily prices for ~2,000 NSE stocks (scripts and full result tables in `research/`). Findings:

- The old backtest bought at the signal day's close, which nobody can do after seeing the scan. With a realistic
  next-morning entry the old rules roughly broke even since mid-2024: about 40% winners and ~50% full stop-outs.
- Two things explained most stop-outs: **jumpy stocks** (average daily range above ~3% of the price hit any
  sensible stop on noise alone) and **weak markets** (when fewer than half of stocks are above their 50-day
  average, breakouts fail far more often). Oversold-bounce setups had no edge after costs in any variant.

New rules (`swing.py`): Nifty above its 50 EMA **and** at least 50% of liquid stocks above their 50 EMA; RS 90+;
average daily range at most 3%; entry is a buy-stop just above the signal day's high (no fill, no trade); stop
3× ATR below entry; Target 1 = 2R (sell half, stop to cost), Target 2 = 3R. "Oversold in uptrend" was removed and
High-risk companies go to the watchlist. The app's own code tested on 6 years: 54% winners, 29% full stop-outs,
+0.19R a trade, positive both before and after mid-2024, about 3 trades a month (none while the market is weak).

The Track record and "Still running" tables now follow the plan: Target 1 counts (half booked, rest at cost),
trades close on their last planned day, buy-stop entries that never trigger are shown as "Not triggered", and a
scan that runs before the day's prices are out can no longer log the previous day's setups twice.

## Company news for swing trades

- `news.py` collects important company news a few times a day (GitHub Actions) into `results/company_news.csv`:
  official **NSE** corporate announcements first, then **BSE** announcements, then headlines from Economic Times and
  Moneycontrol RSS. Each item is labelled 🟢 good (order win, new plant/capacity, acquisition, fund raise, bonus/split/
  buyback, approvals, strong results), 🔴 bad (fraud/probe, regulator action, auditor or CEO/CFO exit, promoter pledge
  or selling, default/insolvency, US FDA warning, weak results) or 🔵 check (results out, tax order, court case).
  Routine paperwork is ignored. If a source can't be read the others are used; if none can, the old file is kept.
  Test the labels with `python news.py --test`.
- **Swing tab:** a News column on every setup (🔴 bad news wins), a warning when a setup has bad news, an option to
  hide those, and a list of the news behind today's setups.
- **News-driven setups** (`news_swing.py`, after the daily scan, `results/news_swing.csv`): stocks with fresh good news
  that are not in the chart setups, where the price confirmed the news (closed up on 1.5×+ volume, above the 50-day
  average, RSI under 80, not 15%+ above the 20-day average, ATR under 5%, ₹5 Cr+ a day, market healthy, no bad news in
  10 days, not High risk). Same plan as other swings (buy above the high, stop below the news day's low, 2R/3R targets,
  10-day hold). Not backtested yet, so the app sizes them at half the usual risk.
- **📰 Company news tab:** good news, warnings and results/orders for the last 1-10 days, with search and links to
  the filings, marking stocks that are in today's swing lists.

## Daily practice (Learn tab)

Ten minutes a day to learn to read the Indian market:

- **Market story:** a plain-language brief of the day (Nifty, banks, mid/small caps, sectors, breadth, VIX,
  rupee, crude, gold, US cue, company news), the likely reasons, what it means for swing trading, 3 numbers to
  quote, a word of the day (30 words over a month) and a weekly recap.
- **Quiz:** questions from that day's real numbers, the word of the day, and a memory question from a week ago.
- **Swing practice:** a real past setup on a large NSE stock, shown up to the signal day (name and date
  hidden); predict the result, then reveal the rest of the chart.
- **My call:** predict the Nifty's next close (up or down) with a reason; it is checked the next day.
- **My progress:** streak, badges, scores, and which reasons work best for you. Saved for signed-in users
  (same private storage as paper trading).

`daily.py` keeps `results/market_diary.csv` (one row per trading day); the evening GitHub Action updates it.
- **News verdicts** (`news_analysis.py`, run inside `news.py`): results are compared with the same quarter last year
  and the quarter before (sales, net profit, operating margin, from Screener's quarterly table) and labelled Strong /
  Good / Mixed / Flat / Weak; free analyst estimates aren't available, so this is not "vs expectations". Order wins get
  their value read from the filing (text, else the PDF) and sized against the last 12 months of sales ("about 1.4
  months of sales", Big / Medium / Small). Fund raises, plants, acquisitions, tax orders and penalties are sized
  against market value, and every item gets a one-line "what it means". Cached in `results/news_analysis.json`.
  Test: `python news_analysis.py --test`.

## Market news (big-picture events with a verdict)

- `macro_news.py` collects the news that moves the whole market, not one company, into `results/market_news.csv`,
  before market open, at midday and after close (the same GitHub Actions runs as company news): RBI and US Fed rate
  decisions (read from their official feeds), wars and ceasefires, sanctions, tariffs and trade deals, import duties
  and export bans, GST and income tax, the Budget, crude oil, the rupee, gold, inflation, GDP growth, the monsoon,
  foreign investors (FII/FPI) and new SEBI/RBI rules. Headlines come from the economy and policy sections of Economic
  Times, Mint, Business Standard, BusinessLine and The Hindu, plus Google News searches as a backup.
- Each headline is matched to a theme and a direction by its words ("RBI hikes", "oil prices retreat", "lifts export
  ban"). Headlines with no clear direction, explainers and questions are dropped. The same event reported by many
  papers is grouped into one story.
- Each story gets a one-line **verdict** (🟢 positive, 🔴 negative or 🟡 mixed for the market, and which sectors usually
  gain or lose), example stocks in those sectors (tap to open), and a short "Why?". The sector effects are the usual
  reactions to that kind of news, written in advance in the file; nothing is generated by AI.
- **🌍 Market news tab:** biggest stories first (or newest first), with topic, period and search filters.
  Test the rules with `python macro_news.py --test`. Educational only, not investment advice.

## Instagram page: daily posts for new learners

`instagram.py` turns each day's scan into a ready-to-post Instagram carousel (1080 × 1350 images and a caption):
a weekday "Market in 60 seconds" recap and a weekend lesson from the Learn corner. Education only, no stock calls.
The **Instagram post** GitHub Action builds it after the daily scan and e-mails it to the `INSTAGRAM_TO` secret.
Account setup, page name, bio, profile picture and posting rules: [docs/INSTAGRAM.md](docs/INSTAGRAM.md).

## Today's market tab (updated every 15 minutes)

The daily scan runs after the close, so the **🕒 Today's market** tab fills the gap during the day. While NSE is
open (9:30 AM to 3:45 PM IST, weekdays) GitHub runs `intraday.py` every 15 minutes
(`.github/workflows/intraday.yml`). It shows, in simple words:

- whether the market is falling, rising or flat, with Nifty, Sensex, Bank Nifty, mid and small caps and India VIX
- how many stocks are up and down, and which sectors are falling or rising most
- the biggest fallers and risers, each with the likely reason: an NSE/BSE filing or news headline, the whole sector
  moving, profit booking after a big jump yesterday, very heavy volume, results or ex-dividend. If no reason is
  found, it says so instead of guessing
- what today's news says is moving the market (FII selling, crude, rupee, Fed, tariffs...) and global cues
- today's market headlines, company news and economy news

The file is published to a separate branch, `live-data`, so the frequent updates don't fill the main branch or
restart the app. To update right now: Actions tab > "Today's market" > Run workflow. Prices come from Yahoo
Finance and can be about 15 minutes behind NSE. Picks are still made once a day after the close on purpose: a
half-finished day's candle can show a breakout that is gone by 3:30 PM.

## Weekends and holidays: market closed, news goes on

On Saturdays, Sundays and NSE holidays the app no longer looks stuck on the last trading day:

- **A "Market closed today" strip at the very top** says it plainly ("Market holiday today: it is Sunday. Saturday
  was also a holiday. Trading starts again Monday at 9:15 AM"). On the evening before a closure (e.g. Friday after
  3:30 PM) a one-line note says which days are coming up closed.
- **The 🕒 Today's market tab turns into a holiday page**: the weekend or holiday in simple words (how the last trading
  day and the week went, how the world markets closed), a look ahead to the next trading day (results and
  ex-dividend dates due, global cues, why prices can gap up or down at the open, the big news to watch), and the
  last trading day's full picture folded below.
- **📅 News day by day** (in the same tab, every day): pick any of the last 7 days and read that day's India economy
  and policy news, world events, company announcements and market headlines, each with what it may mean for shares.
  Closed days are marked 🏖️.

How it is kept fresh: `.github/workflows/closed-day.yml` runs at 7 AM, 10 AM, 1 PM, 4 PM, 7 PM and 10 PM IST. On a
closed day it refreshes company news (`news.py`) and market news (`macro_news.py`), builds `results/closed_day.json`
(`closed_day.py`) and publishes them on the `live-data` branch, so the app updates without a restart. On trading days
it stops at the first step. The daily scan skips NSE holidays once the last trading day is already scanned (a scan
would only repeat the same prices and e-mail the same list again).

NSE holidays are listed in `market_calendar.py` (2026, from NSE's circular). **Add next year's list there when NSE
publishes it** (usually mid-December); until then only weekends are treated as closed.

## Weekend Market Masala (Aasha Anna)

Every weekend the Market tab opens with a short talking video: Aasha Anna, the app's market-uncle mascot,
explains the week's market in simple words with a few jokes, plus what to watch next week. It comes in English,
Telugu-English and Hindi-English (the app language is picked by default). On weekdays the latest episode stays
in a folded section at the top of the Market tab. Videos are in `videos/anna/` (listed in `episodes.json`); the
generator is in `tools/anna_video/`.

## Live picks (re-scanned every 15 minutes)

While the market is open the app re-runs the momentum and swing scans on today's prices so far, every 15 minutes
(`live_scan.py`, in a background thread of the app; about 1 to 3 minutes each time). The Momentum picks and Swing
trades tabs show the live list by default, with the time it was made, and a switch to see last evening's final
list. The evening scan stays the official list: it adds company data, logs signals for the Track record and is
the one e-mailed. Live picks are a preview, because a stock can join or leave the list before 3:30 PM.
