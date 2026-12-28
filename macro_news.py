"""Big-picture market news explained simply (results/market_news.csv), built by GitHub Actions a few times a day.

Why: Indian shares move a lot on news that is not about any one company: RBI or US Fed interest-rate decisions,
wars and ceasefires, sanctions, tariffs and trade deals, import duties and export bans, GST and income-tax
changes, the Union Budget, crude oil, the rupee, inflation, the monsoon and foreign investors' buying or selling.
For each such headline this file says, in plain words:
  - what happened and why it matters,
  - which sectors usually gain and which usually lose from this kind of news,
  - a few well-known example stocks in those sectors (examples to study, not tips).

Sources, most reliable first (every one is optional; if none can be read, the previous file is kept):
  1. Official: RBI press releases (policy decisions) and the US Federal Reserve's monetary-policy feed
  2. Economy and policy sections of Economic Times, Mint, Business Standard, The Hindu BusinessLine, The Hindu
  3. Google News searches for the biggest themes (backup, in case a paper's feed is down)
Nothing is invented: a headline is kept only when its words clearly match a known theme, and the sector effects are
the usual textbook reactions to that kind of news, written in advance (no AI guessing). Real moves also depend on
how much the market already expected, so the app says "usually", never "will".

Columns: published, source, official, theme, topic, direction, title, mood, verdict (one line: good or bad for the
         market and for which sectors), headline, details, simple (the "why"), gain_sectors,
         gain_stocks, lose_sectors, lose_stocks, watch_sectors, watch_stocks, maybe, reports, link
Run: python macro_news.py           (fetch, merge with the last 14 days, save)
     python macro_news.py --test    (explain a few sample headlines, no network)
"""
from __future__ import annotations

import datetime as dt
import html
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "results" / "market_news.csv"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KEEP_DAYS = 14
COLS = ["published", "source", "official", "theme", "topic", "direction", "title", "mood", "verdict", "headline",
        "details", "simple", "gain_sectors", "gain_stocks", "lose_sectors", "lose_stocks", "watch_sectors", "watch_stocks",
        "maybe", "reports", "link"]  # merge() adds: story (same number = same event) and lead (the row to show)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}

RBI_RSS = "https://www.rbi.org.in/pressreleases_rss.xml"
FED_RSS = "https://www.federalreserve.gov/feeds/press_monetary.xml"
NEWS_FEEDS = {
    "Economic Times": ["https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms",
                       "https://economictimes.indiatimes.com/news/economy/policy/rssfeeds/1106944246.cms",
                       "https://economictimes.indiatimes.com/news/economy/foreign-trade/rssfeeds/1200949414.cms",
                       "https://economictimes.indiatimes.com/news/economy/indicators/rssfeeds/1286551815.cms"],
    "Mint": ["https://www.livemint.com/rss/economy"],
    "Business Standard": ["https://www.business-standard.com/rss/economy-102.rss"],
    "BusinessLine": ["https://www.thehindubusinessline.com/economy/feeder/default.rss"],
    "The Hindu": ["https://www.thehindu.com/business/Economy/feeder/default.rss"],
}
_GN = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="
GOOGLE_NEWS = [  # backup searches; the real publisher's name is read from each item
    _GN + "RBI+repo+rate+when:7d",
    _GN + "India+(tariff+OR+%22import+duty%22+OR+%22export+ban%22+OR+sanctions)+when:7d",
    _GN + "(crude+oil+OR+rupee+OR+FPI)+India+markets+when:3d",
]

