"""Local, title-based selection for the unfiltered daily web report only."""
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template

from .international import BBC, SG, SLOTS

LIMIT = 10
SECTIONS = ("国内政策", "国际与海外焦点", "财经市场", "科技与 AI", "社会民生")
OTHER = "其他动态"
POLICY, WORLD, MARKETS, TECH, SOCIETY = SECTIONS

# The first matching subject wins. Specific signals precede general place names.
RULES = [
    (SOCIETY, r"被罚|食安|病猪|食品安全|外卖|猪肉|疫苗|疾病|癌症|流感|疫情|医疗|医院|医保|高考|考研|教育部|学校|暴雪|大雪|雨雪|降雪|洪水|地震|台风|洪灾|高温|火灾|事故|遇难|伤亡|失联|诈骗|被拘|刑拘|强奸|警方|民警|辟谣|谣言|不实|宣判|无罪|杀害|高铁|火车票|停运|停课|航班|人身安全|隐私违规|汞超标"),
    (MARKETS, r"美联储|央行|加息|降息|基点|金融|货币|证券|沪指|沪深|沪市|股市|美股|港股|A股|纳指|标普|道指|指数|基金(?!会)|比特币|以太坊|加密|稳定币|黄金|原油|油价|期货|期指|利率|汇率|债券|还债|银行|养老金|人民币|财报|业绩|净利|市盈率|退市|上市公司|IPO(?![a-z])|收购|市值|股价|融资|交易所|分红|股息|LPR"),
    (WORLD, r"美国?国务院|美商务部长|涉台|两岸|台海|国民党"),
    (POLICY, r"国务院|统计局|发改委|工信部|财政部|商务部(?!长)|公安部|人社部|交通运输部|市场监管|中央经济|政治局|中国官方|中国经济|国内生产总值|失业率|就业率|农民增收|房地产|楼市|限购|房价|封关|自贸|免签|碳排放|税务|税收|国标|国家标准|部门[:：]|九部门|出台|发布新规|改革方案|经济工作会议|乡村振兴|公共预算|社会保障"),
    (WORLD, r"联合国|北约|欧盟|东盟|外交部|国防部|外长|总统|总理|首相|国务卿|国会|外交|峰会|会晤|反倾销|出口管制|关税|制裁|禁令|安保|涉台|涉军|两岸|台海|涉海|海上合作|冲突|空袭|停火|战场|军事|战争|导弹|武装|谈判|弹劾|大选|美国务院|美商务部长|美海军|特朗普|普京|泽连斯基|乌克兰|俄罗斯|以色列|伊朗|中东|加沙|朝鲜|菲律宾|斯里兰卡|委内瑞拉"),
    (TECH, r"人工智能|智能体|大模型|AI(?![a-z])|OpenAI|GPT|DeepSeek|Gemini|Anthropic|Claude|Grok|Mistral|机器人|半导体|显卡|芯片|晶片|光刻|算力|数据中心|GPU|英伟达|量子|科研|科学家|太空|探测器|航天|火箭|卫星|卫通|通信|网络攻击|漏洞|安全证书|微信|苹果(?!糖|汁|树)|手机|操作系统|安卓|iPhone|华为|小米|微软|谷歌|Meta|自动驾驶|智驾|新能源|电池"),
    (WORLD, r"美国|日本|韩国|印度|欧洲|英国|法国|德国|加拿大|巴西|东南亚|非洲|巴基斯坦|台湾"),
    (POLICY, r"中国政府|政策|全国|地方政府|人大常委|中共中央|省政府|市政府|立法|法规|养老|民生|行业标准|补贴"),
    (SOCIETY, r"法院|判决|被控|被困|交通|高速|货车|列车|出行|安全|气象|预警|灾区|受灾|举报|儿童|学生|学校|劳动|职工|薪资|涨薪|辞退|消费者|维权|被罚|捐款|违法|公安|监管|机场"),
]
RULES = [(key, re.compile(pattern, re.I)) for key, pattern in RULES]
IMPACT = re.compile(
    r"新规|政策|国务院|统计局|印发|实施|生效|征收|通过|禁令|标准体系|免签|封关|失业率|"
    r"弹劾|否决|会晤|停火|空袭|制裁|战争|联合国|央行|加息|降息|降准|违约|破产|"
    r"财报|涨超|跌超|突破|发布|上线|开源|首个|攻破|泄露|漏洞|预警|地震|停运|"
    r"疫苗|伤亡|遇难|失联|通报|督办|宣判|判决|罚款|罚没|被罚|刑拘|起诉|调查|召回"
)
NOISE = re.compile(
    r"首映礼|游戏|高清重制|显卡在.{1,6}发布|端推 [0-9]|刷新配色|投资避雷针|机模|头戴式耳机|上架|预售|官宣|续航挑战|版本更新|发售价|骁龙|逆天改命|特惠|抢购|大片|八卦|绯闻|官宣恋情|饭圈|明星|影星|男星|女星|演唱会|大片预告|春晚|综艺|"
    r"网红|粉丝|特卖|种草|这行字|礼物|早报评|日报评|台学者|自曝|优惠券|到手价|首发价|(?<!火车票今天)开售|限时抢|带货|超值|"
    r"面经|校招|求职|实习|面试|投递|offer|求建议|入门|实战|手搓|教程|手把手|"
    r"从零|万字|我用|我的|到底有多|一次讲清|难以置信|震惊|最害怕的事|"
    r"^(社论|评论|马上评|经纬度|言短意长|如何评价|如何看待|怎么看|你怎么看|为什么|【早报】|IT早报)", re.I
)
PUBLIC_RISK = re.compile(r"重大事故|死亡|遇难|伤亡|预警|紧急召回|警方通报|公共安全|刑拘|宣判")
NEWSROOMS = {BBC, "澎湃新闻", "联合早报", "腾讯新闻", "财联社热门", "IT之家", "36氪 人气榜"}


