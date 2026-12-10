import re, requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
FEEDS = {
 "RBI press": "https://www.rbi.org.in/pressreleases_rss.xml",
 "RBI notifications": "https://www.rbi.org.in/notifications_rss.xml",
 "PIB all": "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
 "Fed monetary": "https://www.federalreserve.gov/feeds/press_monetary.xml",
 "ET economy": "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms",
 "ET policy": "https://economictimes.indiatimes.com/news/economy/policy/rssfeeds/1106944246.cms",
 "ET foreign trade": "https://economictimes.indiatimes.com/news/economy/foreign-trade/rssfeeds/1200949414.cms",
 "ET indicators": "https://economictimes.indiatimes.com/news/economy/indicators/rssfeeds/1286551815.cms",
 "ET markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
 "MC economy": "https://www.moneycontrol.com/rss/economy.xml",
 "MC latest": "https://www.moneycontrol.com/rss/latestnews.xml",
 "Mint economy": "https://www.livemint.com/rss/economy",
 "Mint markets": "https://www.livemint.com/rss/markets",
 "BS economy": "https://www.business-standard.com/rss/economy-102.rss",
 "BL economy": "https://www.thehindubusinessline.com/economy/feeder/default.rss",
 "Hindu business": "https://www.thehindu.com/business/Economy/feeder/default.rss",
 "GNews RBI": "https://news.google.com/rss/search?q=RBI+repo+rate+when:7d&hl=en-IN&gl=IN&ceid=IN:en",
 "GNews tariff": "https://news.google.com/rss/search?q=India+tariff+OR+%22import+duty%22+when:7d&hl=en-IN&gl=IN&ceid=IN:en",
}
for k, u in FEEDS.items():
    try:
        r = requests.get(u, headers=UA, timeout=30)
        items = re.findall(r"<item[ >](.*?)</item>", r.text, re.S | re.I)
        titles = [re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<title[^>]*>(.*?)</title>", i, re.S) or [None, ""])[1])[:110] for i in items[:6]]
        dates = [(re.search(r"<pubDate>(.*?)</pubDate>", i, re.S) or [None, ""])[1] for i in items[:2]]
        print(f"=== {k}: {r.status_code} items={len(items)} dates={dates}")
        for t in titles: print("   ", t)
        if items: print("   DESC:", re.sub(r"\s+"," ",(re.search(r"<description[^>]*>(.*?)</description>", items[0], re.S) or [None, ""])[1])[:300])
    except Exception as e:
        print(f"=== {k}: ERROR {e!r}")