# ------------------------------------------------------------------ sectors and example stocks (NSE symbols)
# key: (name shown, words that mean this sector is the subject of a headline, well-known example stocks)
SECTORS = {
    "banks": ("Banks", r"\bbanks?\b|\bbanking\b|\blenders?\b", ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK"]),
    "nbfc": ("NBFCs / finance companies", r"\bnbfcs?\b|non-banking|microfinance|housing finance",
             ["BAJFINANCE", "SHRIRAMFIN", "CHOLAFIN"]),
    "realty": ("Real estate", r"real estate|\brealty\b|housing|home sales|propert(y|ies)", ["DLF", "GODREJPROP", "PRESTIGE", "OBEROIRLTY"]),
    "autos": ("Autos", r"\bautos?\b|automobile|\bcars?\b|vehicles?|two-wheelers?|\bev\b|electric vehicle",
              ["MARUTI", "M&M", "BAJAJ-AUTO", "HEROMOTOCO"]),
    "durables": ("Consumer durables", r"consumer durables|air conditioners?|\bacs?\b|refrigerators?|washing machines?|\btvs?\b",
                 ["HAVELLS", "VOLTAS", "CROMPTON"]),
    "it": ("IT services", r"\bit services|\bit (firms|companies|sector|exports)|software|\bh-?1b\b|outsourcing",
           ["TCS", "INFY", "HCLTECH", "WIPRO"]),
    "pharma": ("Pharma", r"pharma|drugs?|medicines?|generics?|\bapi\b", ["SUNPHARMA", "DRREDDY", "CIPLA", "LUPIN"]),
    "omc": ("Oil marketing (petrol pump) companies", r"petrol|diesel|\blpg\b|fuel prices?|oil marketing",
            ["BPCL", "HINDPETRO", "IOC"]),
    "refiners": ("Refiners", r"refiner(y|s|ies)", ["RELIANCE", "MRPL"]),
    "upstream": ("Oil & gas producers", r"\bongc\b|oil (and|&) gas (producers|exploration)|upstream",
                 ["ONGC", "OIL"]),
    "paints": ("Paints", r"\bpaints?\b", ["ASIANPAINT", "BERGEPAINT"]),
    "airlines": ("Airlines", r"airlines?|aviation|air travel|jet fuel|\batf\b", ["INDIGO"]),
    "tyres": ("Tyres", r"\btyres?\b|\brubber\b", ["MRF", "APOLLOTYRE", "CEATLTD"]),
    "defence": ("Defence", r"defen[cs]e|military|weapons?|missiles?|warships?|fighter jets?",
                ["HAL", "BEL", "BDL", "MAZDOCK"]),
    "steel": ("Steel", r"\bsteel\b", ["TATASTEEL", "JSWSTEEL", "SAIL", "JINDALSTEL"]),
    "aluminium": ("Aluminium", r"alumin(i)?um", ["HINDALCO", "NATIONALUM", "VEDL"]),
    "copper": ("Copper", r"\bcopper\b", ["HINDCOPPER", "HINDALCO"]),
    "metals": ("Metals & mining", r"\bmetals?\b|\bmining\b|\bores?\b|critical minerals|rare earths?",
               ["TATASTEEL", "HINDALCO", "VEDL", "NMDC"]),
    "textiles": ("Textiles & garments", r"textiles?|garments?|apparel|cotton|yarn",
                 ["KPRMILL", "WELSPUNLIV", "TRIDENT", "GOKEX"]),
    "seafood": ("Seafood (shrimp) exporters", r"shrimps?|seafood|marine (products|exports)", ["AVANTIFEED", "APEX"]),
    "jewellery": ("Jewellers", r"jewel(le)?ry|gems?\b|diamonds?", ["TITAN", "KALYANKJIL", "SENCO"]),
    "goldloan": ("Gold-loan companies", r"gold loans?", ["MUTHOOTFIN", "MANAPPURAM"]),
    "fmcg": ("FMCG (daily-use goods)", r"\bfmcg\b|consumer goods|soaps?|biscuits?|packaged food|edible oil",
             ["HINDUNILVR", "ITC", "NESTLEIND", "DABUR"]),
    "retail": ("Retail & consumption", r"\bretail(ers?)?\b|consumption|shopping|e-?commerce", ["TRENT", "DMART"]),
    "infra": ("Infrastructure & capital goods", r"infrastructure|\binfra\b|capital goods|highways?|roads?|\bports?\b|"
              r"construction|\bcapex\b", ["LT", "SIEMENS", "ABB", "KEC"]),
    "railways": ("Railways", r"railways?|\btrains?\b|vande bharat|metro rail", ["IRFC", "RVNL", "IRCON", "TITAGARH"]),
    "cement": ("Cement", r"\bcement\b", ["ULTRACEMCO", "SHREECEM", "AMBUJACEM"]),
    "power": ("Power", r"\bpower (sector|demand|plants?|tariffs?|companies)|electricity|thermal|\bcoal\b",
              ["NTPC", "POWERGRID", "TATAPOWER", "COALINDIA"]),
    "solar": ("Solar & renewables", r"\bsolar\b|renewables?|green energy|wind energy|green hydrogen",
              ["WAAREEENER", "PREMIERENE", "SUZLON", "INOXWIND"]),
    "electronics": ("Electronics manufacturing", r"electronics?|semiconductors?|\bchips?\b|smartphones?|mobile phones?",
                    ["DIXON", "KAYNES", "AMBER"]),
    "chemicals": ("Chemicals", r"chemicals?", ["PIDILITIND", "SRF", "DEEPAKNTR", "AARTIIND"]),
    "fertiliser": ("Fertilisers & agri inputs", r"fertili[sz]ers?|\burea\b|\bdap\b|pesticides?|agrochemicals?",
                   ["CHAMBLFERT", "COROMANDEL", "UPL"]),
    "rural": ("Tractors & rural demand", r"tractors?|rural|farm(ers?|ing)?\b|kharif|rabi", ["M&M", "ESCORTS"]),
    "rice": ("Rice exporters", r"\brice\b|basmati", ["KRBL", "LTFOODS"]),
    "sugar": ("Sugar", r"\bsugar\b|ethanol", ["BALRAMCHIN", "EIDPARRY", "TRIVENI"]),
    "brokers": ("Brokers & exchanges", r"brokers?|brokerages?|exchanges?|\bf&o\b|derivatives|demat",
                ["BSE", "ANGELONE", "CDSL", "MCX"]),
    "insurance": ("Insurance", r"insurance|insurers?", ["SBILIFE", "HDFCLIFE", "LICI"]),
    "telecom": ("Telecom", r"telecom|\b5g\b|spectrum", ["BHARTIARTL"]),
    "shipping": ("Shipping & ports", r"shipping|\bships?\b|freight|red sea|container", ["ADANIPORTS", "SCI", "GESHIP"]),
    "hotels": ("Hotels & travel", r"hotels?|tourism|tourists?|travel", ["INDHOTEL", "IRCTC"]),
    "autoparts": ("Auto-parts exporters", r"auto (parts|components)|auto-components?", ["MOTHERSON", "BHARATFORG", "SONACOMS"]),
    "tobacco": ("Cigarettes", r"cigarettes?|tobacco", ["ITC", "GODFRYPHLP"]),
    "liquor": ("Liquor", r"liquor|whisk(e)?y|scotch|alcohol|spirits", ["UNITDSPR", "RADICO"]),
}
_SECTOR_RX = {k: re.compile(v[1], re.I) for k, v in SECTORS.items()}


def sectors_named(text: str) -> list[str]:
    """Sector keys whose words appear in the headline (in the order they appear)."""
    hits = [(m.start(), k) for k, rx in _SECTOR_RX.items() if (m := rx.search(text))]
    return [k for _, k in sorted(hits)]


# ------------------------------------------------------------------ themes: what the news means, in plain words
# Each theme: a regex that must match, optional regex that must ALSO match, and per direction an effect:
#   (short title, mood, simple explanation, sectors that usually gain, sectors that usually lose)
# "NAMED" in a sector list means "the sectors named in the headline". Direction is read from the headline: the
# direction word that comes first wins ("lifts export ban" = ban removed).
NAMED = "NAMED"
UP_W = r"\b(hikes?|hiked|hiking|raises?|raised|raising|increases?|increased|rises?|rose|risen|rising|jumps?|jumped|" \
       r"surges?|surged|soars?|soared|climbs?|climbed|higher|spikes?|spiked|tightens?|tightened|accelerat\w*|" \
       r"quickens?|record high|all-time high|multi-year high|\d+-(month|year|week) high)\b"
DOWN_W = r"\b(cuts?|cutting|reduces?|reduced|reduction|lowers?|lowered|lowering|slash\w*|eases?|eased|easing|falls?|" \
         r"fell|falling|drops?|dropped|declines?|declined|slips?|slipped|plunges?|plunged|slides?|slid|tumbles?|tumbled|" \
         r"cools?|cooled|retreats?|retreated|softer|weaker|slumps?|slumped|slows?|slowed|softens?|softened|dips?|dipped|record low|all-time low|lifetime low|" \
         r"multi-year low|\d+-(month|year|week) low)\b"
HOLD_W = r"\b(unchanged|holds?|held|keeps?|kept|pauses?|paused|status quo|retains?|retained|steady|on hold|maintains?)\b"

THEMES = [
    {"id": "rbi_policy", "topic": "🏦 RBI & interest rates",
     "rx": r"\brbi\b|reserve bank|\bmpc\b|monetary policy committee|malhotra",
     "also": r"repo|policy rate|rate (cut|hike)|interest rates?|\bcrr\b|monetary policy|\bmpc\b|basis points|\bbps\b",
     "not": r"forex reserves?",
     "dirs": [("up", UP_W), ("down", DOWN_W), ("hold", HOLD_W)],
     "fx": {
         "up": ("RBI raised interest rates", "neg",
                "The RBI raised the repo rate: the rate at which banks borrow from the RBI. Home, car and business loans "
                "get costlier over the next few months, so EMIs can go up, and new fixed deposits pay a little more. "
                "The RBI does this to control rising prices (inflation). Costlier loans usually slow down spending, so "
                "shares of companies that depend on borrowing often fall on this news.",
                ["banks"], ["realty", "autos", "nbfc", "durables"]),
         "down": ("RBI cut interest rates", "pos",
                  "The RBI cut the repo rate: the rate at which banks borrow from the RBI. Loans get cheaper over the next "
                  "few months, so EMIs can come down and people and companies borrow and spend more. Fixed-deposit "
                  "rates usually fall too. Sectors that sell on loans (homes, cars) usually gain the most.",
                  ["realty", "autos", "nbfc", "durables", "banks"], []),
         "hold": ("RBI kept interest rates unchanged", "mixed",
                  "The RBI kept the repo rate the same, so loan EMIs and FD rates stay roughly where they are for now. "
                  "The market now reads what the RBI said about future prices and growth: a hint of rate cuts later "
                  "helps loan-dependent sectors, and a worry about inflation hurts them.",
                  [], []),
         "": ("RBI and interest-rate news", "mixed",
              "News about the RBI's interest-rate policy. When rates are expected to fall, loan-dependent sectors (real "
              "estate, autos, finance companies) usually rise; when rates are expected to rise, they usually fall.",
              [], []),
     }, "watch": ["banks", "nbfc", "realty", "autos"]},
    {"id": "fed", "topic": "🇺🇸 US Fed & global rates",
     "rx": r"\bfed\b|federal reserve|\bfomc\b|powell|us central bank|u\.s\. central bank",
     "also": r"rates?|hike|cut|policy|fomc|basis points|bps|monetary",
     "dirs": [("up", UP_W), ("down", DOWN_W), ("hold", HOLD_W)],
     "fx": {
         "up": ("US Fed raised interest rates", "neg",
                "The US central bank (the Fed) raised interest rates. US bonds and deposits now pay more, so big "
                "foreign investors often move some money out of markets like India. That can push the Sensex and Nifty "
                "down and make the rupee weaker for a while. Companies that earn in dollars (IT, pharma exporters) "
                "gain from a weaker rupee.",
                ["it", "pharma"], ["banks", "realty", "nbfc"]),
         "down": ("US Fed cut interest rates", "pos",
                  "The US central bank (the Fed) cut interest rates. US deposits pay less, so foreign investors often "
                  "put more money into faster-growing markets like India. This usually lifts Indian shares and can "
                  "make the rupee stronger. A stronger rupee slightly hurts exporters who earn in dollars.",
                  ["banks", "realty", "nbfc", "metals"], ["it"]),
         "hold": ("US Fed kept rates unchanged", "mixed",
                  "The US Fed kept interest rates the same. Markets watch what it says next: hints of cuts usually "
                  "bring foreign money into India; hints of hikes usually take it out.",
                  [], []),
         "": ("US Fed news", "mixed",
              "News about US interest rates. US rates matter for India because foreign investors compare what they "
              "earn in the US with what they can earn here: higher US rates usually pull money out of Indian shares, "
              "lower US rates usually bring it in.",
              [], []),
     }, "watch": ["it", "banks"]},
    {"id": "market_tax", "topic": "🧾 Tax & GST",
     "rx": r"securities transaction tax|\bstt\b|capital gains tax|\bltcg\b|\bstcg\b|tax on (share|stock|equity|f&o)",
     "dirs": [("up", UP_W + r"|\b(levy|impose\w*|new tax)\b"), ("down", DOWN_W + r"|\b(scrap\w*|remov\w*|exempt\w*|relief)\b")],
     "fx": {
         "up": ("Tax on share-market gains or trading raised", "neg",
                "A tax on share-market profits or on trading went up. Investors keep less of what they earn, and "
                "traders pay more per trade, so trading volumes and market mood can weaken. Brokers and exchanges, "
                "which earn per trade, are hit first.", [], ["brokers"]),
         "down": ("Tax on share-market gains or trading cut", "pos",
                  "A tax on share-market profits or on trading came down. Investors keep more of what they earn, which "
                  "usually lifts the market mood and trading volumes.", ["brokers"], []),
         "": ("Share-market tax news", "mixed",
              "News about taxes on share-market profits or trading. Higher taxes usually cool trading; lower taxes "
              "usually lift it.", [], []),
     }, "watch": ["brokers"]},
    {"id": "income_tax", "topic": "🧾 Tax & GST",
     "rx": r"income[- ]tax|tax slabs?|new tax regime|old tax regime|\bdirect tax(es)?\b|personal tax",
     "dirs": [("down", DOWN_W + r"|\b(relief|rebate|exempt\w*|sops?|no tax)\b"), ("up", UP_W)],
     "fx": {
         "down": ("Income tax relief", "pos",
                  "Income tax for people is being cut or made easier. People keep more of their salary, so they usually "
                  "spend more on daily goods, clothes, cars and gadgets.",
                  ["fmcg", "retail", "autos", "durables"], []),
         "up": ("Income tax going up", "neg",
                "Income tax for people is going up. People keep less of their salary, which can slow spending on "
                "non-essential things.", [], ["retail", "autos", "durables"]),
         "": ("Income tax news", "mixed",
              "News about income tax. Lower taxes leave more money for spending (good for consumer companies); higher "
              "taxes do the opposite. Tax collections rising usually means incomes and the economy are growing.",
              [], []),
     }, "watch": ["fmcg", "retail"]},
    {"id": "gst", "topic": "🧾 Tax & GST", "rx": r"\bgst\b|goods and services tax",
     "dirs": [("down", DOWN_W + r"|\b(rationali[sz]\w*|exempt\w*|relief|nil)\b"), ("up", UP_W)],
     "fx": {
         "down": ("GST cut", "pos",
                  "GST (the tax added to the price of goods and services) is being cut on some items. Those items get "
                  "cheaper for buyers, which usually raises demand and helps the companies that sell them.",
                  [NAMED], []),
         "up": ("GST raised", "neg",
                "GST (the tax added to the price) is going up on some items. They get costlier for buyers, which can "
                "lower demand for the companies that sell them.", [], [NAMED]),
         "": ("GST news", "mixed",
              "News about GST, the tax added to the price of goods and services. A cut usually helps the companies "
              "selling those goods; a rise usually hurts them.", [], []),
         "coll_up": ("GST collections rose", "pos",
                     "The government collected more GST than before. GST is paid on things people buy, so higher "
                     "collections are a sign that people and businesses are spending more: good for the economy and "
                     "for consumer companies.", ["fmcg", "retail", "autos"], []),
         "coll_down": ("GST collections fell", "neg",
                       "The government collected less GST than before, which can be a sign that spending is slowing.",
                       [], ["fmcg", "retail", "autos"]),
     }, "watch": [NAMED]},
    {"id": "budget", "topic": "📒 Budget & government spending",
     "rx": r"union budget|\bbudget 20\d\d|interim budget|budget (session|proposals?|announcements?|expectations|day)|"
           r"fiscal deficit|\bpre-budget\b",
     "dirs": [],
     "fx": {"": ("Union Budget and government finances", "mixed",
                 "The Union Budget decides how much the government will spend (roads, railways, defence, housing, "
                 "farmers) and which taxes go up or down. Sectors that get more money usually gain, and those that "
                 "face new taxes usually fall. The fiscal deficit is how much more the government spends than it "
                 "earns: a smaller deficit is usually welcomed by the market.", [], [])},
     "watch": ["infra", "railways", "defence", "fmcg", "brokers"]},
    {"id": "india_duty", "topic": "🚢 Trade, tariffs & sanctions",
     "rx": r"(import|customs|basic customs|anti-?dumping|safeguard|countervailing) dut(y|ies)|anti-?dumping|"
           r"quality control orders?|\bqcos?\b|import (curbs?|ban|restrictions?)|minimum import price",
     "dirs": [("down", r"\b(cuts?|reduc\w*|lowers?|lowered|scrap\w*|remov\w*|waiv\w*|exempt\w*|withdraw\w*|"
                       r"slash\w*|ends?)\b"),
              ("up", r"\b(impos\w*|hikes?|hiked|rais\w*|levy|levies|levied|extends?|extended|slaps?|recommends?|"
                     r"increases?|increased|higher)\b")],
     "fx": {
         "up": ("India puts a duty or curb on imports", "mixed",
                "India is making some imported goods costlier (an import duty, an anti-dumping duty on cheap foreign "
                "goods, or a quality rule). This protects Indian companies that make the same product, because "
                "foreign goods can no longer undercut their price. Companies that buy that product as a raw material "
                "pay more.", [NAMED], []),
         "down": ("India cuts a duty on imports", "mixed",
                  "India is making some imported goods cheaper by cutting the import duty. Companies that buy those "
                  "goods (as raw material) save money, but Indian makers of the same product face cheaper foreign "
                  "competition.", [], [NAMED]),
         "": ("Import duty news", "mixed",
              "News about duties on imported goods. A higher duty protects Indian makers of that product; a lower duty "
              "helps the companies that buy it.", [], []),
     }, "watch": [NAMED]},
    {"id": "export_curbs", "topic": "🚢 Trade, tariffs & sanctions",
     "rx": r"export (bans?|curbs?|duty|duties|restrictions?|prohibition)|bans? (the )?exports?|ban on exports?|"
           r"minimum export price|exports? of .{0,30}(banned|allowed|curbed)",
     "dirs": [("down", r"\b(lifts?|lifted|remov\w*|eases?|eased|allows?|allowed|scrap\w*|withdraw\w*|relax\w*|"
                       r"cuts?|reduc\w*)\b"),
              ("up", r"\b(bans?|banned|curbs?|curbed|restrict\w*|prohibit\w*|impos\w*|extends?|extended)\b")],
     "fx": {
         "up": ("India limits exports of a product", "neg",
                "The government is stopping or taxing the export of a product (often a food item, to keep prices low "
                "at home). Indian companies that sell it abroad lose those sales, and the product gets cheaper inside "
                "India.", [], [NAMED]),
         "down": ("India allows more exports", "pos",
                  "The government removed or eased a limit on exporting a product. Indian companies that sell it abroad "
                  "can sell more, usually at better prices.", [NAMED], []),
         "": ("Export rules news", "mixed",
              "News about export limits. A ban hurts the companies that export that product; lifting it helps them.",
              [], []),
     }, "watch": [NAMED]},
    {"id": "trade", "topic": "🚢 Trade, tariffs & sanctions",
     "rx": r"tariffs?|trade (deal|pact|agreement|talks|war|truce|negotiations?)|\bftas?\b|free trade|\bceta\b|\bbta\b",
     "not": r"(power|electricity|telecom|mobile|gas|transmission|water|toll|feed-in|rail|metro|bus|airport|"
            r"cable|dth|ceiling|telecommunications?) tariffs?|\b(jio|airtel|vodafone|trai)\b|\btariffs?\b.{0,30}\b(mw|solar project)\b|tariff (order|petition|plan|hike for (power|electricity))|data tariffs?",
     "dirs": [("down", r"\b(signs?|signed|signing|seals?|sealed|conclud\w*|finali[sz]\w*|clears?|cleared|nod|"
                       r"approv\w*|cuts?|reduc\w*|lowers?|lowered|relief|remov\w*|exempt\w*|truce|rollback|"
                       r"rolls? back|pause[sd]?|eases?|eased|breakthrough|nears?|close to|wrap up|in place|"
                       r"set for cuts|resolve[sd]?|rise|rises|jump\w*|surge\w*|grow\w*)\b"),
              ("up", r"\b(impos\w*|hikes?|hiked|raises?|raised|slaps?|threat\w*|additional|penalt\w*|reciprocal|"
                     r"retaliat\w*|escalat\w*|trade war|steep|higher|doubles?|doubled)\b")],
     "fx": {
         "up": ("Tariffs raised or threatened", "neg",
                "A tariff is a tax a country puts on goods coming in from other countries. When tariffs on Indian goods "
                "go up, Indian exporters become costlier for foreign buyers and can lose orders. Export-heavy sectors "
                "like textiles, shrimp, gems and jewellery and auto parts are usually hit first. A trade war also "
                "makes the whole market nervous.",
                [], [NAMED, "textiles", "seafood", "jewellery", "autoparts"]),
         "down": ("Trade deal or tariff relief", "pos",
                  "Countries agreed to cut tariffs (the tax on imported goods) or are close to a trade deal. Indian "
                  "goods become cheaper for foreign buyers, so exporters can win more orders. Some Indian makers may "
                  "also face more competition from imports covered by the deal.",
                  [NAMED, "textiles", "seafood", "jewellery", "autoparts"], []),
         "stall": ("Trade deal delayed or stuck", "neg",
                   "A trade deal or tariff relief that exporters were hoping for is delayed or stuck. Indian goods stay "
                   "costlier for those foreign buyers for longer, so export-heavy sectors keep waiting.",
                   [], [NAMED, "textiles", "seafood", "jewellery", "autoparts"]),
         "": ("Trade and tariff news", "mixed",
              "News about tariffs (taxes on imported goods) or trade deals between countries. Lower tariffs on Indian "
              "goods help exporters; higher tariffs hurt them.", [], []),
     }, "watch": [NAMED, "textiles", "seafood", "autoparts"]},
    {"id": "sanctions", "topic": "🚢 Trade, tariffs & sanctions",
     "rx": r"sanctions? (on|against)|sanctions?\b.{0,40}(russia|iran|venezuela|north korea|oil|tankers?|shipping|"
           r"banks?|exports?)|(russia|iran|venezuela|us|u\.s\.|eu|uk|western|new|fresh|secondary|treasury)\S* "
           r"(\w+ )?sanctions|(impos|lift|eas|tighten)\w* sanctions|embargo",
     "dirs": [("down", r"\b(lifts?|lifted|eases?|eased|remov\w*|waiv\w*|exempt\w*|relief|rolls? back|suspend\w*)\b"),
              ("up", r"\b(impos\w*|new|fresh|tighten\w*|expand\w*|threat\w*|more|slaps?|sanctions? on|hits?|"
                     r"(treasury|us|u\.s\.|eu|uk|washington) sanctions)\b")],
     "fx": {
         "up": ("New sanctions", "neg",
                "Sanctions are penalties that stop others from trading with a country or company. If the target sells "
                "oil (like Russia or Iran), India may lose access to cheaper oil, which raises costs for refiners and "
                "petrol-pump companies and can push oil prices up. Sanctions also add to world tension, which makes "
                "markets nervous.", ["upstream"], ["refiners", "omc", "airlines"]),
         "down": ("Sanctions eased", "pos",
                  "Sanctions (trade penalties) on a country or company are being eased. Trade can restart; if it is an "
                  "oil seller, more oil supply usually lowers prices, which helps Indian refiners, petrol-pump "
                  "companies and airlines.", ["refiners", "omc", "airlines"], ["upstream"]),
         "": ("Sanctions news", "mixed",
              "News about sanctions (penalties that stop trade with a country). Sanctions on oil-selling countries "
              "matter most for India, because India imports most of its oil.", [], []),
     }, "watch": ["refiners", "omc"]},
    {"id": "crude", "topic": "🛢️ Oil, gold & rupee", "rx": r"\bcrude\b|\bbrent\b|oil prices?|\bopec\+?|oil price",
     "not": r"palm oil|edible oil|(crude|oil|gold) imports?",   # how much was bought, not the oil price
     "dirs": [("up", UP_W + r"|\b(output cut|production cut|supply cut)\b"),
              ("down", DOWN_W + r"|\b(pullback|slump\w*|glut|oversupply)\b"),
              ("hold", r"\b(stable|steady|flat|unchanged|range-?bound)\b")],
     "fx": {
         "up": ("Crude oil prices rising", "neg",
                "Crude oil got costlier. India buys about 85% of its oil from abroad, so costlier oil means a bigger "
                "import bill, a weaker rupee and higher prices for fuel and many goods. Companies that use oil or its "
                "products (petrol pumps, paints, airlines, tyres) see costs rise. Oil producers earn more.",
                ["upstream"], ["omc", "paints", "airlines", "tyres"]),
         "down": ("Crude oil prices falling", "pos",
                  "Crude oil got cheaper. That is good news for India, which imports most of its oil: costs fall for "
                  "petrol-pump companies, paints, airlines and tyres, and inflation can ease. Oil producers earn less.",
                  ["omc", "paints", "airlines", "tyres"], ["upstream"]),
         "": ("Crude oil news", "mixed",
              "News about crude oil. Costlier oil usually hurts India (big oil importer); cheaper oil usually helps.",
              [], []),
     }, "watch": ["omc", "upstream"]},
    {"id": "war", "topic": "⚔️ Wars & world tension",
     "rx": r"(?<!trade )(?<!price )(?<!currency )(?<!tariff )\bwars?\b|missiles?|air ?strikes?|drone (strike|attack)s?|"
           r"military (strike|action|operation)|invasion|troops|hostilities|ceasefire|cease-fire|truce|"
           r"border (tension|clash)|terror attack|(military|armed|border|middle east|west asia|russia|ukraine|israel|"
           r"iran|gaza|pakistan|taiwan|red sea)\S* conflict|conflict (escalat\w*|in (the )?(middle east|west asia|"
           r"ukraine|gaza))",
     "dirs": [("down", r"\b(ceasefire|cease-fire|truce|peace|de-?escalat\w*|calm|end of (the )?war|talks)\b"),
              ("up", r".")], "first_listed_wins": True,
     "fx": {
         "up": ("War or world tension rising", "neg",
                "A war or military conflict is making the world more tense. Investors usually sell shares for a while "
                "and buy safe things like gold. If the fighting is near oil-producing regions, oil prices jump, which "
                "hurts India because it imports most of its oil. Defence companies usually gain on expectations of "
                "more orders.", ["defence", "upstream", "goldloan"], ["airlines", "omc", "paints", "hotels"]),
         "down": ("Ceasefire or peace talks", "pos",
                  "Fighting is stopping or peace talks are moving forward. World tension falls, oil prices usually "
                  "ease, and investors usually come back to shares. Defence shares can cool off after a run-up.",
                  ["airlines", "omc", "paints", "hotels"], ["defence"]),
     }, "watch": ["defence", "omc"]},
    {"id": "rupee", "topic": "🛢️ Oil, gold & rupee", "rx": r"\brupee\b|\binr\b",
     "also": r"dollar|\$|\busd\b|record|low|high|paise|forex|currency|weak|strong|falls?|rises?|gains?",
     "dirs": [("up", r"\b(gains?|gained|rises?|rose|strengthens?|strengthened|appreciat\w*|rall\w*|jumps?|jumped|"
                     r"recovers?|recovered|rebounds?|rebounded|firm\w*)\b"),
              ("down", r"\b(falls?|fell|weakens?|weakened|slips?|slipped|depreciat\w*|drops?|dropped|plunges?|plunged|"
                       r"slides?|slid|tumbles?|record low|all-time low|lifetime low|breaches?|hits? low)\b")],
     "fx": {
         "down": ("Rupee weakening", "mixed",
                  "The rupee got weaker against the US dollar: one dollar now buys more rupees. Companies that earn in "
                  "dollars (IT services, pharma exporters, textile exporters) earn more rupees. Companies that pay in "
                  "dollars for imports (oil, electronics parts, aircraft leases) pay more. A fast fall also makes "
                  "foreign investors nervous.", ["it", "pharma", "textiles"], ["omc", "electronics", "airlines"]),
         "up": ("Rupee strengthening", "mixed",
                "The rupee got stronger against the US dollar. Importers (oil, electronics, airlines) pay less, while "
                "exporters (IT, pharma) earn slightly fewer rupees for each dollar. A steady rupee usually brings "
                "foreign investors back.", ["omc", "electronics", "airlines"], ["it", "pharma"]),
         "": ("Rupee news", "mixed",
              "News about the rupee. A weaker rupee helps exporters and hurts importers; a stronger rupee does the "
              "opposite.", [], []),
     }, "watch": ["it", "omc"]},
    {"id": "gold", "topic": "🛢️ Oil, gold & rupee", "rx": r"\bgold\b|\bsilver\b", "not": r"gold loans?|gold bonds?|\bsgb\b",
     "also": r"price|rates?|record|ounce|\boz\b|rall\w*|high|low|falls?|rises?|jumps?|slips?",
     "dirs": [("up", UP_W + r"|\b(rall\w*|gains?)\b"), ("down", DOWN_W)],
     "fx": {
         "up": ("Gold prices rising", "mixed",
                "Gold got costlier, often because people are worried about the economy or wars and buy gold as a safe "
                "store of value. Gold-loan companies can lend more against the same gold. Jewellers' stock becomes "
                "more valuable, but high prices can keep some shoppers away.", ["goldloan"], ["jewellery"]),
         "down": ("Gold prices falling", "mixed",
                  "Gold got cheaper. Jewellery becomes more affordable, which can bring buyers back to jewellers; "
                  "gold-loan companies can lend a little less against the same gold.", ["jewellery"], ["goldloan"]),
     }, "watch": ["goldloan", "jewellery"]},
    {"id": "inflation", "topic": "📈 Economy: inflation & growth",
     "rx": r"inflation|\bcpi\b|\bwpi\b|consumer price|wholesale price|food prices",
     "dirs": [("up", UP_W), ("down", DOWN_W)],
     "fx": {
         "up": ("Inflation rising", "neg",
                "Prices in India are rising faster (higher inflation). When inflation is high, the RBI is less likely "
                "to cut interest rates and may raise them, which is bad for loan-dependent sectors. Companies also "
                "face higher costs, and families cut back on non-essential spending.",
                [], ["realty", "autos", "nbfc", "fmcg"]),
         "down": ("Inflation easing", "pos",
                  "Prices in India are rising more slowly (lower inflation). This gives the RBI room to cut interest "
                  "rates, which helps loan-dependent sectors, and leaves more money in people's pockets.",
                  ["realty", "autos", "nbfc", "banks", "fmcg"], []),
         "": ("Inflation news", "mixed",
              "News about inflation (how fast prices are rising). Lower inflation usually leads to lower interest "
              "rates, which helps shares; higher inflation does the opposite.", [], []),
     }, "watch": ["banks", "fmcg"]},
    {"id": "growth", "topic": "📈 Economy: inflation & growth",
     "rx": r"\bgdp (growth|grows|grew|expan\w*|contract\w*|data|numbers?|forecast|estimate|projection)|"
           r"economic growth|growth (forecast|estimate|projection|outlook|rate)|\biip\b|industrial (output|production)|"
           r"\bpmi\b|core sector|eight core|(services?|manufacturing) (sector )?(growth|activity)",
     "dirs": [("up", UP_W + r"|\b(expands?|expanded|grows?|grew|beats?|strong|robust|upgrades?|upgraded|lifts?)\b"),
              ("down", DOWN_W + r"|\b(contracts?|contracted|weak|downgrades?|downgraded|misses?|missed)\b")],
     "fx": {
         "up": ("Economy growing faster", "pos",
                "India's economy is growing faster (or experts raised their growth forecast). A faster-growing economy "
                "usually means more sales and profits for companies, especially banks, infrastructure, cement and "
                "carmakers.", ["banks", "infra", "cement", "autos"], []),
         "down": ("Economy slowing", "neg",
                  "India's economy is growing more slowly (or experts cut their forecast). Companies may sell less. "
                  "Banks, infrastructure and carmakers feel it most; daily-use goods and medicines usually hold up "
                  "better because people need them anyway.", ["fmcg", "pharma"], ["banks", "infra", "cement", "autos"]),
         "": ("Economic growth news", "mixed",
              "News about how fast India's economy is growing. Faster growth usually means higher company profits.",
              [], []),
     }, "watch": ["banks", "infra"]},
    {"id": "fii", "topic": "💸 Foreign investors (FII/FPI)",
     "rx": r"\bfpis?\b|\bfiis?\b|foreign (portfolio )?investors?|foreign funds|foreign outflows?|foreign inflows?",
     "also": r"\b(buy\w*|bought|sell\w*|sold|inflows?|outflows?|pull\w* out|withdraw\w*|pump\w*|invest(ed|s)\b|"
             r"net (buyers?|sellers?)|dump\w*|offload\w*|pour\w*)",
     "dirs": [("up", r"\b(buy\w*|bought|inflows?|pump\w*|invest(ed|s)|net buyers?|pour\w*)\b"),
              ("down", r"\b(sell\w*|sold|outflows?|pull\w* out|withdraw\w*|dump\w*|exit\w*|net sellers?|offload\w*)\b")],
     "fx": {
         "up": ("Foreign investors buying", "pos",
                "Foreign investors (FIIs/FPIs) are putting money into Indian shares. They own a big part of India's "
                "largest companies, so their buying usually lifts the Nifty and Sensex, especially large banks and "
                "IT companies, and supports the rupee.", ["banks", "it"], []),
         "down": ("Foreign investors selling", "neg",
                  "Foreign investors (FIIs/FPIs) are taking money out of Indian shares. They own a big part of India's "
                  "largest companies, so their selling usually pulls the Nifty and Sensex down, especially large banks, "
                  "and weakens the rupee. Indian mutual funds buying at the same time can soften the fall.",
                  [], ["banks", "it"]),
     }, "watch": ["banks"]},
    {"id": "monsoon", "topic": "🌾 Monsoon & farming",
     "rx": r"monsoon|rainfall|el ni[nñ]o|la ni[nñ]a|kharif|rabi (sowing|crop|output)|heatwave|drought|reservoirs?",
     "dirs": [("down", r"\b(below[- ]normal|deficit|deficient|weak|delay\w*|drought|el ni[nñ]o|heatwave|scanty|"
                       r"falls?|fell|lower|hit|hits)\b|below \d+%"),
              ("up", r"\b(above[- ]normal|normal|surplus|excess|good|strong|la ni[nñ]a|bountiful|record|higher|rises?)\b")],
     "first_listed_wins": True,
     "fx": {
         "up": ("Good monsoon / farm news", "pos",
                "Good rains mean better crops and more money for farmers, who then buy more tractors, two-wheelers, "
                "fertilisers and daily-use goods. Food prices also stay in check, which helps keep inflation low.",
                ["rural", "fertiliser", "fmcg", "autos"], []),
         "down": ("Weak monsoon / farm worry", "neg",
                  "Weak or late rains can hurt crops and farmers' incomes, so rural buying of tractors, two-wheelers "
                  "and daily-use goods can slow, and food prices can rise (higher inflation).",
                  [], ["rural", "fertiliser", "fmcg", "autos"]),
     }, "watch": ["rural", "fmcg"]},
    {"id": "sebi_rules", "topic": "⚖️ Market & banking rules",
     "rx": r"\bsebi\b", "also": r"f&o|derivatives?|futures|options|expiry|lot size|margins?|rules?|norms?|framework|"
                                r"circular|consultation|proposes?|proposal|regulations?",
     "dirs": [("up", r"\b(tighten\w*|stricter|curbs?|restrict\w*|hikes?|raises?|higher|bans?|caps?)\b"),
              ("down", r"\b(eases?|eased|relax\w*|lowers?|simplif\w*|reduc\w*|cuts?)\b")],
     "fx": {
         "up": ("SEBI tightens market rules", "neg",
                "SEBI, the stock-market regulator, is making trading rules stricter (for example for futures and "
                "options). This protects small investors but usually reduces trading, which hurts brokers and stock "
                "exchanges that earn per trade.", [], ["brokers"]),
         "down": ("SEBI eases market rules", "pos",
                  "SEBI, the stock-market regulator, is making rules easier. Easier rules usually mean more trading and "
                  "new listings, which helps brokers and exchanges.", ["brokers"], []),
         "": ("New SEBI market rules", "mixed",
              "SEBI, the stock-market regulator, changed or proposed rules for how shares, funds or derivatives are "
              "traded. Brokers and exchanges feel these changes first.", [], []),
     }, "watch": ["brokers"]},
    {"id": "rbi_rules", "topic": "⚖️ Market & banking rules",
     "rx": r"\brbi\b|reserve bank",
     "also": r"(?=.*\b(banks?|nbfcs?|lenders?|loans?|credit|microfinance|unsecured)\b)"
             r"(?=.*\b(rules?|norms?|guidelines?|framework|directions?|circular|scrutiny|curbs?|eases?|relax\w*|"
             r"tighten\w*|screws|proposal|proposes?|draft|risk weights?|penalt\w*|bars?|bans?)\b)",
     "not": r"fd rates?|fixed deposits?|repo",
     "dirs": [("up", r"\b(tighten\w*|stricter|curbs?|restrict\w*|penalt\w*|fines?|bars?|bans?|higher risk|"
                     r"raises? risk|hikes? risk|screws|scrutiny|crack\w* down)\b"),
              ("down", r"\b(eases?|eased|relax\w*|lowers?|simplif\w*|reduc\w*|cuts?|boosts?|liquidity)\b")],
     "fx": {
         "up": ("RBI tightens rules for lenders", "neg",
                "The RBI is making rules stricter for banks or finance companies (for example on certain loans). "
                "Lenders may have to slow down lending or set aside more money, which can hurt their growth for a "
                "while, but makes the system safer.", [], [NAMED, "nbfc"]),
         "down": ("RBI eases rules for lenders", "pos",
                  "The RBI is easing rules for banks or finance companies, or adding money to the banking system. "
                  "Lenders can lend more, which usually helps their growth.", [NAMED, "nbfc"], []),
         "": ("New RBI rules for lenders", "mixed",
              "The RBI announced or proposed rules for banks or finance companies. Stricter rules usually slow lending "
              "for a while; easier rules help it.", [], []),
     }, "watch": ["banks", "nbfc"]},
    {"id": "govt_scheme", "topic": "📒 Budget & government spending",
     "rx": r"cabinet (approves?|clears?|nod)|\bpli\b|production[- ]linked|incentive scheme|scheme (worth|with an outlay)|"
           r"outlay of|government (approves?|clears?)|centre (approves?|clears?)",
     "dirs": [],
     "fx": {"": ("Government scheme or approval", "pos",
                 "The government approved a scheme, spending plan or incentive for a sector. Companies in that sector "
                 "usually benefit over the coming months and years (not overnight), as orders or subsidies arrive.",
                 [NAMED], [])},
     "watch": [], "need_named": True},
]
for _t in THEMES:
    _t["_rx"] = re.compile(_t["rx"], re.I)
    _t["_also"] = re.compile(_t["also"], re.I) if _t.get("also") else None
    _t["_not"] = re.compile(_t["not"], re.I) if _t.get("not") else None
    _t["_dirs"] = [(d, re.compile(p, re.I)) for d, p in _t["dirs"]]

MAYBE = re.compile(r"\b(may|might|likely|expected|expects?|could|seen|sees|plans?|planning|proposes?|proposed|proposal|"
                   r"draft|mulls?|considers?|weighs?|eyes|eyeing|mooted|set to|poll|ahead of|hopes?|looms?|nears?|talks|"
                   r"negotiat\w*|close to|wants?|seeks?|pushes|presses|braces?|bets?|odds|wish ?list|look(s|ing)? (to|for)|"
                   r"urges?|demands?|calls? for|in sight|predicts?|forecasts?|signals?)\b", re.I)
# RBI rate decisions come in the first days of every second month (February, April, June...). A "RBI keeps / raises
# repo rate" headline on any other day is an old story that a website published again (DD News did this on 27 Dec 2026
# with three different decisions), and other rate headlines then are comments, not a new decision.
RBI_DECISION = re.compile(r"\b(rbi|reserve bank)( of india)?('s)?( mpc| monetary policy committee)?\b[^,;]{0,25}\b(raises?|raised|"
                          r"hikes?|hiked|cuts?|lowers?|slashes|reduces?|keeps?|kept|holds?|leaves?|maintains?|retains?|"
                          r"announces?|increases?)\b.{0,40}\b(repo|policy|interest|key|lending)?\b.{0,12}\brates?\b|"
                          r"repo rate (is |was )?(hiked|raised|increased|cut|reduced|lowered|kept|unchanged|retained)", re.I)
MPC_STARTS = re.compile(r"\bmpc\b.{0,20}(meeting|meet) (begins|starts|kicks)", re.I)
CRUDE_UP = re.compile(r"(crude|brent|oil)( oil)?( prices?)? (nears?|tops?|crosses|crossed|above|at|near|breaches|hovers? (near|above)|"
                      r"stays? (high|above)|holds? above) (us)?\$\s?\d|(elevated|costlier|high|surging|rising|soaring) (crude|oil|brent)|"
                      r"(crude|brent|oil)( oil)?( prices?)?,?( and| &)?( fiis?| fpis?| foreign)?( selling)? (weighs?|drags?)", re.I)
# a move word that belongs to something else in the headline: "Sensex falls as crude...", "stocks slide as oil..."
OTHER_SUBJECT = re.compile(r"\b(sensex|nifty|rupee|stocks?|shares?|markets?|equities|indices|index|bonds?|dalal street|gold|"
                           r"silver)\b[\w\s,&'-]{0,25}$", re.I)


def _rbi_season(when) -> bool:
    """Is this date inside the days around an RBI policy decision (1st to 12th of an even month)?"""
    t = pd.to_datetime(when, errors="coerce")
    return pd.isna(t) or (t.month % 2 == 0 and t.day <= 12)
# opinion pieces, explainers and tips that mention a theme word but are not news events
NOT_NEWS = re.compile(r"\b(opinion|column|podcast|quiz|webinar|stocks? to buy|best .{0,20} to buy|"
                      r"how to (save|invest|read)|personal finance|mutual funds? to)\b", re.I)
# explainers, previews and questions are not events; the event itself is usually reported in another headline
QUESTION = re.compile(r"^(why|how|what|when|where|which|who|can|could|should|will|would|is|are|does|do|did|has|have|"
                      r"inside|seizing|data recap|explained|opinion|view|editorial|analysis)\b|\?\s*$|\?\s|"
                      r"\b(outlook for|prediction|preview|explainer|recap|newsletter|says expert|experts? says?|"
                      r"how many times|at (one|two|three)\b|years? of)\b|:\s*experts?\s*$|"
                      r"ahead of .{0,25}\b(fed|rbi|mpc|policy|budget)\b", re.I)
TRADE_STALL = re.compile(r"\b(not|no|won't|wont|unlikely|fails?|failed|stall\w*|delay\w*|collaps\w*|snags?|hurdles? remain|"
                         r"stuck|breaks? down|deadlock|row remains|dispute persists)\b", re.I)
KEEP_UNCLEAR = {"budget", "govt_scheme", "sebi_rules", "rbi_rules"}
NOT_INDIA_INFL = re.compile(r"\b(us|u\.s\.|american|euro ?zone|uk|british|japan\w*|china|chinese|german\w*)\b", re.I)


NEAREST = {"crude", "rupee", "gold", "inflation", "growth"}


def _direction(theme: dict, text: str) -> str:
    """The direction whose word appears first in the headline ('' if none)."""
    if theme["id"] == "crude" and CRUDE_UP.search(text):
        return "up"
    if theme["id"] == "rupee" and re.search(r"(surrender|erase|pare|give|gave|trim)\w*( up)?( \w+)? gains?|under pressure|"
                                            r"sustained pressure", text, re.I):
        return "down"
    if theme["id"] in NEAREST:  # prices: the move word next to the thing that moved ("stocks up as oil retreats")
        m0 = theme["_rx"].search(text)
        best = None
        for d, rx in theme["_dirs"]:
            for m in rx.finditer(text):
                if theme["id"] == "crude" and not re.match(r"\s+(global |us )?(crude|oil|brent)", text[m.end():], re.I):
                    clause = re.split(r"\b(?:as|on|after|amid|while|tracking)\b|[;,]", text[:m.start()])[-1]
                    if OTHER_SUBJECT.search(clause) and not theme["_rx"].search(clause):
                        continue
                # a word right after the subject ("oil prices retreat") beats one before it ("stocks higher as oil")
                dist = m.start() - m0.end() if m.start() >= m0.end() else 25 + m0.start() - m.end()
                if best is None or dist < best[0]:
                    best = (dist, d)
        return best[1] if best else ""
    if theme.get("first_listed_wins"):
        return next((d for d, rx in theme["_dirs"] if rx.search(text)), "")
    best = None
    for d, rx in theme["_dirs"]:
        m = rx.search(text)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), d)
    return best[1] if best else ""


