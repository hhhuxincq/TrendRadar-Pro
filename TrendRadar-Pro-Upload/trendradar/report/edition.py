"""Daily editorial tiers and delivery. Keep the legacy brief as an opt-out."""
import json
import re
import sqlite3
from collections import Counter
from datetime import timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .brief import (RULES, WORLD, OTHER, POLICY, TECH, MARKETS, SOCIETY, IMPACT, NOISE,
                    PUBLIC_RISK, _normalize, _pairs, _similar, _merge_sources)
from .international import BBC, SG

STATE = Path("logs/edition")
SPORT = "足球与体育"
SPORTS = re.compile("足球|欧冠|世界杯|英超|西甲|意甲|中超|足协|国足|球员|俱乐部|NBA|奥运|乒乓|网球|篮球|体育|冠军|联赛", re.I)
GLOBAL = re.compile("东京|伦敦|巴黎|首尔|纽约|美股|港股|安华|越南|国会|外长|联合国|东盟|涉台|外交部|国际刑事|美国|美军|美方|美参议院|美联储|欧洲|日本|韩国|俄军|战争|乌克兰|俄罗斯|伊朗|中东|以色列|新加坡|菲律宾|马来西亚|欧盟|北约|加沙|特朗普|普京|台湾|英国|泰国|印度|澳大利亚|越南|缅甸|非洲|巴西|德国|法国|朝鲜|停火|空袭|防卫开支")
SIGNAL = re.compile("安全|反垄断|监管|国防|出口管制|冲突|炮火|袭击|军方|财政|贸易|外交|防卫|战事|重伤|死亡|起诉|解散国会|弹劾|大选|选举|峰会|选址|内阁|救援|判刑|汇率|失业|经济增速|经济增长|工业产值|降息|违约|卫星|火箭|人工智能|大模型|芯片|医保|养老金|新政|管制|议会|LPR|通胀|重大|决议|原油|危机|降准|感染|疫情|台风|暴雨|洪水|紧急|利率|撤军|决赛|晋级|夺冠")
PLATFORMS = {"知乎","百度热搜","腾讯新闻","掘金","牛客网","微博","今日头条"}
LOW = re.compile("试酿|玩具|感受如何|早报】|晚报】|营销|买一送|抢先看|吃瓜|值得买吗|端推 |优惠|元起|首销|自述|概念股|股价一度|饭圈|投资避雷针|流量密码|你觉得|你认为|每周盘点")
TOPICS = {WORLD:"国际局势与后续进展",POLICY:"政策适用范围及落地时间",TECH:"技术应用及行业影响",MARKETS:"市场风险及资金成本",SOCIETY:"公共安全与民生影响",SPORT:"赛程和竞技表现",OTHER:"事件后续进展"}


def load(path="config/edition.yaml"):
    file = Path(path)
    if not file.exists():
        return {}
    return yaml.safe_load(file.read_text(encoding="utf8")) or {}


def read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return default


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding="utf8")
    temp.replace(path)


def safe(url):
    try:
        parts = urlsplit(url or "")
        if parts.scheme in ("http","https") and parts.hostname and not parts.username:
            return url
    except ValueError:
        pass
    return ""


def history(day):
    """True last two recorded positions, rather than the distinct-rank list."""
    p = Path("output/news") / (day + ".db")
    changes = {}
    if p.is_file():
        db = sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            for title, source, previous, current in db.execute("""
              WITH ranks AS (
                SELECT news_item_id,rank,ROW_NUMBER() OVER (
                  PARTITION BY news_item_id ORDER BY crawl_time DESC,id DESC) AS pos
                FROM rank_history)
              SELECT n.title,p.name,b.rank,a.rank FROM news_items n
              JOIN platforms p ON n.platform_id=p.id
              JOIN ranks a ON n.id=a.news_item_id AND a.pos=1
              JOIN ranks b ON n.id=b.news_item_id AND b.pos=2"""):
                changes[source,title] = (previous,current)
        finally:
            db.close()
    return changes


