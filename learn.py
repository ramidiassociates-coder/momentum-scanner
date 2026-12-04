"""Learn corner: short lessons (about 2 minutes each) with a one-question check at the end."""

LESSONS = [
    {
        "title": "What a share really is",
        "icon": "🏢",
        "body": """
A **share** is a small piece of ownership in a company. If a company has 100 crore shares and you own 100,
you own one-millionth of the business: its profits, its factories, its debts.

- The **price** moves every second because buyers and sellers keep changing what they are willing to pay.
- Over **years**, prices follow **profits**. A company that grows profits 15% a year usually sees its share
  price grow roughly in line, with big swings in between.
- **Nifty 50** = the 50 largest companies on the NSE, combined into one number. When people say "the market
  fell 1%", they usually mean the Nifty.

**Key idea:** in the short run prices follow mood; in the long run they follow earnings.""",
        "try": "Market tab: see the Nifty, the sectors and today's mood.",
        "quiz": ("Over many years, what mostly drives a share price?",
                 ["News headlines", "Company profits", "Tips on social media"], 1,
                 "Profits. Mood moves prices day to day, but earnings decide where they end up."),
    },
    {
        "title": "Momentum: why strong stocks keep going",
        "icon": "🚀",
        "body": """
**Momentum** means stocks that have risen the most over the last 3-12 months tend to keep doing better than
the rest for a while. It is one of the most tested effects in finance (studied since the 1990s, across many
countries, India included).

Why it works: good news reaches prices slowly. Big investors (mutual funds, FIIs) buy over weeks, not hours,
so a strong trend often continues.

How Aasha Signals uses it:
- **RS rating 1-99**: how a stock's return compares with every other NSE stock. 99 = top 1%.
- **Trend checks**: price above its 50, 150 and 200-day averages, and those averages rising.

**Catch:** momentum stops suddenly when the market turns. That is why every pick needs a **stop-loss**.""",
        "try": "Momentum picks tab, then the Track record tab to see how picks did.",
        "quiz": ("What does an RS rating of 95 mean?",
                 ["The stock is up 95%", "It beat about 95% of NSE stocks", "95% chance it will rise"], 1,
                 "It is a rank: the stock's return beat about 95% of all NSE stocks. It is not a probability."),
    },
    {
        "title": "Stop-loss: the one habit that saves traders",
        "icon": "🛑",
        "body": """
A **stop-loss** is the price at which you admit a trade was wrong and sell. You decide it **before** buying.

Why it matters: a 10% loss needs an 11% gain to recover, but a **50% loss needs a 100% gain**. Small losses are
easy to recover from; big ones are not.

A simple rule many professionals follow:
- Put the stop just below a recent low (support), often 5-8% below your entry.
- Never move a stop **down** to "give it more room".
- Risk only **1% of your capital** per trade (see the next lesson).""",
        "try": "Swing trades tab: every setup comes with an entry, stop and target.",
        "quiz": ("Your stock falls 50%. What gain do you need to get back to where you started?",
                 ["50%", "75%", "100%"], 2,
                 "100%. ₹100 falls to ₹50, and ₹50 must double to get back to ₹100."),
    },
    {
        "title": "How many shares to buy (position size)",
        "icon": "⚖️",
        "body": """
Professionals don't ask "how many shares can I afford?" They ask "**how much am I willing to lose** if I'm
wrong?"

**Formula:** shares = (capital × risk %) ÷ (entry − stop-loss)

Example: ₹5,00,000 capital, risk 1% = ₹5,000. Entry ₹400, stop ₹380, so you risk ₹20 per share.
₹5,000 ÷ ₹20 = **250 shares** (₹1,00,000 invested). If the stop is hit you lose ₹5,000, just 1%.

With this, even **10 losses in a row** only cost about 10% of your capital.""",
        "try": "Tax & money tools tab: Position size calculator.",
        "quiz": ("Capital ₹2,00,000, risk 1%, entry ₹100, stop ₹95. How many shares?",
                 ["200", "400", "2,000"], 1,
                 "₹2,000 risk ÷ ₹5 per share = 400 shares."),
    },
    {
        "title": "Reading a candlestick chart",
        "icon": "🕯️",
        "body": """
Each **candle** shows one day: the **open**, **high**, **low** and **close**.

- **Green** candle: closed higher than it opened. **Red**: closed lower.
- The thick **body** is open-to-close; the thin **wicks** show the day's high and low.
- A long lower wick = sellers pushed it down but buyers bought it back (strength).
- **Volume** bars underneath show how many shares traded. Big moves on big volume matter more.

Don't read single candles in isolation; look at the **trend** of the last few weeks.""",
        "try": "Stock search: the price chart with volume.",
        "quiz": ("A candle with a long lower wick usually shows...",
                 ["Buyers stepped in after a fall", "The company is in trouble", "Nothing at all"], 0,
                 "Price fell during the day but buyers pushed it back up before the close."),
    },
    {
        "title": "Moving averages and the 4 trend stages",
        "icon": "📈",
        "body": """
A **moving average** is the average closing price of the last N days. The **50-day** shows the medium trend;
the **200-day** shows the long trend.

Stocks move through **4 stages**:
1. **Base**: flat, after a fall. Nobody is interested.
2. **Uptrend**: price above rising averages. This is where momentum buyers want to be.
3. **Top**: choppy, averages flatten.
4. **Downtrend**: price below falling averages. Avoid buying here, however "cheap" it looks.

Rule of thumb: **buy in stage 2, avoid stage 4.**""",
        "try": "Stock search shows each stock's trend stage and why.",
        "quiz": ("Price is below a falling 200-day average. Which stage?",
                 ["Uptrend", "Base", "Downtrend"], 2,
                 "Downtrend (stage 4). Cheap can get cheaper."),
    },
    {
        "title": "RSI and support / resistance",
        "icon": "📐",
        "body": """
**RSI (0-100)** measures how fast the price has moved recently.
- Above **70**: rose fast, can pause. Below **30**: fell fast, can bounce.
- In a strong uptrend RSI stays 50-80 for weeks, so "overbought" alone is **not** a sell signal.

**Support** = a price where buying showed up before (recent lows). **Resistance** = where selling showed up
(recent highs). A **breakout** above resistance on high volume is a classic buy signal; a fall below support is a
warning.""",
        "try": "Technical analysis tab: RSI, support and resistance for any stock.",
        "quiz": ("RSI is 75 in a strong uptrend. What does it mean?",
                 ["Sell immediately", "It rose fast; strength, but it may pause", "The company is overvalued"], 1,
                 "High RSI shows strength. In uptrends it can stay high for a long time."),
    },
    {
        "title": "Fundamentals in 2 minutes: P/E, ROE, debt",
        "icon": "🔎",
        "body": """
- **P/E (price ÷ earnings per share)**: how many years of today's profit you pay for. 20 = ₹20 for each ₹1 of
  yearly profit. Compare within the same industry only.
- **ROE / ROCE**: profit earned on the money in the business. **Above 15%** is good.
- **Debt / equity**: under **1** is comfortable; high debt is risky when rates rise.
- **Promoter holding and pledging**: promoters owning a lot is good; promoters **pledging** shares is a red
  flag.
- **Cash flow vs profit**: profits should turn into cash. If they don't for years, be careful.""",
        "try": "Stock search: Fundamentals and Company check sections, or compare 2-3 stocks side by side.",
        "quiz": ("Which is the biggest red flag?",
                 ["ROE of 18%", "Promoters pledging most of their shares", "P/E of 22"], 1,
                 "High promoter pledging can force sudden selling if the price falls."),
    },
    {
        "title": "Mutual funds and SIP: the calm way to grow",
        "icon": "💰",
        "body": """
A **mutual fund** pools money from many people and invests it for them. A **SIP** puts in a fixed amount every
month, so you buy more units when prices are low and fewer when high.

- **Index funds** copy the Nifty: very low cost, no fund-manager risk.
- **Flexi-cap / large-cap**: good core holdings. **Small-cap**: higher growth, much bigger falls.
- **Direct plans** cost less than regular plans (no distributor commission), which adds up over 15-20 years.
- Time matters more than timing: ₹10,000 a month for 20 years at 12% grows to about **₹1 crore**.""",
        "try": "Mutual funds tab and the SIP & goal planner in Tax & money tools.",
        "quiz": ("Why do direct plans usually end with more money than regular plans?",
                 ["Better fund managers", "Lower yearly costs", "They are guaranteed"], 1,
                 "Same portfolio, lower expense ratio, so more stays invested and compounds."),
    },
    {
        "title": "Options: why most traders lose",
        "icon": "⚡",
        "body": """
An **option** is a bet on where a price will be by a certain date. A **call** gains if the price rises, a
**put** if it falls. You pay a **premium**, which shrinks every day (time decay).

SEBI's study found about **9 in 10 individual F&O traders lost money** (FY2022-24). Why:
- Premiums decay, so you must be right on direction **and** timing.
- Leverage makes losses fast. Weekly expiries tempt over-trading.

If you trade options at all: use **defined-risk spreads**, small sizes, and never borrowed money.""",
        "try": "Derivatives tab: strategies with exact maximum loss and breakevens.",
        "quiz": ("What happens to an option's premium as expiry gets closer (if nothing else changes)?",
                 ["It grows", "It shrinks", "It stays the same"], 1,
                 "Time decay: options lose value every day as expiry approaches."),
    },
    {
        "title": "Tax on your share profits",
        "icon": "🧾",
        "body": """
For listed shares and equity mutual funds (sales from **23 July 2024**):
- Held **12 months or less**: short-term gain, taxed at **20%**.
- Held **over 12 months**: long-term gain, **12.5%**, and the first **₹1.25 lakh** of long-term gains each
  financial year is tax-free.
- Plus 4% cess. **Losses** can be set off against gains and carried forward 8 years if you file on time.

**Smart habit:** if a winning stock is close to 12 months, waiting a few more days can cut the tax a lot.""",
        "try": "Tax & money tools: capital gains tax calculator.",
        "quiz": ("You held a stock for 14 months and made ₹1,00,000 profit (no other gains this year). Tax?",
                 ["₹20,000", "₹12,500", "Nil"], 2,
                 "Long-term, and under the ₹1.25 lakh yearly exemption, so no tax."),
    },
    {
        "title": "The 7 mistakes that cost the most",
        "icon": "🚫",
        "body": """
1. **No stop-loss**, hoping a loser comes back.
2. **Averaging down** on a falling stock again and again.
3. **Tips** from WhatsApp groups and strangers.
4. **Too much in one stock** (keep any single stock under 10-15% of your money).
5. **Over-trading**: costs and taxes eat returns.
6. **Selling winners too early** while holding losers.
7. **Borrowing** to trade.

Practise without risk first: the **Paper trading** tab gives you ₹10 lakh of pretend money.""",
        "try": "Paper trading tab: practise these habits with virtual money.",
        "quiz": ("A stock you bought keeps falling below your stop-loss. The disciplined move is...",
                 ["Buy more to lower the average", "Sell as planned", "Wait for it to come back"], 1,
                 "Sell as planned. Small losses keep you in the game."),
    },
    {
        "title": "IPOs: how to apply, and what GMP really means",
        "icon": "🆕",
        "body": """
An **IPO** is when a company sells its shares to the public for the first time.

**How to apply:** use UPI through your broker app or ASBA through your bank, during the 3 days the issue is
open. You bid in **lots** at the price band. If it is oversubscribed, shares are given by **lottery**.

**Before applying, read the RHP** (offer document): what the business does, its profit history, how much
debt it has, and whether the money goes to the company or to existing owners selling out (OFS).

**GMP** (grey market premium) is an **unofficial** price from informal dealers. It is unregulated, it can be
manipulated, and it is often wrong on listing day. Treat it as gossip, not data.

**SME IPOs** are much smaller companies: prices can swing sharply and selling later can be hard.""",
        "try": "IPOs tab: see what is open now, coming up and just listed.",
        "quiz": ("An IPO shows a high GMP. What should you rely on most before applying?",
                 ["The GMP", "The company's RHP and finances", "A friend's tip"], 1,
                 "The RHP and the business. GMP is unofficial and often wrong."),
    },
    {
        "title": "What is an SWP? Monthly income from your savings",
        "icon": "💧",
        "body": """
An **SWP** (Systematic Withdrawal Plan) is the **reverse of a SIP**. You put a lump sum in a mutual fund
and take out a **fixed amount every month**, like a salary or pension.

**How it works:** each month the fund sells a few units to pay you. The money still invested keeps earning,
so your savings can last much longer than in a savings account.

**The golden rule:** if you withdraw **less than the fund earns**, your money can last for life. If you
withdraw more, it slowly runs down. Rising prices matter too, so many people raise the withdrawal a little
each year.

**Tax is lower than you think:** only the **growth part** of each withdrawal is taxed, not the whole amount.
In equity funds held over a year, the first ₹1.25 lakh of gains a year is tax-free.

**Watch out:** in a bad market year, withdrawing from a falling fund hurts more. That is why many retirees
use balanced or debt funds for SWP.""",
        "try": "Tax & money tools tab: open the SWP calculator and see how long your money lasts.",
        "quiz": ("You invest ₹50 lakh in an SWP. Which withdrawal is most likely to last for life?",
                 ["Less than what the fund earns each year", "Whatever you need, every month",
                  "Half the amount in the first year"], 0,
                 "Withdraw less than the fund earns, and the amount invested stays intact."),
    },
]