def _stocks(keys: list[str], limit: int = 6) -> list[str]:
    out = []
    for k in keys:
        for s in SECTORS[k][2]:
            if s not in out:
                out.append(s)
    return out[:limit]


def _expand(keys: list[str], named: list[str]) -> list[str]:
    out = []
    for k in keys:
        for k2 in (named if k == NAMED else [k]):
            if k2 in SECTORS and k2 not in out:
                out.append(k2)
    return out


MOOD_TEXT = {"pos": "🟢 Positive for the market", "neg": "🔴 Negative for the market",
             "mixed": "🟡 Mixed: good for some sectors, bad for others"}


def verdict(mood: str, gain_k: list[str], lose_k: list[str], watch_k: list[str]) -> str:
    """One line a user can read in two seconds, e.g. '🔴 Negative for the market. Good for: Defence. Bad for: Airlines'."""
    def names(keys):
        return ", ".join(SECTORS[k][0] for k in keys[:3])
    v = MOOD_TEXT.get(mood, MOOD_TEXT["mixed"])
    if not (gain_k or lose_k):
        if watch_k:
            v = "🟡 Watch: the effect depends on the details. Sectors to watch: " + names(watch_k)
        return v
    if mood == "mixed":
        v = "🟡 Mixed"
    parts = [v]
    if gain_k:
        parts.append("Good for: " + names(gain_k))
    if lose_k:
        parts.append("Bad for: " + names(lose_k))
    return ". ".join(parts)