def extract(item, section):
    """An attributed headline extract. Never reconstruct missing reporting."""
    text = re.sub(r"\s+"," ",item.get("description") or "").strip()
    if not re.search("[一-龥]",text) or len(text)<26:
        text = item["title"]
    text = re.sub(r"^【[^】]{1,8}】","",text).strip()
    lead = item["source_name"][:10] + "报道，"
    if item['source_name'] in PLATFORMS:
        lead = item['source_name'] + "话题，"
    if item.get("kind") == "bili":
        lead = "据投稿简介，" if text != item["title"] else "据投稿标题，"
    if not re.search("[一-龥]",text):
        return "英文原文，未生成中文摘要。"
    result = lead + text.strip()
    if not result.endswith(("。","！","？","!","?")):
        result += "。"
    if len(result)>60:
        cut = max(result.rfind(p,30,60) for p in "。！？；")
        result = result[:cut+1] if cut>0 else re.sub(r"[0-9.]+$","",result[:59])+"…"
    if len(result)<30:
        focus = next((detail for pattern,detail in [
            ("出口|关税|管制","适用范围及对供应链的影响"),
            ("利率|央行|养老金","政策覆盖人群与生效时间"),
            ("调查|宣判|警方","调查结论和官方通报"),
            ("防卫|军事|战争","各方回应及地区安全影响"),
            ("体育|足球|比赛","赛程和参赛人员变化"),
        ] if re.search(pattern,text)),TOPICS.get(section,"相关主题的后续更新"))
        result += "关注"+focus+"。"
    if len(result)<30:
        result += "具体情况见原文。"
    return result[:60]


def provenance(t):
    if re.search(r"转载|转自|据新华社|据央视", t["title"]):
        return "转载线索"
    if t.get("channel") or t.get("feed"):
        return "媒体原站"
    if t["source_name"] in PLATFORMS:
        return "平台转发或话题"
    return "原发待核"


def score(row,group,latest):
    t = row["item"]
    title = t["title"]
    rank = t.get("position") or (t.get("ranks") or [0])[0]
    rise = 0
    if t.get("movement"):
        old,rank = t["movement"]
        rise = max(0,old-rank) if latest==t.get("last_time") else 0
    other = {m["item"]["source_name"] for m in group}
    publishers = {m["item"]["source_name"] for m in group if m["item"]["origin"] in ("媒体原站","原发待核")}
    titles = {m["key"] for m in group}
    impact = len(set(IMPACT.findall(title))|set(SIGNAL.findall(title)))
    danger = PUBLIC_RISK.search(title)
    facts = {
        "公共影响":min(40,impact*13 + (12 if danger else 0)),
        "榜位":round(16/(1+(rank-1)/8)) if rank else 0,
        "升温":min(10,rise*2),
        "多平台":min(12,6*(len(other)-1)),
        "不同媒体线索":max(0,min(12,6*(min(len(publishers),len(titles))-1))),
        "持续":min(8,max(0,t.get("count",1)-1)*2),
        "时效":0 if t.get("cached") else (10 if t.get("is_new") else 6 if t.get("feed") or t.get("channel") or t.get("last_time")==latest else 0),
        "跟踪价值":10 if SIGNAL.search(title) or danger else 0,
    }
    if re.search(r"传闻|网传|[？?]|传言|据说|爆料|是否|社论",title):
        facts["不确定性"] = -10
    if t.get("lang")=="en":
        facts["英文国际议题"]=20 if re.search(r"war\b|Ukraine|strike|missile|tariff|election|ceasefire|sanction|inflation|regulation",title,re.I) else 0
    if t["source_name"] in {"掘金","牛客网"}:
        facts["社区投稿"]=-13
    if re.search("人大常委会|发改委|就业|卫星系统|财政政策|起诉|战备|空袭|人道危机|死伤|伤亡|军方",title):
        facts["政策或公共影响"]=15
    if not impact and t["source_name"] in PLATFORMS:
        facts["仅有热度"] = -10
    if re.search(r"手机|显卡|游戏|新品|平板|笔记本|电脑|耳机|上架|推送更新|续航|App|硬件|键盘|显示器",title,re.I) and not danger and not SIGNAL.search(title):
        facts["产品资讯"] = -18
    row.update(score=sum(facts.values()), factors=facts, rise=rise, impact=impact)
    return row["score"]


def classify(t):
    title=t["title"]
    if t.get("lang")=="en" or re.search("美參院|美國|德國|以色列|韓國|歐盟|烏克蘭|俄羅斯|英國|聯合國",title):
        return WORLD
    if SPORTS.search(title):
        return SPORT
    if re.search("东京|首尔|纽约|美国|伊朗|安华|新加坡|伦敦|特朗普|日本|以色列|俄军|东盟|越南",title) or t.get("channel") in ("早报东南亚","早报国际") or GLOBAL.search(title):
        return WORLD
    section=next((s for s,r in RULES if r.search(title)),OTHER)
    return section


