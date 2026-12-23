"""One daily report shared by incremental, daily and current modes."""
import json
from collections import Counter
from pathlib import Path

from . import edition, media, bilibili
from .edition import STATE, WORLD, read, save

PAGE = "精选简报.html"
BILI = "B站简报.html"


def render(payload):
    template = Path(__file__).with_name("edition.html").read_text(encoding="utf8")
    blob = json.dumps(payload,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return template.replace("__DATA__",blob)


def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".html.tmp")
    tmp.write_text(text,encoding="utf8")
    tmp.replace(path)


def publish(rows,videos,now,health,notes,cfg):
    root=Path("output")
    day=now.strftime("%Y-%m-%d")
    folder=root/day/"html"
    region=Counter(r["item"]["region"] for r in rows)
    cov="来源地区（按条目）　"+" · ".join(f"{k} {region[k]} 条 / {region[k]/max(1,len(rows)):.0%}" for k in media.REGIONS)
    flags=cfg.get("bili",{})
    status=("关注已关闭" if not flags.get("follow") else "未配置关注 UID" if not flags.get("uids") else "按 UID 追踪")
    if not flags.get("hot"):
        status+=" · 热点已关闭"
    if not flags.get("personal"):
        status+=" · 推荐已关闭"
    elif not any(r["summary"].startswith("本地 AI") for r in videos):
        status+=" · 规则推荐"
    else:
        status+=" · 本地 AI"
    base=dict(time=now.strftime("%Y-%m-%d %H:%M"),world=WORLD,health=health,coverage=cov,
              notes=notes,biliStatus=status,biliURL=BILI)
    daily=dict(base,only=False,rows=rows+videos,title="每日简报")
    standalone=dict(base,only=True,rows=videos,title="B站订阅",health={},coverage="",
                    notes=[s for s in notes if "B站" in s or "AI" in s])
    for filename,payload in [(BILI,standalone),(PAGE,daily)]:
        previous=[]
        for path in sorted(root.glob("????-??-??/html"),reverse=True):
            if path.parent.name==day:
                continue
            archive=path/filename
            if filename==PAGE and not archive.exists():
                archive=path/"当日汇总.html"
            if archive.exists():
                previous.append((path.parent.name,archive.relative_to(root).as_posix()))
        for dest,prefix in [(folder/filename,"../../"),(root/filename,"")]:
            days=[(day,"")]+[(d,prefix+url) for d,url in previous]
            out=render(dict(payload,days=days))
            write(dest,out)
        if filename==PAGE:
            write(root/"index.html",out)
            write(Path("index.html"),render(dict(payload,days=[(day,"")]+[(d,"output/"+url) for d,url in previous],biliURL="output/"+BILI)))
    selected=[r for r in rows if r["tier"]=="A"]
    counts=dict(total=len(rows),events=len({r["event"] for r in rows}),tiers=dict(Counter(r["tier"] for r in rows)),
                world=sum(r["section"]==WORLD for r in selected),bili=len(videos),
                recommended=sum(bool(r.get("recommended")) for r in videos),
                selected=[dict(title=r['item']['title'],source=r["item"]["source_name"],score=r["score"],
                               section=r["section"],summary=r["summary"]) for r in selected])
    save(STATE/(day+"-counts.json"),counts)
    print(f"[分级] {len(rows)} 条 · 精选 {len(selected)} · 国际 {counts['world']} · B站 {len(videos)}")
    return str(root/"index.html")


def run(analyzer,data,now,first,cfg):
    notes=data["notes"]
    health={}
    videos,picks=[],[]
    if cfg.get("media"):
        try:
            health=media.gather(now,cfg,data["international"],notes)
        except (OSError,ValueError,TypeError,KeyError,edition.sqlite3.Error) as exc:
            notes.append(f"国际订阅未完整更新（{type(exc).__name__}）")
    if cfg.get("bili"):
        try:
            videos,picks=bilibili.collect_bili(now,cfg["bili"],notes)
        except (OSError,ValueError,TypeError,KeyError,edition.sqlite3.Error) as exc:
            notes.append(f"B站未完整更新（{type(exc).__name__}）")
    # Preserve all observations for the day, even when a board rotates or fails.
    today=STATE/(now.strftime("%Y-%m-%d")+"-archive.json")
    archive=read(today,{"news":{},"bili":{}})
    for entry in archive["news"].values():
        entry.update(is_new=False,cached=True)
    for entry in data["international"]:
        archive["news"][entry["url"]]=entry
    for row in archive["bili"].values():
        row["item"].update(is_new=False,cached=True)
        row.pop("recommended",None)
    for row in videos:
        archive["bili"][row["item"]["uid_key"]]=row
    save(today,archive)
    if cfg.get("media"):
        data["international"]=[t for t in archive["news"].values()
                               if not t.get("feed") or t["feed"] in cfg.get("feeds",[])]
    flags=cfg.get("bili",{})
    videos=[r for r in archive["bili"].values()
            if (flags.get("follow") and r["item"].get("uid") in {str(u) for u in flags.get("uids",[])})
            or (flags.get("hot") and not r["item"].get("uid"))]
    if health:
        missed=sum(not h["count"] for h in health.values())
        if missed:
            notes.append(f"本轮有 {missed} 个海外入口未更新，保留当天已采内容。详见页尾来源状态。")
    rows=edition.build(data,now,first,cfg)
    path=publish(rows,videos,now,health,notes,cfg)
    edition.dispatch(analyzer,rows,picks,now,cfg)
    return path


def open_page(cfg,now,opener,uri):
    record=STATE/"opened.json"
    day=now.date().isoformat()
    if cfg.get("open_once") and read(record,None)==day:
        return
    if opener(uri) and cfg.get("open_once"):
        save(record,day)