def _event_part(h: str) -> str:
    """'RBI hikes repo rate to 6%: What it means for your EMIs' -> 'RBI hikes repo rate to 6%'."""
    parts = re.split(r"\s*(?::|\||—| - )\s*", h)
    keep = [parts[0]] if parts else [h]
    for p_ in parts[1:]:
        if re.match(r"(what|how|why|check|know|here|all you|explained|key|full list|details|sectors|impact|"
                     r"will|should|can|is|are)\b", p_, re.I):
            break
        keep.append(p_)
    return ": ".join(x for x in keep if x)


def explain(headline: str, details: str = "", when=None) -> dict | None:
    """Theme, direction and plain-language effects for one headline, or None if it isn't big-picture news.
    when: the publishing time, used to tell a new RBI decision from an old one published again."""
    h = _event_part(re.sub(r"\s+", " ", str(headline or "")).strip().lstrip("| "))
    if not h or NOT_NEWS.search(h) or QUESTION.search(h) or "?" in str(headline):
        return None
    for th in THEMES:
        if not th["_rx"].search(h):
            continue
        if th["_also"] is not None and not th["_also"].search(h):
            continue
        if th["_not"] is not None and th["_not"].search(h):
            continue
        if th["id"] == "inflation" and NOT_INDIA_INFL.search(h) and not re.search(r"\bindia", h, re.I):
            continue  # foreign inflation: only matters through the Fed, which has its own theme
        named = sectors_named(h)
        if th.get("need_named") and not named:
            continue
        d = _direction(th, h)
        if th["id"] == "rbi_policy" and when is not None and not _rbi_season(when):
            if MPC_STARTS.search(h) or (RBI_DECISION.search(h) and not MAYBE.search(h)):
                return None     # an old decision, published again
            d = ""              # comment on rates, not a new decision
        if th["id"] == "trade" and d == "down" and re.search(r"\b(impos(e|es|ed|ing)|slaps?)\b", h, re.I):
            d = "up"            # "Trump signs order imposing 100% tariff"
        if th["id"] == "gst" and re.search(r"evasion|arrest|prosecution|fraud|notices?|compliance|registration|refunds?", h, re.I):
            d = ""              # GST law and enforcement, not a change in the tax rate
        if th["id"] == "gst" and re.search(r"collection|mop-?up|revenue", h, re.I):
            d = "coll_up" if d == "up" else "coll_down" if d == "down" else ""
        if th["id"] == "trade" and d != "up" and TRADE_STALL.search(h) and \
                re.search(r"deals?|pacts?|agreements?|\bftas?\b|talks|negotiations?", h, re.I):
            d = "stall"
        fx = th["fx"].get(d) if d else None
        if fx is None:
            # no clear direction: keep it only for themes where the news itself is the event (Budget, new rules)
            if (th["dirs"] and th["id"] not in KEEP_UNCLEAR and th["id"] != "rbi_policy") or "" not in th["fx"]:
                continue
            d, fx = "", th["fx"][""]
        title, mood, simple, gain, lose = fx
        gain_k, lose_k = _expand(gain, named), _expand(lose, named)
        lose_k = [k for k in lose_k if k not in gain_k]
        watch_k = [] if (gain_k or lose_k) else _expand(th.get("watch", []), named)
        if NAMED in gain + lose and not named:
            simple += " (The headline does not name the product, so open the link to see which sector it is.)"
        maybe = bool(MAYBE.search(h))
        line = verdict(mood, gain_k, lose_k, watch_k)
        if maybe and d and (gain_k or lose_k):   # a hope, forecast or request must not read like a done thing
            simple = "Not final yet: this is a forecast, request or plan. If it happens, this is the usual effect. " + simple
            line = line.replace(" Positive for", " If it happens: positive for").replace(" Negative for", " If it happens: negative for")
        return {"theme": th["id"], "topic": th["topic"], "direction": d, "title": title, "mood": mood,
                "verdict": line, "simple": simple,
                "gain_sectors": " · ".join(SECTORS[k][0] for k in gain_k),
                "gain_stocks": " ".join(_stocks(gain_k)),
                "lose_sectors": " · ".join(SECTORS[k][0] for k in lose_k),
                "lose_stocks": " ".join(_stocks(lose_k)),
                "watch_sectors": " · ".join(SECTORS[k][0] for k in watch_k),
                "watch_stocks": " ".join(_stocks(watch_k)),
                "maybe": "yes" if maybe else ""}
    return None


