"""Offline checks. Run with python -m unittest discover -s tests."""
import json
import os
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from unittest.mock import Mock, patch

from trendradar.__main__ import NewsAnalyzer
from trendradar.report.brief import select_headlines
from trendradar.report.international import BBC, SG, LOCAL, collect


class BriefTests(unittest.TestCase):
    now = datetime(2026, 1, 10, 12, tzinfo=LOCAL)

    def test_sources_and_expiry(self):
        bbc = {"mostRead": {"items": [
            dict(title="联合国讨论国际贸易政策", href="/zhongwen/articles/abc/simp",
                 rank=3, timestamp="2026-01-10T01:00:00Z"),
            dict(title="过期", href="/zhongwen/articles/xyz/simp",
                 rank=1, timestamp="2025-01-10T01:00:00Z"),
        ]}}
        daily = dict(daily=[dict(title="央行公布最新利率决定", publicationDate="2026-01-10 10:01:00",
                                 url="/news/world/story20260110-10000000")])
        sg = '<zb-trending data="' + escape(json.dumps(daily)) + '">'
        link = '<a title="东南亚经济合作会议开幕" href="/news/sea/story20260110-12345?ref=home-sea-news">'
        pages = {BBC: json.dumps(bbc), SG: sg + link + link}
        with tempfile.TemporaryDirectory() as tmp:
            def poll(hours):
                return collect(self.now + timedelta(hours=hours), Path(tmp), pages.__getitem__)[0]
            first = poll(0)
            self.assertEqual([i["position"] for i in first], [3, 1, 1])
            self.assertTrue(all(i["is_new"] for i in first))
            self.assertFalse(any(i["is_new"] for i in poll(1)))
            pages[BBC] = "no data"
            cached = poll(2)
            self.assertTrue(cached[0]["cached"])
            self.assertFalse(cached[0]["is_new"])
            self.assertEqual({r["source_name"] for r in poll(8)}, {SG})

    def test_selection_caps_and_duplication(self):
        titles = [
            "欧盟通过贸易协定", "乌克兰停火谈判重启", "美国总统签署预算案",
            "法国总理宣布辞职", "联合国安理会举行会议", "东盟峰会在新加坡召开",
            "英国议会讨论关税", "德国大选计票结束", "俄罗斯宣布撤军",
            "菲律宾副总统遭弹劾", "北约召开防务会议", "以色列内阁批准协议",
        ]
        items = [dict(title=title, source_name=f"报社{i%5}", ranks=[1], is_new=True)
                 for i, title in enumerate(titles)]
        items += [dict(title="日本批准增加防卫开支", source_name=BBC, channel="BBC 热读",
                       position=2)] * 2
        rows = select_headlines(items)
        chosen = [r for r in rows if r["pick"]]
        self.assertEqual(len(rows), len(items))
        self.assertEqual(len(chosen), 10)
        self.assertEqual(Counter(r["item"]["source_name"] for r in chosen)[BBC], 1)

    def test_incremental_summary_uses_brief(self):
        analyzer = NewsAnalyzer.__new__(NewsAnalyzer)
        analyzer.report_mode = "incremental"
        analyzer.is_docker_container = analyzer.is_github_actions = False
        analyzer.update_info = None
        ctx = analyzer.ctx = Mock()
        ctx.config = {"STORAGE": {"FORMATS": {"HTML": True, "TXT": False}}, "SHOW_VERSION_UPDATE": False}
        ctx.get_time.return_value = self.now
        ctx.load_frequency_words.return_value = ([], [], [])
        ctx.detect_new_titles.return_value = {}
        ctx.is_first_crawl.return_value = False
        ctx.generate_html.return_value = "archive.html"
        ctx.count_frequency.return_value = ([dict(titles=[dict(title="联合国通过紧急停火决议",
                                             ranks=[1], source_name="腾讯新闻")])], 1)
        analyzer._load_analysis_data = Mock(return_value=({}, {}, {}, {}, [], [], []))
        analyzer._send_notification_if_needed = Mock()
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as temp, patch("webbrowser.open") as browser, \
                patch("trendradar.__main__.collect", return_value=([], [])) as feeds:
            try:
                os.chdir(temp)
                analyzer._execute_mode_strategy(analyzer._get_mode_strategy(), {}, {}, [])
                feeds.assert_called_once()
                index = Path("output/index.html")
                browser.assert_called_once_with(index.resolve().as_uri())
                self.assertIn("今日精选", index.read_text(encoding="utf8"))
                self.assertEqual(index.read_bytes(), Path("index.html").read_bytes())
            finally:
                os.chdir(previous)
