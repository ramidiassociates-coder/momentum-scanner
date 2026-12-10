import requests, datetime as dt, news
s=requests.Session(); s.headers.update({**news.BROWSER,"Accept":"application/json","Referer":"https://www.nseindia.com/"})
s.get("https://www.nseindia.com/companies-listing/corporate-filings-announcements",timeout=20)
to=dt.date.today()
items=s.get(news.NSE_ANN_API,params={"index":"equities","from_date":f"{to-dt.timedelta(days=3):%d-%m-%Y}","to_date":f"{to:%d-%m-%Y}"},timeout=40).json()
for a in items[:700]:
    t,w=news.classify_filing(a.get("desc"), a.get("attchmntText"))
    if t: print("##",t,w,"|",a.get("symbol"),"|",a.get("desc"),"|",news.filing_headline(a.get("desc"),a.get("attchmntText"))[:200])
h={**news.BROWSER,"Accept":"application/json, text/plain, */*","Referer":"https://www.bseindia.com/","Origin":"https://www.bseindia.com"}
for prev in (to, to-dt.timedelta(days=1)):
    r=requests.get(news.BSE_ANN_API,headers=h,timeout=30,params={"pageno":1,"strCat":"-1","strPrevDate":f"{prev:%Y%m%d}","strScrip":"","strSearch":"P","strToDate":f"{to:%Y%m%d}","strType":"C","subcategory":"-1"})
    print("BSE", prev, r.status_code, r.text[:300])