def build(data,now,first,cfg):
    items=[dict(t) for stat in data["stats"] for t in stat["titles"]]
    if first:
        for t in items:
            t["is_new"]=True
    day=now.date().isoformat()
    movements=history(day)
    _merge_sources(items,data.get("international",[]))
    rows,groups=[],[]
    urls={}
    latest=max((t.get("last_time","") for t in items),default="")
    for t in items:
        name,title=t["source_name"],t["title"]
        t["url"]=safe(t.get("url") or t.get("mobileUrl") or t.get("mobile_url"))
        t["movement"]=movements.get((name,title))
        t["origin"]=provenance(t)
        t.setdefault("lang","zh")
        t.setdefault("region","新加坡及东南亚" if name==SG else "欧美" if name==BBC else "中国大陆")
        clock=t.get("last_time","").replace("-",":")
        t.setdefault("observed",day+" "+clock if clock else now.strftime("%Y-%m-%d %H:%M"))
        key=_normalize(title).replace("人工智能","ai").replace("晶片","芯片")
        key=re.sub("史上最强|重磅|最新消息|正式通过","",key)
        # Keep the headline verbatim, normalize only the matching key.
        key=re.sub(r"(?:对中国)?意味着什[么麼]|对中国意味着甚么","",key)
        row=dict(item=t,key=key,pairs=_pairs(key),section=classify(t),tier="C")
        rows.append(row)
        link=t["url"].split("#")[0]
        g=urls.get(link)
        if g is None:
            g=next((g for g in groups if _similar(row,g[0])),None)
        if g is None:
            g=[]
            groups.append(g)
        g.append(row)
        if link:
            urls[link]=g
    pool=[]
    for event,g in enumerate(groups):
        choices=[]
        for r in g:
            t=r["item"]
            r.update(event=event,related=[x["item"] for x in g if x is not r])
            score(r,g,latest)
            if re.search("官宣|预售|首发价|上架|试玩|首搭|限时抢|营销",t["title"]) and not re.search("召回|伤亡|死亡|警方通报",t["title"]):
                continue
            if (len(r["key"])<6 or not t["url"]
                or ((NOISE.search(t["title"]) or LOW.search(t["title"])) and not PUBLIC_RISK.search(t["title"]))):
                continue
            if r["score"]>=19 and r["section"]!=OTHER:
                choices.append(r)
        if choices:
            pool.append(max(choices,key=lambda r:r["score"]+5*bool(r["item"].get("channel"))))
    def take(tier,limit):
        used=Counter()
        chosen=[]
        def qualified(r):
            t=r["item"]
            if tier=="B":
                return True
            opinion=re.search(r"\||网友质疑|网民质疑|作秀|崩了|同日密集发布|非常非常|概念炒作|据说|梗图|游客抓|新华社评|社论|评论员|热议|引热议|环球市场|涉及哪些",t["title"])
            if t["source_name"]==SG and re.match(r"^[一-龥]{2,3}：",t["title"]) and not SIGNAL.search(t["title"][4:]):
                opinion=True
            if re.match(r"^[一-龥]{2,3}：",t["title"]) and t["source_name"]==SG and not re.match("日媒|美媒|英媒|法新社|特稿|快讯",t["title"]):
                opinion=True
            platform_only=t["source_name"] in ("百度热搜","微博","知乎","掘金","牛客网") and not r["related"]
            return (r["impact"] and r["score"]>=32 and t.get("lang")!="en" and not opinion
                    and not platform_only and bool(re.search("[一-龥]",t["title"])))
        candidates=[r for r in pool if r["tier"]=="C" and qualified(r)]
        for pos in range(limit):
            if not candidates:
                break
            balance=sum(r["section"]==WORLD for r in chosen)<(pos+1)*.4
            def priority(r):
                t=r["item"]
                repeat=max([len(r["pairs"] & c["pairs"]) for c in chosen] or [0])
                return (r["score"] - used[t["source_name"]]*8 - used[r["section"]]*4
                        + 18*((r["section"]==WORLD)==balance)
                        - (18 if tier=="A" and used[WORLD]>=limit*.5 and r["section"]==WORLD else 0)
                        + (9 if t.get("channel") and not used[t["channel"]] else 0)
                        - 5*max(0,repeat-2))
            r=max(candidates,key=priority)
            candidates.remove(r)
            t=r["item"]
            focus=next((text for pattern,text in [
                ("出口|管制|关税","管制范围与供应链影响"),
                ("国防|防卫|军事","军费变化与地区安全"),
                ("调查|宣判|开庭|执法","案件进展与正式通报"),
                ("内阁|大选|议会","政局变化与政策走向"),
                ("安全|漏洞|泄露","风险范围和修复措施"),
                ("养老金|医保","保障范围和实施时间"),
                ("模型|芯片|人工智能","技术能力与使用限制"),
                ("房价|市场|利率","价格变化及其持续性"),
                ("战争|袭击|炮火|冲突","局势变化及平民安全"),
            ] if re.search(pattern,t["title"])),TOPICS[r["section"]])
            r.update(tier=tier,order=pos,summary=extract(t,r["section"]),
                     reason=focus+("，较上次上升%d位"%r["rise"] if r["rise"] else ""))
            used[t["source_name"]]+=1
            used[r["section"]]+=1
            used[t.get("channel")]+=1
            if t.get("lang")=="en":
                r["summary"]=t.get("description","")[:180] or "英文原文"
            chosen.append(r)
    take("A",min(20,max(1,cfg.get("daily_limit",16))))
    take("B",min(40,max(1,cfg.get("watch_limit",32))))
    for row in rows:
        del row["pairs"]
    return sorted(rows,key=lambda r:(r["tier"],r.get("order",0),-r["score"]))