def _normalize(text):
    value = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\W_]+", "", value)


def _pairs(text):
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _similar(left, right):
    """Conservative headline overlap. No merging or removal in the full list."""
    a, b = left["key"], right["key"]
    if a == b:
        return True
    if min(len(a), len(b)) < 6:
        return False
    if a in b or b in a:
        return True
    x, y = left["pairs"], right["pairs"]
    overlap = len(x & y)
    # Strong shared phrases catch rewritten leads.
    if overlap >= 10 and any(a[i:i + 11] in b for i in range(len(a) - 10)):
        return True
    # A shared figure alone (e.g. the year) must not merge unrelated stories.
    figures = set(re.findall(r"\d+\.\d+%|\d+个基点", left["item"]["title"]))
    if overlap >= 4 and any(f in right["item"]["title"] for f in figures):
        return True
    return overlap >= 6 and (2 * overlap >= .58 * (len(x) + len(y))
                             or overlap >= .76 * min(len(x), len(y)))


def _score(row, latest):
    item = row["item"]
    title, source = item["title"], item["source_name"]
    # Position in an editorial section affects priority but is not a popularity rank.
    rank = item.get("position") or min(item.get("ranks") or [99])
    score = 25 / (1 + (max(1, rank) - 1) / 9)
    score += 18 if source in NEWSROOMS else 0
    score += 14 if item.get("is_new") and not item.get("channel") else 0
    if item.get("channel"):
        score += 10 if not item.get("cached") else 0
        if re.search(r"管制|防卫|暴力冲突|内阁|辞职|炮火|乌克兰|峰会|财政|规避|战争|解散国会", title):
            score += 20
    score += 8 if latest and item.get("last_time") == latest and not item.get("channel") else 0
    score += min(6, 2 * (item.get("count", 1) - 1))
    score += min(24, 12 * len(set(IMPACT.findall(title))))
    score += min(24, 12 * (len(row["sources"]) - 1))
    if re.search(r"[?？]|怎么看|如何看|曝光|或将|传闻|爆料|网传|据传", title):
        score -= 12
    if source == "IT之家" and not re.search(
            r"大模型|人工智能|芯片|数据中心|卫星|火箭|漏洞|泄露|网络攻击|违法|监管|量子|开源|科研|召回", title):
        score -= 16
    if source in {"掘金", "牛客网"}:
        score -= 18
    return score


