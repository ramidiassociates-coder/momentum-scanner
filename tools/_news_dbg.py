import requests, datetime as dt, json, collections, news
s=requests.Session(); s.headers.update({**news.BROWSER,"Accept":"application/json","Referer":"https://www.nseindia.com/"})
s.get("https://www.nseindia.com/companies-listing/corporate-filings-announcements",timeout=20)
to=dt.date.today()
items=s.get(news.NSE_ANN_API,params={"index":"equities","from_date":f"{to-dt.timedelta(days=3):%d-%m-%Y}","to_date":f"{to:%d-%m-%Y}"},timeout=40).json()
print("keys", list(items[0].keys()))
c=collections.Counter(a.get("desc","") for a in items); print(c.most_common(60))
for a in items[:400]:
    t,w=news.classify((a.get("desc") or "")+" "+(a.get("attchmntText") or ""))
    if t: print("##",t,w,"|",a.get("symbol"),"|",a.get("desc"),"|",(a.get("attchmntText") or "")[:260].replace("\n"," "))
h={**news.BROWSER,"Accept":"application/json","Referer":"https://www.bseindia.com/","Origin":"https://www.bseindia.com"}
r=requests.get(news.BSE_ANN_API,headers=h,timeout=30,params={"pageno":1,"strCat":"-1","strPrevDate":f"{to-dt.timedelta(days=2):%Y%m%d}","strScrip":"","strSearch":"P","strToDate":f"{to:%Y%m%d}","strType":"C","subcategory":"-1"})
print("BSE", r.status_code, r.headers.get("content-type"), r.text[:800])