# ------------------------------------------------------------------ reading the sources
def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S | re.I)
    if not m:
        return ""
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s)))
    return re.sub(r"\s+", " ", s).strip()


def _ist(when) -> str:
    try:
        t = pd.Timestamp(str(when).strip())
        t = t.tz_convert(IST) if t.tzinfo else t.tz_localize(IST)
        return t.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _get(url: str, timeout: int = 40) -> str:
    import requests
    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
    return r.text


def _rss(url: str) -> list[dict]:
    return [{"title": _tag(it, "title"), "description": _tag(it, "description"), "link": _tag(it, "link"),
             "published": _ist(_tag(it, "pubDate")), "source_tag": _tag(it, "source")}
            for it in re.findall(r"<item[ >](.*?)</item>", _get(url), re.S | re.I)]


def _row(published, source, headline, details, link, official=False, fx=None) -> dict | None:
    fx = fx or explain(headline, details, published or None)
    if not fx:
        return None
    return {"published": published, "source": source, "official": "yes" if official else "",
            "headline": str(headline).strip()[:240], "details": str(details or "").strip()[:500],
            "link": str(link or "").strip(), "reports": 1, **fx}


def _rate(text: str, name: str) -> str | None:
    m = re.search(name + r"[^.]{0,160}?(\d{1,2}\.\d{1,2})\s*(?:per cent|%)", text, re.I)
    return m.group(1) if m else None