def _merge_sources(items, international):
    """Keep original platform history when the paper also features that article."""
    indexed = {(t["source_name"], _normalize(t["title"])): t for t in items}
    urls = {t.get("url") for t in items if t.get("url")}
    for feature in international:
        key = (feature["source_name"], _normalize(feature["title"]))
        existing = indexed.get(key)
        if existing is not None:
            if "channel" not in existing:
                existing.update({k: v for k, v in feature.items() if k not in
                                 {"is_new", "count", "title"}})
        elif feature["url"] not in urls:
            row = dict(feature)
            items.append(row)
            indexed[key] = row
            urls.add(feature["url"])


def select_headlines(items):
    """Retain all input rows, mark a diverse subset for the default view."""
    rows, groups = [], []
    latest = max((item.get("last_time", "") for item in items), default="")
    for item in items:
        title = item["title"]
        section = next((name for name, pattern in RULES if pattern.search(title)), OTHER)
        if item.get("channel") in SLOTS:
            section = WORLD
        key = _normalize(title)
        row = dict(order=LIMIT, item=item, section=section, key=key, pairs=_pairs(key), pick=False)
        rows.append(row)
        # Compare only with group representatives to avoid transitive topic drift.
        group = next((g for g in groups if _similar(row, g[0])), None)
        if group is None:
            group = []
            groups.append(group)
        group.append(row)

    pool = defaultdict(list)
    for group in groups:
        sources = {r["item"]["source_name"] for r in group}
        eligible = []
        for row in group:
            row["sources"] = sources
            row["score"] = _score(row, latest)
            title = row["item"]["title"]
            if row["section"] == OTHER or row["score"] < 37 or len(row["key"]) < 6:
                continue
            if (row["item"]["source_name"] == SG and not row["item"].get("channel")
                    and re.match(r"^[\u4e00-\u9fff]{2,3}：", title)
                    and not IMPACT.search(title)):
                continue
            if row["item"].get("channel") in ("早报国际", "早报东南亚") and not (
                IMPACT.search(title) or re.search(
                    r"政府|国会|议员|选举|总统|参议|内阁|乌克兰|炮火|战事|危机|衰退|经济|防务|联合国|关税|灾害|外交", title
                )
            ):
                continue
            if (row["section"] == WORLD and row["item"]["source_name"] == "IT之家"
                    and not re.search(r"制裁|管制|战争|禁令|国防|关税|反垄断|太空|航天", title)):
                continue
            if NOISE.search(title) and not PUBLIC_RISK.search(title):
                continue
            eligible.append(row)
        if eligible:
            best = max(eligible, key=lambda r: (bool(r["item"].get("channel")), r["score"]))
            pool[best["section"]].append(best)

    for section, candidates in pool.items():
        used = Counter()
        chosen = []

        def priority(row):
            repeated = max((len(row["pairs"] & prev["pairs"]) for prev in chosen), default=0)
            return (row["score"] - min(15, 6 * used[row["item"]["source_name"]])
                    - min(24, 5 * max(0, repeated - 2)))

        def choose(row):
            candidates.remove(row)
            row["pick"] = True
            row["order"] = len(chosen)
            chosen.append(row)
            used[row["item"]["source_name"]] += 1

        if section == WORLD:
            # Alternate sources, preferring timely high-impact stories within each list.
            for turn in range(max(SLOTS.values())):
                for label, limit in SLOTS.items():
                    matches = [r for r in candidates if r["item"].get("channel") == label]
                    if turn < limit and matches and len(chosen) < LIMIT:
                        weight = 6 if label == "早报单日热门" else 3
                        choose(max(matches, key=lambda r: priority(r) - weight * r["item"]["position"]))
            candidates = [r for r in candidates if not r["item"].get("channel")]
        while candidates and len(chosen) < LIMIT:
            available = [r for r in candidates if used[r["item"]["source_name"]] < 5]
            if not available:
                break
            choose(max(available, key=priority))
    return sorted(rows, key=lambda r: (r["item"].get("is_new", False),
                                        r["score"], r["item"].get("first_time", "")), reverse=True)


