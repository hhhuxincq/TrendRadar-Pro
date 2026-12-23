import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
from trendradar.report import edition as ed, publish, bilibili
from trendradar.report.international import LOCAL


class EditionTests(unittest.TestCase):
    now = datetime(2026, 1, 10, 12, tzinfo=LOCAL)

    def test_tiers(self):
        stories = [dict(title=f"美国通过第{i}项关税政策{chr(i+30000)}{chr(i+21000)}", source_name="新闻",
                        ranks=[1], url=f"https://example.org/{i}") for i in range(65)]
        stories.append(dict(stories[0], title="美国通过重要贸易协定"))
        rows = ed.build(dict(stats=[dict(titles=stories)]), self.now, True, {})
        selected = [r for r in rows if r["tier"] != "C"]
        self.assertTrue(selected)
        self.assertEqual(len(rows), len(stories))
        self.assertEqual(len({r["event"] for r in selected}), len(selected))
        self.assertLessEqual(sum(r["tier"] == "A" for r in rows), 16)
        self.assertLessEqual(sum(r["tier"] == "B" for r in rows), 32)

    def test_once_and_stable_video_id(self):
        analyzer = Mock()
        analyzer.ctx.config = {"ENABLE_NOTIFICATION": True, "PUSH_WINDOW":{"ENABLED":False}}
        send = analyzer.ctx.create_notification_dispatcher.return_value.dispatch_all
        send.return_value = {"preview":True}
        video = dict(item=dict(uid_key="BVabc",title="测试视频",url="https://www.bilibili.com/video/BVabc",
                               source_name="测试"),summary="简介",reason="主题",section="科技")
        with tempfile.TemporaryDirectory() as temp,patch.object(ed,"STATE",Path(temp)):
            ed.dispatch(analyzer,[],[video],self.now,{})
            ed.dispatch(analyzer,[],[video],self.now,{})
            video["item"]["title"]="修改标题"
            ed.dispatch(analyzer,[],[video],self.now+timedelta(days=4),{})
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs["report_data"]["new_titles"],[])

    def test_open_once(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(publish,"STATE",Path(temp)):
            opener=Mock(return_value=True)
            for _ in range(2):
                publish.open_page({"open_once":True},self.now,opener,"preview")
            opener.assert_called_once()

    def test_bili_movement(self):
        state={}
        for rank in (7,4,2):
            t=dict(title="足球决赛",url="https://www.bilibili.com/video/BV1234567890",
                   board="热门视频",rank=rank,source_name="热门",author="")
            rows=bilibili.enrich([t,dict(t)],["足球与体育"],state,str(rank))
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]["item"]["rising"])

    def test_switched_off(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bilibili,"STATE",Path(temp)),patch.object(bilibili,"download") as get:
            self.assertEqual(bilibili.collect_bili(self.now,{},[]),([],[]))
            get.assert_not_called()
