"""端到端测试：用 Playwright 的请求拦截模拟小红书网站，跑一遍完整的采集流程。"""
from __future__ import annotations

import io
import json
import os
import random
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

from nailref import browser as browser_mod
from nailref.config import load_config
from nailref.runner import run

CHROME = os.environ.get("NAILREF_TEST_CHROME", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")
pytestmark = pytest.mark.skipif(not Path(CHROME).exists(), reason="no chromium for e2e test")

NOW_MS = int(time.time() * 1000)
DAY_MS = 86_400_000


def nid(n: int) -> str:
    return f"{n:024x}"


# note number -> (title, liked, type, age_days, image seeds)
NOTES = {
    1: ("A专辑-猫眼", "1.1万", "normal", 3, [1, 2]),
    2: ("A专辑-法式", "800", "normal", 400, [3]),       # 专辑不按时间过滤
    3: ("A专辑-视频", "999", "video", 1, [4]),
    11: ("B-显白奶咖", "2.3万", "normal", 2, [11, 12, 13]),
    12: ("B-太旧", "5万", "normal", 90, [14]),
    13: ("B-点赞太少", "120", "normal", 1, [15]),
    14: ("B-重复图", "3000", "normal", 1, [1]),          # 与 1 号笔记的第一张图相同
    15: ("B-腮红甲", "1.2万", "normal", 5, [16]),
    21: ("手动链接", "66", "normal", 1, [21]),
}


def png(seed: int, size=(240, 320)) -> bytes:
    rnd = random.Random(seed)
    im = Image.new("RGB", (12, 16))
    im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(12 * 16)])
    im = im.resize(size, Image.Resampling.NEAREST)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def img_url(seed: int) -> str:
    return f"http://sns-webpic-qc.xhscdn.com/202611/abc/1040g/spectrum/img{seed}!nd_dft_wlteh_webp_3"


def detail_html(n: int) -> str:
    title, liked, typ, age, seeds = NOTES[n]
    note = {
        "noteId": nid(n), "type": typ, "title": title, "desc": f"{title} 的正文", "time": NOW_MS - age * DAY_MS,
        "user": {"nickname": "作者", "userId": "u"},
        "interactInfo": {"likedCount": liked, "collectedCount": "100", "commentCount": "5"},
        "tagList": [{"name": "美甲"}],
        "imageList": [{"urlDefault": img_url(s), "infoList": []} for s in seeds],
    }
    state = json.dumps({"user": {"loggedIn": True},
                        "note": {"noteDetailMap": {nid(n): {"note": note, "comments": "__U__"}}}},
                       ensure_ascii=False).replace('"__U__"', "undefined")
    return f"<html><body><div id=app></div><script>window.__INITIAL_STATE__={state}</script></body></html>"


def card_items(ns):
    return [{"id": nid(n), "model_type": "note", "xsec_token": f"tok{n}",
             "note_card": {"type": NOTES[n][2], "display_title": NOTES[n][0],
                           "interact_info": {"liked_count": NOTES[n][1]}}} for n in ns]


BOARD_HTML = """<html><body><div id=list>
<section class="note-item"><a class="cover" href="/user/profile/u1/%s?xsec_token=tok3&xsec_source=pc_collect"></a>
  <span class="play-icon"></span><div class="footer"><span class="title">A专辑-视频</span></div></section>
</div><script>
fetch('https://edith.xiaohongshu.com/api/sns/web/v1/board/note?board_id=b1&num=30').then(r => r.json());
</script></body></html>""" % nid(3)

SEARCH_HTML = """<html><body>
<div class="filter">筛选</div>
<div class="filter-panel"><span onclick="sort='likes'">最多点赞</span> <span onclick="load()">一周内</span></div>
<div id=list></div>
<script>
let sort = 'general';
function load() {
  fetch('https://edith.xiaohongshu.com/api/sns/web/v1/search/notes', {method: 'POST', body: sort})
    .then(r => r.json()).then(d => {
      document.getElementById('list').innerHTML = d.data.items.map(i =>
        `<section class="note-item"><a href="/search_result/${i.id}?xsec_token=${i.xsec_token}&xsec_source=pc_search">x</a>
         <div class="like-wrapper"><span class="count">${i.note_card.interact_info.liked_count}</span></div></section>`).join('');
    });
}
load();
</script></body></html>"""