def rbi_official() -> list[dict]:
    """RBI policy decisions from RBI's own press-release feed (the repo rate is read from the statement)."""
    out = []
    for it in _rss(RBI_RSS):
        if not re.search(r"monetary policy statement|resolution of the monetary policy committee", it["title"], re.I):
            continue
        desc = it["description"]
        repo = _rate(desc, r"policy repo rate")
        sent = re.search(r"[^.]*policy repo rate[^.]*\.", desc, re.I)
        sent = sent.group(0) if sent else ""
        move = ("raises" if re.search(r"increase|hike|raise", sent, re.I) else
                "cuts" if re.search(r"reduce|cut|lower", sent, re.I) else
                "keeps unchanged" if re.search(r"keep|unchanged|retain|hold", sent, re.I) else "")
        if not (repo and move):
            continue
        head = (f"RBI keeps repo rate unchanged at {repo}%" if move == "keeps unchanged"
                else f"RBI {move} repo rate to {repo}%")
        r_ = _row(it["published"], "RBI (official)", head, sent, it["link"], official=True)
        if r_:
            out.append(r_)
    print(f"[market news] RBI official: {len(out)} policy decision(s)")
    return out


def fed_official() -> list[dict]:
    """US Fed rate decisions: the FOMC statement page says 'decided to raise/lower/maintain the target range'."""
    out = []
    for it in _rss(FED_RSS)[:12]:
        if not re.search(r"fomc statement", it["title"], re.I) or not it["link"]:
            continue
        try:
            page = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", _get(it["link"], 30))))
        except Exception as e:
            print(f"[market news] Fed statement not readable: {e!r}")
            continue
        m = re.search(r"decided to (raise|lower|maintain) the target range for the federal funds rate (?:at|to) "
                      r"([^.]{3,40}?) percent", page, re.I)
        if not m:
            continue
        verb = {"raise": "raises", "lower": "cuts", "maintain": "keeps unchanged"}[m.group(1).lower()]
        head = f"US Fed {verb} interest rates" + (f" at {m.group(2)}%" if verb == "keeps unchanged" else f" to {m.group(2)}%")
        r_ = _row(it["published"], "US Federal Reserve (official)", head, m.group(0), it["link"], official=True)
        if r_:
            out.append(r_)
    print(f"[market news] Fed official: {len(out)} decision(s)")
    return out


