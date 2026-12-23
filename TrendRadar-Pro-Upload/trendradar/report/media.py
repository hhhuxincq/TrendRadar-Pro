"""Public feeds share the existing TrendRadar parser and RSS database schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
import requests

from trendradar.crawler.rss.parser import RSSParser
from trendradar.storage.base import RSSData, RSSItem
from trendradar.storage.local import LocalStorageBackend
from .edition import STATE, read, save, safe
from .international import BBC, SG, LOCAL

FEEDS = {
    "bbcnews": [
        "BBC News",
        "https://feeds.bbci.co.uk/news/rss.xml"
    ],
    "bbcworld": [
        "BBC World Service",
        "https://www.bbc.co.uk/programmes/p02nq0gn/episodes/downloads.rss"
    ],
    "ft": [
        "Financial Times",
        "https://www.ft.com/world?format=rss"
    ],
    "guardian": [
        "The Guardian",
        "https://www.theguardian.com/world/rss"
    ],
    "cna": [
        "CNA",
        "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6311"
    ],
    "st": [
        "The Straits Times",
        "https://www.straitstimes.com/news/world/rss.xml"
    ],
    "dwzh": [
        "DW 中文",
        "https://rss.dw.com/rdf/rss-chi-all"
    ],
    "dw": [
        "DW English",
        "https://rss.dw.com/rdf/rss-en-world"
    ],
    "aj": [
        "Al Jazeera",
        "https://www.aljazeera.com/xml/rss/all.xml"
    ],
    "bbc-zh": [
        "BBC 中文 RSS",
        "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"
    ]
}
REGIONS = ["中国大陆","港澳","新加坡及东南亚","欧美","日韩","其他地区"]


def metadata(key):
    region = "新加坡及东南亚" if key in ("cna","st","zaobao") else "其他地区" if key=="aj" else "欧美"
    return region, "zh" if key in ("dwzh","bbc-zh","bbc","zaobao") else "en"


def download(url):
    with requests.get(url, timeout=(4,9)) as response:
        response.raise_for_status()
        return response.content.decode("utf8","replace")


def pull(key, now, fetch):
    name,url=FEEDS[key]
    try:
        content=fetch(url)
        if not content.lstrip().startswith("<") or re.search(r"<html\b",content[:500],re.I):
            return [], "非 XML"
        items=RSSParser().parse(content,url)
        result={}
        region,lang=metadata(key)
        for article in items:
            if not (article.title and safe(article.url) and article.published_at):
                continue
            try:
                dt=datetime.fromisoformat(article.published_at.replace("Z","+00:00"))
                if dt.tzinfo is None:
                    dt=dt.replace(tzinfo=timezone.utc)
                if not timedelta(minutes=-5)<=now-dt<=timedelta(hours=48):
                    continue
            except ValueError:
                continue
            result[article.url]=dict(title=article.title,source_name=BBC if key=="bbc-zh" else name,
                url=article.url,feed=key,region=region,lang=lang,description=article.summary or "",
                date=dt.astimezone(LOCAL).isoformat(),author=article.author or "")
        return list(result.values()), "成功" if result else "无近期有效报道"
    except requests.HTTPError as e:
        return [], "HTTP "+str(e.response.status_code)
    except (ValueError,requests.RequestException,TypeError,AttributeError) as e:
        return [],type(e).__name__


def store(now, groups, names, folder, errors):
    db=LocalStorageBackend(str(STATE/folder))
    day=now.date().isoformat()
    clock=now.strftime("%H:%M")
    items={k:[RSSItem(title=t["title"],feed_id=k,feed_name=names[k],url=t["url"],
                       published_at=t.get("date",""),summary=t.get("description",""),
                       author=t.get("author",""),crawl_time=clock) for t in entries]
           for k,entries in groups.items() if entries}
    try:
        if not db.save_rss_data(RSSData(day,clock,items,names,errors)):
            raise OSError("RSS write failed")
        data=db.get_rss_data(day)
        stored={(k,i.url):i for k,lst in data.items.items() for i in lst} if data else {}
        for key,entries in groups.items():
            for t in entries:
                item=stored.get((key,t["url"]))
                if not item:
                    raise OSError("RSS readback failed")
                t.setdefault("is_new",item.first_time==clock)
                t.setdefault("observed",day+" "+item.last_time)
                t.setdefault("count",item.count)
        return len(stored)
    finally:
        db.cleanup()


def gather(now, cfg, featured, notes, fetch=download):
    if now.tzinfo is None:
        now=now.replace(tzinfo=LOCAL)
    names={"bbc":BBC,"zaobao":SG}
    groups={k:[i for i in featured if i["source_name"]==name] for k,name in names.items()}
    errors={k:"缓存或无数据" for k,items in groups.items() if not items or items[0].get("cached")}
    for k in errors:
        groups[k]=[]
    keys=[k for k in cfg.get("feeds",[]) if k in FEEDS]
    with ThreadPoolExecutor(4) as pool:
        for k,(rows,status) in zip(keys,pool.map(lambda k:pull(k,now,fetch),keys)):
            names[k]=FEEDS[k][0]
            groups[k]=rows
            if not rows:
                errors[k]=status
            featured.extend(rows)
    store(now,groups,names,"media",list(errors))
    path=STATE/"health.json"
    health=read(path,{})
    for k,name in names.items():
        rec=health.setdefault(k,dict(attempts=0,ok=0,last="—"))
        region,lang=metadata(k)
        rec.update(name=name,region=region,lang=lang,attempts=rec["attempts"]+1,
                   status=errors.get(k,"成功"),count=len(groups[k]))
        if k not in errors:
            rec.update(ok=rec["ok"]+1,last=now.strftime("%m-%d %H:%M"))
    save(path,health)
    return {k:health[k] for k in names}