def dispatch(analyzer,rows,videos,now,cfg):
    """Only the short edition can reach a configured notification channel."""
    today=now.date().isoformat()
    path=STATE/"deliveries.json"
    log=read(path,{})
    recent=(now.date()-timedelta(days=2)).isoformat()
    blocked={k for day,keys in log.items() for k in keys if day>=recent or k.startswith("bili:")}
    batch=[]
    keys=set()
    for row in [r for r in rows if r["tier"]=="A"][:20]+videos[:10]:
        t=row["item"]
        marks={id for m in [t,*row.get("related",[])] for id in
               ("bili:"+m["uid_key"] if m.get("uid_key") else None,m.get("url"),_normalize(m["title"])) if id}
        if marks & (blocked|keys):
            continue
        keys.update(marks)
        title=t["title"]
        summary=row["summary"]
        line=summary if title in summary else title+" ｜ "+summary
        if row["reason"] not in line:
            line+="　关注"+row["reason"]
        batch.append(dict(title=line,
                          source_name=t["source_name"],url=t["url"],mobile_url="",
                          ranks=[],count=1,time_display="",rank_threshold=3,is_new=False,
                          section=row["section"]))
    if not batch or today in log:
        return
    short="".join(f'<h3>{escape(t["section"])} · {escape(t["source_name"])}</h3><a href="{escape(t["url"])}">{escape(t["title"])}</a>' for t in batch)
    outfile=STATE/(today+"-push.html")
    outfile.parent.mkdir(parents=True,exist_ok=True)
    outfile.write_text('<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                       '<main style="max-width:760px;margin:24px auto;font:17px/1.65 Noto Sans SC,Microsoft YaHei,sans-serif">'
                       '<h2>每日精选 · '+today+'</h2>'+short+'</main>',encoding="utf8")
    if not (cfg.get("daily_push",True) and analyzer.ctx.config.get("ENABLE_NOTIFICATION")
            and analyzer._has_notification_configured() and now.strftime("%H:%M")>=str(cfg.get("after","09:00"))):
        return
    window=analyzer.ctx.config["PUSH_WINDOW"]
    if window["ENABLED"] and not analyzer.ctx.create_push_manager().is_in_time_range(window["TIME_RANGE"]["START"],window["TIME_RANGE"]["END"]):
        return
    stats=[]
    for section in dict.fromkeys(t["section"] for t in batch):
        titles=[t for t in batch if t["section"]==section]
        stats.append(dict(word=section,count=len(titles),titles=titles,percentage=100*len(titles)/len(batch)))
    payload=dict(stats=stats,new_titles=[],total_new_count=0,failed_ids=[])
    success=analyzer.ctx.create_notification_dispatcher().dispatch_all(
        report_data=payload,report_type="每日精选",mode="daily",html_file_path=str(outfile),
        proxy_url=analyzer.proxy_url,update_info=None)
    if success and any(success.values()):
        log[today]=sorted(keys)
        save(path,log)