def news_feeds() -> list[dict]:
    out = []
    for src, urls in NEWS_FEEDS.items():
        for u in urls:
            try:
                items = _rss(u)
            except Exception as e:
                print(f"[market news] {src} not readable: {e!r}")
                continue
            kept = [r_ for it in items if (r_ := _row(it["published"], src, it["title"], it["description"], it["link"]))]
            print(f"[market news] {src}: {len(kept)} of {len(items)} headlines are big-picture news")
            out += kept
    for u in GOOGLE_NEWS:
        try:
            items = _rss(u)
        except Exception as e:
            print(f"[market news] Google News not readable: {e!r}")
            continue
        n0 = len(out)
        for it in items:
            pub = it["source_tag"] or "Google News"
            title = re.sub(r"\s+-\s+" + re.escape(pub) + r"\s*$", "", it["title"]) if it["source_tag"] else it["title"]
            r_ = _row(it["published"], pub, title, "", it["link"])
            if r_:
                out.append(r_)
        print(f"[market news] Google News search: {len(out) - n0} of {len(items)}")
    return out


# ------------------------------------------------------------------ merging into stories
_STOP = set("the a an of to in on for and or as at by with from is are be its it this that after over into amid "
            "says said will may could india india's indian rs crore what means how why impact market markets stock "
            "stocks sensex nifty investors new more check here know latest today amid despite against us u.s. "
            "rate rates interest hike hikes hiked cut cuts repo policy tariff tariffs trade deal rbi fed rupee dollar "
            "crude oil price prices".split())
# for these, every headline of the same theme and direction within a few days is the same event
ONE_EVENT_DAYS = {"rbi_policy": 3, "fed": 3, "rupee": 0, "crude": 0, "gold": 0, "fii": 1, "inflation": 2}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9%]+", str(s).lower()) if w not in _STOP and len(w) > 1}


def _same_story(a: dict, b: dict) -> bool:
    if a["theme"] != b["theme"]:
        return False
    days = abs((a["when"].normalize() - b["when"].normalize()).days)
    if a["theme"] in ONE_EVENT_DAYS:
        return a["direction"] == b["direction"] and days <= ONE_EVENT_DAYS[a["theme"]]
    if days > 3:
        return False
    wa, wb = a["_w"], b["_w"]
    return bool(wa and wb) and (len(wa & wb) >= 2 or len(wa & wb) / len(wa | wb) >= 0.3)


def merge(rows: list[dict], old: pd.DataFrame) -> pd.DataFrame:
    """Old + new, newest first. Headlines about the same event (from several papers) share a 'story' number; the
    first row of each story (official first, then the newest) is the one the app shows."""
    new = pd.DataFrame(rows)
    d = pd.concat([new, old], ignore_index=True) if len(old) else new
    if d.empty:
        return pd.DataFrame(columns=COLS)
    for c in COLS:
        if c not in d.columns:
            d[c] = ""
    d = d[COLS].fillna("")
    d["when"] = pd.to_datetime(d.published, errors="coerce")
    cut = pd.Timestamp(dt.datetime.now(IST).replace(tzinfo=None)) - pd.Timedelta(days=KEEP_DAYS)
    d = d[d["when"].notna() & (d["when"] >= cut)]
    d = d.drop_duplicates("link", keep="first").drop_duplicates("headline", keep="first")
    d["_o"] = d.official.eq("yes").map({True: 0, False: 1})
    d = d.sort_values(["_o", "when"], ascending=[True, False])
    recs = d.to_dict("records")
    leaders: list[dict] = []
    for r in recs:
        r["_w"] = _words(r["headline"])
        for ld in leaders:
            if _same_story(ld, r) or any(_same_story(m, r) for m in ld["_members"][-5:]):
                r["story"] = ld["story"]
                ld["_members"].append(r)
                break
        else:
            r["story"] = len(leaders) + 1
            r["_members"] = [r]
            leaders.append(r)
    for ld in leaders:
        n = len(ld["_members"])
        for m in ld["_members"]:
            m["reports"] = n
            m["lead"] = "yes" if m is ld else ""
    out = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in recs])
    return out.sort_values(["when", "lead"], ascending=[False, False])[COLS + ["story", "lead"]]