def _headline(row):
    item = row["item"]
    title = escape(item["title"])
    source = escape(item["source_name"])
    if item.get("channel"):
        label = item["channel"].replace("BBC 热读", "BBC 中文 · 热读").replace("早报", "联合早报 · ")
        source = escape(label) + (" · 缓存" if item.get("cached") else "")
    url = item.get("url") or item.get("mobile_url") or item.get("mobileUrl") or ""
    if re.match(r"^https?://", url, re.I):
        title = f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{title}</a>'
    fresh = bool(item.get("is_new"))
    badge = '<span class="fresh" title="本轮首次采到">新</span>' if fresh else ""
    state = "fresh" if fresh else "older"
    pick = 'data-pick' if row["pick"] else 'hidden'
    return (f'<div class="news-item" data-state="{state}" {pick}>'
            f'<div class="headline">{badge}{title}</div><span class="source">{source}</span></div>')


def render_brief(report_data: dict, now: datetime, first_batch: bool) -> str:
    """Render one copy of each headline. The four views filter the same DOM."""
    items = [dict(item) for stat in report_data["stats"] for item in stat["titles"]]
    if first_batch:
        # The upstream incremental detector intentionally has no delta on first run.
        for item in items:
            item["is_new"] = True
    _merge_sources(items, report_data.get("international", []))
    rows = select_headlines(items)
    picked = sum(r["pick"] for r in rows)
    fresh = sum(bool(r["item"].get("is_new")) for r in rows)
    tabs = (("pick", "今日精选", picked), ("fresh", "首轮采集" if first_batch else "本轮新增", fresh),
            ("older", "此前新闻", len(rows) - fresh), ("all", "全部新闻", len(rows)))
    views = "".join(f'<button data-view="{key}" aria-pressed="{str(key == "pick").lower()}">'
                    f'{label} <b>{count}</b></button>' for key, label, count in tabs)
    sections, options = [], []
    for index, name in enumerate((WORLD, POLICY, MARKETS, TECH, SOCIETY, OTHER)):
        group = [r for r in rows if r["section"] == name]
        if not group:
            continue
        options.append(f'<option value="{index}">{name}</option>')
        group.sort(key=lambda r: r["order"])
        count = sum(r["pick"] for r in group)
        hidden = "" if count else " hidden"
        sections.append(f'<section class="word-group" data-index="{index}"{hidden}>'
                        f'<div class="word-header"><h2>{name}</h2><span>{count} 条</span>'
                        f'<button data-expand="{index}">查看全部 {len(group)} 条 →</button></div>'
                        '<div class="grid">' + "\n".join(_headline(r) for r in group) + '</div></section>')
    failed = report_data.get("failed_ids", [])
    warning = ('<div class="error-section">采集失败的平台 · ' + escape("、".join(failed)) + '</div>') if failed else ""
    if report_data.get("notes"):
        warning += '<div class="error-section">' + escape(" · ".join(report_data["notes"])) + '</div>'
    print(f"[精选] {picked}/{len(rows)} 条，海外榜单及版面入选 "
          f"{sum(r['pick'] and bool(r['item'].get('channel')) for r in rows)} 条")
    latest = max((t.get("last_time", "") for t in items), default="")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", latest):
        timestamp = latest[11:16]
    elif re.fullmatch(r"\d{2}-\d{2}", latest):
        timestamp = latest.replace("-", ":")
    else:
        timestamp = now.strftime("%H:%M")
    template = Template(Path(__file__).with_name("brief.html").read_text(encoding="utf-8"))
    return template.substitute(
        stamp=now.strftime("%m-%d ") + timestamp, views=views, options="".join(options),
        warning=warning, sections="\n".join(sections), limit=LIMIT,
        empty="" if not picked else "hidden",
    )


def write_brief(report_data, now, first_batch, output_dir="output"):
    html = render_brief(report_data, now, first_batch)
    path = Path(output_dir) / now.strftime("%Y-%m-%d") / "html" / "精选简报.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    index = Path(output_dir, "index.html")
    for target in (path, Path(output_dir, "精选简报.html"), Path("index.html"), index):
        temp = target.with_suffix(".html.tmp")
        temp.write_text(html, encoding="utf8")
        temp.replace(target)
    return str(index)
