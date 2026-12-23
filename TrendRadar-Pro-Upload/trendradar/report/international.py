"""Public editorial lists for the local brief. No changes to the hot-list database."""
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urljoin

import requests

BBC = "BBC 中文"
SG = "联合早报"
PAGES = {BBC: "https://www.bbc.com/zhongwen/simp", SG: "https://www.zaobao.com/"}
# Slots are ceilings. No valid story means no reserved slot.
SLOTS = {"BBC 热读": 3, "早报单日热门": 2, "早报国际": 2, "早报东南亚": 1}
LOCAL = timezone(timedelta(hours=8))


def _story(source, channel, position, title, href, date):
    title = " ".join(unescape(title).split())
    url = urljoin(PAGES[source], href)
    pattern = (r"https://www\.bbc\.com/zhongwen/articles/[a-z0-9]+/simp"
               if source == BBC else r"https://www\.zaobao\.com/(?:news|finance)/[\w-]+/story\d{8}-\d+")
    if not title or not re.fullmatch(pattern, url) or not 1 <= position <= 10:
        return None
    return dict(source_name=source, channel=channel, position=position,
                title=title, url=url, date=date, count=1)


def parse_bbc(page):
    """Only the ranked mostRead block, never generic links or recommendations."""
    for match in re.finditer(r'"mostRead"\s*:\s*(?=\{)', page):
        block, _ = json.JSONDecoder().raw_decode(page, match.end())
        for entry in block.get("items", [])[:10]:
            date = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
            yield _story(BBC, "BBC 热读", int(entry["rank"]), entry["title"],
                         entry["href"], date.astimezone(LOCAL).isoformat())


def parse_sg(page):
    popular = re.search(r'<zb-trending\b[^>]*\sdata="([^"]+)"', page)
    if popular:
        daily = json.loads(unescape(popular[1])).get("daily", [])
        for rank, entry in enumerate(daily[:10], 1):
            yield _story(SG, "早报单日热门", rank, entry["title"], entry["url"], entry["publicationDate"])
    # These sections are in editorial order, not a readership ranking.
    channels = {"global": "早报国际", "sea": "早报东南亚"}
    seen = {key: set() for key in channels}
    for tag in re.findall(r'<a\b[^>]*>', page):
        link = re.search(r'href="(/news/(?:world|sea)/story(\d{8})-\d+)\?ref=home-(global|sea)-news"', tag)
        title = re.search(r'\btitle="([^"]+)"', tag)
        if not link or not title:
            continue
        href, day, key = link.groups()
        if href in seen[key] or len(seen[key]) >= 6:
            continue
        seen[key].add(href)
        yield _story(SG, channels[key], len(seen[key]), title[1], href,
                     datetime.strptime(day, "%Y%m%d").date().isoformat())


def _fetch(source):
    # Use the Windows system curl and its TLS trust store for the BBC page.
    if source == BBC and os.name == "nt":
        curl = Path(os.environ["SystemRoot"], "System32", "curl.exe")
        try:
            result = subprocess.run(
                [str(curl), "-q", "-fsS", "--connect-timeout", "6", "--max-time", "16", PAGES[source]],
                capture_output=True, timeout=19, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return result.stdout.decode("utf8")
        except (OSError, subprocess.SubprocessError):
            # One bounded fallback with the normal requests environment and TLS validation.
            pass
    with requests.Session() as session:
        if source == SG:
            session.trust_env = False
        response = session.get(PAGES[source], timeout=(5, 10))
        response.raise_for_status()
        return response.content.decode("utf8")


def _recent(story, now):
    # Edition dates in regional URLs only have day precision.
    value = story["date"]
    published = datetime.fromisoformat(value)
    if len(value) == 10:
        return 0 <= (now.date() - published.date()).days <= 2
    if published.tzinfo is None:
        published = published.replace(tzinfo=LOCAL)
    return timedelta(minutes=-10) <= now - published <= timedelta(hours=72)


def collect(now, cache_dir=Path("logs"), fetch=_fetch):
    """Keep a six-hour fallback per outlet. Never label a cached list as fresh."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=LOCAL)
    items, notes = [], []
    for source, parser, name in [(BBC, parse_bbc, "bbc"), (SG, parse_sg, "zaobao")]:
        path = cache_dir / f"brief-{name}.json"
        try:
            previous = json.loads(path.read_text(encoding="utf8"))
            age = now.timestamp() - previous["at"]
            seen = previous["seen"] if previous["day"] == now.date().isoformat() else {}
            cached = previous["stories"] if 0 <= age <= 6 * 3600 else []
        except (OSError, ValueError, KeyError, TypeError):
            cached, seen = [], {}
        try:
            stories = [s for s in parser(fetch(source)) if s and _recent(s, now)]
            if not stories:
                raise ValueError("no current articles")
        except (requests.RequestException, subprocess.SubprocessError, OSError,
                KeyError, ValueError, TypeError, AttributeError, OverflowError) as error:
            print(f"[海外] {source} 未更新 ({type(error).__name__})")
            stories = [s for s in cached if _recent(s, now)]
            for s in stories:
                s["is_new"] = False
                s["cached"] = True
            when = datetime.fromtimestamp(previous["at"], LOCAL) if stories else None
            notes.append(f"{source} 暂未更新" + (f"，使用 {when:%m-%d %H:%M} 的榜单" if when else ""))
        else:
            for s in stories:
                s["is_new"] = s["url"] not in seen
                seen[s["url"]] = True
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(at=now.timestamp(), day=now.date().isoformat(),
                                               stories=stories, seen=seen), ensure_ascii=False), encoding="utf8")
                tmp.replace(path)
            except OSError:
                notes.append(f"{source} 本地缓存写入失败")
            if source == SG:
                for label in list(SLOTS)[1:]:
                    if not any(item["channel"] == label for item in stories):
                        notes.append(f"{label} 暂无近期条目")
            print(f"[海外] {source} 获取 {len(stories)} 条")
        items.extend(stories)
    return items, notes