class MockSite:
    def __init__(self, captcha=False):
        self.captcha = captcha
        self.visited: list[str] = []
        self.search_sorts: list[str] = []

    def handle(self, route):
        req = route.request
        u = urlparse(req.url)
        path = u.path
        cors = {"Access-Control-Allow-Origin": "*"}
        if u.netloc == "edith.xiaohongshu.com":
            if req.method == "OPTIONS":
                return route.fulfill(status=204, headers={**cors, "Access-Control-Allow-Headers": "*"})
            if "board/note" in path:
                body = {"data": {"notes": [{"note_id": nid(n), "xsec_token": f"tok{n}",
                                            "display_title": NOTES[n][0], "type": NOTES[n][2],
                                            "interact_info": {"liked_count": NOTES[n][1]}} for n in (1, 2)]}}
            elif "search/notes" in path:
                sort = req.post_data or ""
                self.search_sorts.append(sort)
                ns = [11, 12, 13, 14, 15] if sort == "likes" else [13]
                body = {"data": {"items": card_items(ns) + [{"id": "f" * 24, "model_type": "hot_query",
                                                             "xsec_token": "x"}]}}
            else:
                body = {}
            return route.fulfill(status=200, headers=cors, content_type="application/json", body=json.dumps(body))
        if u.netloc == "www.xiaohongshu.com":
            if path == "/explore":
                return route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                     body="<html><script>window.__INITIAL_STATE__={\"user\":{\"loggedIn\":true}}</script></html>")
            if path.startswith("/board/"):
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=BOARD_HTML)
            if path == "/search_result":
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=SEARCH_HTML)
            if path.startswith("/explore/"):
                note_no = int(path.rsplit("/", 1)[1], 16)
                self.visited.append(path.rsplit("/", 1)[1])
                # 注：Playwright 无法模拟页面导航的 302，这里直接返回目标页面的内容
                if self.captcha and note_no == 11:
                    return route.fulfill(status=200, content_type="text/html; charset=utf-8", body="<html>请完成验证</html>")
                tok = parse_qs(u.query).get("xsec_token", [""])[0]
                if note_no != 21 and tok != f"tok{note_no}":
                    return route.fulfill(status=200, content_type="text/html; charset=utf-8", body="<html>页面不见了</html>")
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=detail_html(note_no))
            if path.startswith("/website-login/captcha"):
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body="<html>请完成验证</html>")
            return route.fulfill(status=200, content_type="text/html; charset=utf-8", body="<html>404</html>")
        if u.netloc == "xhslink.com":
            # 真实情况是 302 跳转到笔记页；这里直接返回笔记页（此时程序不知道笔记 ID，需从页面数据中取得）
            return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=detail_html(21))
        return route.fulfill(status=404, body="")


def fake_download(self, urls):
    for u in urls:
        name = urlparse(u).path.rsplit("/", 1)[-1].split("!")[0]
        if name.startswith("img"):
            return png(int(name[3:]))
    return None


def make_cfg(tmp_path: Path):
    (tmp_path / "config.toml").write_text(f"""
[browser]
executable_path = "{CHROME}"
headless = true
[limits]
daily_total = 6
board_max = 3
[delay]
min = 0.01
max = 0.02
[board]
urls = ["https://www.xiaohongshu.com/board/b1"]
max_scrolls = 1
[search]
keywords = ["猫眼美甲", "显白美甲", "法式美甲"]
keywords_per_run = 1
min_likes = 500
max_age_days = 30
max_scrolls = 1
filter_labels = ["最多点赞", "一周内"]
""", encoding="utf-8")
    (tmp_path / "links.txt").write_text(
        "# comment\n【手动链接】 😆 http://xhslink.com/a/AbCd 复制本条信息\n", encoding="utf-8")
    return load_config(tmp_path / "config.toml")


@pytest.fixture
def patched(monkeypatch):
    monkeypatch.setattr(browser_mod.Browser, "download", fake_download)


def statuses(cfg):
    con = sqlite3.connect(cfg.db_path)
    out = {int(r[0], 16): r[1] for r in con.execute("SELECT note_id, status FROM notes")}
    con.close()
    return out


def test_full_run(tmp_path, patched):
    cfg = make_cfg(tmp_path)
    site = MockSite()
    stats = run(cfg, setup_hook=lambda ctx: ctx.route("**/*", site.handle))

    st = statuses(cfg)
    assert st[21] == "ok"                       # 手动短链接
    assert st[1] == "ok" and st[2] == "ok"      # 专辑（不按时间过滤）
    assert 3 not in st                          # 专辑里的视频在列表阶段就跳过
    assert st[11] == "ok" and st[15] == "ok"    # 关键词：符合条件
    assert st[12] == "too_old"
    assert 13 not in st                         # 点赞太少，不打开详情
    assert st[14] == "duplicate"                # 图片和 1 号重复
    assert "likes" in site.search_sorts         # 筛选条件被点选
    assert stats["ok"] == 5

    # 图片和网页
    con = sqlite3.connect(cfg.db_path)
    n_imgs = con.execute("SELECT COUNT(*) FROM images").fetchone()[0]
    con.close()
    assert n_imgs == 2 + 1 + 3 + 1 + 1
    html = cfg.gallery_path.read_text(encoding="utf-8")
    assert "B-显白奶咖" in html and "B-太旧" not in html
    assert "xhslink" not in (tmp_path / "links.txt").read_text(encoding="utf-8")
    assert "xhslink" in (tmp_path / "links_done.txt").read_text(encoding="utf-8")

    # 第二次运行：不会重复打开已采集的笔记，关键词轮换到下一个
    site.visited.clear()
    run(cfg, setup_hook=lambda ctx: ctx.route("**/*", site.handle))
    assert nid(1) not in site.visited and nid(11) not in site.visited


def test_captcha_stops_run(tmp_path, patched):
    cfg = make_cfg(tmp_path)
    site = MockSite(captcha=True)
    stats = run(cfg, only="search", setup_hook=lambda ctx: ctx.route("**/*", site.handle))
    assert stats.get("blocked") == 1
    st = statuses(cfg)
    assert 11 not in st          # 被拦截的笔记不记为失败，下次还会尝试
    assert cfg.gallery_path.exists()