def reexplain(old: pd.DataFrame) -> pd.DataFrame:
    """Headlines saved earlier are explained again with today's rules, so a corrected rule also corrects them."""
    out = []
    for r in old.to_dict("records"):
        if r.get("official") != "yes":
            fx = explain(r.get("headline", ""), r.get("details", ""), r.get("published") or None)
            if not fx:
                continue
            r.update(fx)
        out.append(r)
    return pd.DataFrame(out, columns=old.columns)


def build() -> pd.DataFrame:
    rows = []
    for fn in (rbi_official, fed_official, news_feeds):
        try:
            rows += fn()
        except Exception as e:
            print(f"[market news] {fn.__name__} failed: {e!r}")
    try:
        old = pd.read_csv(OUT, dtype=str).fillna("")
        old = old.drop(columns=[c for c in ("story", "lead") if c in old.columns])
        old = reexplain(old)
    except Exception:
        old = pd.DataFrame(columns=COLS)
    if not rows:
        print("[market news] no source could be read; keeping the previous file")
        return old
    d = merge(rows, old)
    OUT.parent.mkdir(exist_ok=True)
    d.to_csv(OUT, index=False)
    print(f"[market news] saved {len(d)} headlines in {d.story.nunique()} stories to {OUT.name}:",
          d[d.lead == "yes"].theme.value_counts().to_dict())
    return d


def _selftest() -> None:
    cases = [
        ("RBI hikes repo rate by 50 bps to 6%: What it means for your loans", "rbi_policy", "up"),
        ("RBI keeps repo rate unchanged at 5.5%, retains neutral stance", "rbi_policy", "hold"),
        ("RBI cuts repo rate by 25 basis points to 5.25%", "rbi_policy", "down"),
        ("U.S. Fed raises interest rates despite extraordinary Trump pressure", "fed", "up"),
        ("Government lifts ban on export of non-basmati rice", "export_curbs", "down"),
        ("Govt imposes anti-dumping duty on Chinese steel imports for five years", "india_duty", "up"),
        ("Trump slaps additional 25% tariff on Indian goods", "trade", "up"),
        ("India-EU 'mother of all deals' clears key hurdle; 90% of tariffs set for cuts", "trade", "down"),
        ("US imposes fresh sanctions on Russian oil majors Rosneft, Lukoil", "sanctions", "up"),
        ("Brent crude jumps 4% as Middle East conflict escalates", "crude", "up"),
        ("Israel, Iran agree to ceasefire after 12 days of war", "war", "down"),
        ("Rupee falls 20 paise to record low of 91.2 against US dollar", "rupee", "down"),
        ("Retail inflation eases to 1.5% in November on cheaper food", "inflation", "down"),
        ("ADB raises India's FY27 GDP growth forecast to 7.1%", "growth", "up"),
        ("FPIs pull out Rs 12,000 crore from equities in first week of December", "fii", "down"),
        ("GST collections rise 9% to Rs 1.9 lakh crore in November", "gst", "coll_up"),
        ("GST Council cuts rate on cement and small cars to 18%", "gst", "down"),
        ("IMD forecasts above-normal monsoon this year", "monsoon", "up"),
        ("Sebi tightens F&O rules, raises lot size for index derivatives", "sebi_rules", "up"),
        ("RBI tightens screws on NBFC investors: stricter checks proposed", "rbi_rules", "up"),
        ("Cabinet approves Rs 22,919 crore PLI scheme for electronics components", "govt_scheme", ""),
        ("Union Budget 2027: What the market expects from the finance minister", "budget", ""),
        ("Hemraj Group builds rice plants in Nigeria, expands export reach", None, None),
        ("Seeing COP31 through a metaphor", None, None),
        ("Jharkhand utilities propose major power tariff hikes for FY 2027-28", None, None),
        ("Nashik DPC sanctions Rs3cr for 150 agricultural drones for women", None, None),
        ("Maldives braces for severe cyclone Kaani on Friday as IMD warns of gale-force winds", None, None),
        ("US Treasury announces new sanctions on Iran shipping network", "sanctions", "up"),
        ("Ireland edges past Singapore in FPI assets under custody in India", None, None),
        ("1 in 4 major Indian reservoirs filled below 40% of capacity", "monsoon", "down"),
        ("RBI steps up scrutiny of gold loans as bullion price slump raises collateral risks", "rbi_rules", "up"),
        ("Global industry bodies back Sebi's plan to scrap FPI disclosure framework", "sebi_rules", ""),
        ("Gov Malhotra at two: RBI's policy pendulum swings from rate cuts to hikes", None, None),
        ("MPC Forex Level: Forex reserves drop $1.51 billion to $699.39 billion", None, None),
        ("8th pay panel hikes may raise fiscal burden by 0.6% of GDP in FY28: Icra", None, None),
        ("GCCs cut planned hiring by 30-50% amid AI, geopolitical uncertainty: Report", None, None),
        ("IndiGo, Asian Paints, HPCL shares surge: Oil-sensitive stocks gain on 4.6% pullback in crude", "crude", "down"),
        ("Indian Stocks Edge Higher as Oil Prices Remain Stable, Rupee Weakens", "rupee", "down"),
        ("US not prepared to announce trade deal with India at G20: Secretary of State Rubio", "trade", "stall"),
        ("Why Canada needs a trade agreement with India", None, None),
        ("US Fed rate decision on December 9: Will gold prices fall in India if the central bank raises rates?", None, None),
        ("EU Council clears India-EU FTA signing ahead of Modi's visit to Brussels", "trade", "down"),
        ("India, U.S. hold 'positive, forward-looking' discussions on trade pact", None, None),
        ("GST registration cancellation to go automatic from Dec 1, refund streamlined", None, None),
        ("RBI hikes repo rate by 50 bps to 6%: What it means for your loans, EMIs and savings", "rbi_policy", "up"),
        ("Indian Stocks Edge Higher as Oil Prices Retreat", "crude", "down"),
        ("Sensex falls, Nifty below 25,500 as crude oil nears $90", "crude", "up"),
        ("Stock markets decline amid elevated crude oil prices, selling in PSU banks", "crude", "up"),
        ("Sensex, Nifty Rebound as Crude Oil Retreats; Realty, Auto and PSU Banks Lead Gains", "crude", "down"),
        ("'Will make our mines boom': Trump signs order imposing 100% tariff on anthracite coal imports", "trade", "up"),
        ("Jio, Bharti Airtel look attractive at current valuations; 10% tariff hike likely: Axis Capital", None, None),
        ("GST evasion cases against corporates hit 5-year high in FY26; Infosys among top 10", None, None),
        ("Rupee Surrenders Early Gains as Rising Dollar Demand Weighs on Indian Currency", "rupee", "down"),
    ]
    dated = [   # RBI headlines: a new decision, an old one published again, and comments between two decisions
        ("RBI raises repo rate by 50 basis points to 6%", "2026-12-04 10:30", "up"),
        ("RBI raises repo rate by 50 basis points to 6% amid rising inflation", "2026-12-27 00:38", None),
        ("RBI keeps repo rate unchanged at 5.25%, retains neutral policy stance", "2026-12-27 00:26", None),
        ("RBI MPC meeting begins today; repo rate likely to remain unchanged", "2026-12-27 00:35", None),
        ("Falling energy prices could limit RBI rate hikes, ICICI Bank report says", "2026-12-19 16:22", ""),
    ]
    bad = 0
    for h, theme, d in cases:
        fx = explain(h)
        got = (fx["theme"], fx["direction"]) if fx else (None, None)
        ok = got == (theme, d)
        bad += not ok
        print("OK " if ok else "BAD", got, "|", h)
        if fx and not ok:
            print("     ", fx["title"])
    for h, when, d in dated:
        fx = explain(h, "", when)
        ok = (fx["direction"] if fx else None) == d
        bad += not ok
        print("OK " if ok else "BAD", fx and fx["direction"], "|", when, h)
    fx = explain("Tax reforms gather pace; investors look to Budget 2027 for LTCG, STT relief")
    if not fx or "If it happens" not in fx["verdict"]:
        bad += 1
        print("BAD a hoped-for tax cut must not read like a done one")
    fx = explain("Govt imposes anti-dumping duty on Chinese steel imports for five years")
    print("\nExample:", fx["title"], "|", fx["verdict"], "|", fx["gain_stocks"], "|", fx["simple"][:100])
    now = pd.Timestamp.now().floor("min")
    rows = [_row(str(now - pd.Timedelta(hours=i)), "test", h, "", f"x{i}") for i, h in enumerate([
        "Scotch whisky tariff row: UK presses India to fully implement trade deal",
        "India, UK ease Scotch whisky standoff with release of 50,000 litres; wider tariff dispute persists",
        "US Federal Reserve raises rates by 25 bps, sees multiple hikes in 2027",
        "U.S. Fed raises interest rates despite extraordinary Trump pressure",
        "EU Council clears India-EU FTA signing ahead of Modi's visit to Brussels"])]
    rows = [r for r in rows if r]
    m = merge(rows, pd.DataFrame(columns=COLS))
    stories = m.groupby("story").headline.apply(list).tolist()
    print("\nStories:", *stories, sep="\n  ")
    if m.story.nunique() != 3:
        bad += 1
        print("BAD story grouping: expected 3 stories")
    if bad:
        sys.exit(f"{bad} sample headline(s) explained wrongly")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _selftest()
    else:
        build()
