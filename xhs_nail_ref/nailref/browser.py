"""用 Playwright 操作真实浏览器访问小红书。

要点：
- 使用持久化的浏览器配置目录，登录一次（扫码）后一直保留登录状态。
- 不直接调用带签名的接口：打开正常网页，从网页自己发出的接口响应和页面链接中读取数据。
- 每次操作之间随机等待；遇到验证码/风控就停止。
"""
from __future__ import annotations

import logging
import random
import time
from typing import Callable

from playwright.sync_api import BrowserContext, Page, Response, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from .config import Config
from .parse import (NoteDetail, NoteRef, detail_from_raw, extract_initial_state, find_note_refs,
                    note_id_from_url, note_url, parse_count, raw_note_from_state, ref_from_href)

log = logging.getLogger(__name__)

HOME = "https://www.xiaohongshu.com/explore"
REFERER = "https://www.xiaohongshu.com/"


class Blocked(Exception):
    """遇到验证码或风控页面。"""


class NotLoggedIn(Exception):
    pass


class NoteUnavailable(Exception):
    """笔记打不开（已删除、私密或链接失效）。"""


_DOM_LINKS_JS = r"""
() => Array.from(document.querySelectorAll('a[href]')).map(a => {
  const card = a.closest('section.note-item, .note-item, section, .feeds-container > div');
  let likes = null, title = null, video = false;
  if (card) {
    const c = card.querySelector('.like-wrapper .count, .like-wrapper span:last-child, .count');
    likes = c ? c.textContent.trim() : null;
    const t = card.querySelector('.title span, .title, .footer .title');
    title = t ? t.textContent.trim() : null;
    video = !!card.querySelector('.play-icon, .video-icon, svg.play');
  }
  return {href: a.getAttribute('href') || '', likes, title, video};
})
"""

_LOGGED_IN_JS = r"""
() => {
  try {
    const u = window.__INITIAL_STATE__ && window.__INITIAL_STATE__.user;
    if (!u) return null;
    let v = u.loggedIn;
    if (v && typeof v === 'object') v = ('_value' in v) ? v._value : v.value;
    return typeof v === 'boolean' ? v : null;
  } catch (e) { return null; }
}
"""


class Browser:
    def __init__(self, cfg: Config, setup_hook: Callable[[BrowserContext], None] | None = None,
                 headless: bool | None = None):
        self.cfg = cfg
        self.setup_hook = setup_hook
        self.headless = cfg.headless if headless is None else headless
        self._pw = None
        self.ctx: BrowserContext | None = None
        self.page: Page | None = None

    # ------------------------------------------------------------------ 启动/关闭
    def __enter__(self) -> "Browser":
        self.cfg.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        opts = dict(
            user_data_dir=str(self.cfg.profile_dir),
            headless=self.headless,
            viewport={"width": 1366, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
        )
        if self.cfg.executable_path:
            opts["executable_path"] = self.cfg.executable_path
        elif self.cfg.channel:
            opts["channel"] = self.cfg.channel
        try:
            self.ctx = self._pw.chromium.launch_persistent_context(**opts)
        except PlaywrightError as e:
            if "channel" not in opts:
                raise
            log.warning("无法启动浏览器 %s（%s），改用 Playwright 自带的 Chromium", self.cfg.channel,
                        str(e).splitlines()[0])
            opts.pop("channel")
            self.ctx = self._pw.chromium.launch_persistent_context(**opts)
        self.ctx.set_default_timeout(30_000)
        if self.setup_hook:
            self.setup_hook(self.ctx)
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        return self

    def __exit__(self, *exc):
        try:
            if self.ctx:
                self.ctx.close()
        finally:
            if self._pw:
                self._pw.stop()

    # ------------------------------------------------------------------ 工具
    def pause(self, factor: float = 1.0) -> None:
        time.sleep(random.uniform(self.cfg.delay_min, self.cfg.delay_max) * factor)

    def goto(self, url: str) -> None:
        try:
            self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightTimeout:
            log.warning("页面加载超时，继续：%s", url)
        try:
            self.page.wait_for_load_state("networkidle", timeout=8_000)
        except PlaywrightTimeout:
            pass
        self.check_blocked()

    def check_blocked(self) -> None:
        url = self.page.url.lower()
        if any(k in url for k in ("captcha", "website-login/error", "/verify")):
            raise Blocked(f"出现验证页面：{self.page.url}")
        try:
            if self.page.get_by_text("安全验证", exact=False).count() > 0 or \
               self.page.get_by_text("请完成验证", exact=False).count() > 0:
                raise Blocked("页面要求安全验证")
        except PlaywrightError:
            pass

    def login_wall_visible(self) -> bool:
        try:
            loc = self.page.locator(".login-container, .login-modal, .login-box")
            return loc.count() > 0 and loc.first.is_visible()
        except PlaywrightError:
            return False

    def is_logged_in(self) -> bool | None:
        """True/False；判断不了时返回 None。"""
        try:
            state = self.page.evaluate(_LOGGED_IN_JS)
        except PlaywrightError:
            state = None
        if state is not None:
            return state
        if self.login_wall_visible():
            return False
        return None

    def ensure_logged_in(self) -> None:
        self.goto(HOME)
        self.pause(0.5)
        if self.is_logged_in() is False:
            raise NotLoggedIn("小红书未登录，请先运行 login.bat 扫码登录")

    # ------------------------------------------------------------------ 列表页
    def collect_listing(self, url: str, want: int, max_scrolls: int, is_new: Callable[[str], bool],
                        default_source: str, on_ready: Callable[[Page], bool] | None = None) -> list[NoteRef]:
        """打开列表页（专辑 / 搜索结果），边滚动边收集笔记，直到找到 want 条新笔记。"""
        pending: list[Response] = []

        def on_response(resp: Response):
            u = resp.url
            if "/api/sns/" in u and resp.request.resource_type in ("xhr", "fetch"):
                pending.append(resp)

        refs: dict[str, NoteRef] = {}

        def add(r: NoteRef):
            if r.note_id in refs:
                refs[r.note_id].merge(r)
            else:
                if not r.xsec_source:
                    r.xsec_source = default_source
                refs[r.note_id] = r

        def drain():
            while pending:
                resp = pending.pop(0)
                try:
                    data = resp.json()
                except Exception:
                    continue
                for r in find_note_refs(data):
                    add(r)
            try:
                links = self.page.evaluate(_DOM_LINKS_JS)
            except PlaywrightError:
                links = []
            for item in links:
                r = ref_from_href(item.get("href", ""))
                if not r or not r.xsec_token:
                    continue
                r.title = item.get("title") or ""
                if item.get("likes") is not None:
                    r.liked = parse_count(item["likes"])
                r.is_video = bool(item.get("video"))
                add(r)

        def new_count() -> int:
            return sum(1 for r in refs.values() if is_new(r.note_id))

        self.page.on("response", on_response)
        try:
            self.goto(url)
            if self.login_wall_visible():
                raise NotLoggedIn("页面要求登录，请先运行 login.bat 扫码登录")
            if on_ready is not None:
                self.pause(0.5)
                mark = len(pending)
                if on_ready(self.page):
                    # 筛选条件生效后结果会重新加载：只保留点选之后返回的数据
                    del pending[:mark]
                    refs.clear()
                    try:
                        self.page.wait_for_load_state("networkidle", timeout=8_000)
                    except PlaywrightTimeout:
                        pass
            self.page.wait_for_timeout(1_500)
            drain()
            for _ in range(max_scrolls):
                if new_count() >= want:
                    break
                self.page.mouse.wheel(0, random.randint(1800, 2800))
                self.pause(0.6)
                self.check_blocked()
                drain()
        finally:
            self.page.remove_listener("response", on_response)
        return list(refs.values())

    # ------------------------------------------------------------------ 详情页
    def fetch_note(self, ref: NoteRef, prefer_original: bool) -> NoteDetail:
        url = ref.url or note_url(ref)
        self.goto(url)
        final_id = note_id_from_url(self.page.url) or ref.note_id
        if "/404" in self.page.url or "error" in self.page.url.split("?")[0]:
            raise NoteUnavailable(f"笔记无法访问：{self.page.url}")
        html = self.page.content()
        raw = raw_note_from_state(extract_initial_state(html), final_id)
        if raw is None:
            if self.login_wall_visible():
                raise NotLoggedIn("打开笔记时要求登录，请先运行 login.bat 扫码登录")
            raise NoteUnavailable("页面里没找到笔记数据（可能已删除，或小红书改版了）")
        detail = detail_from_raw(raw, prefer_original)
        if not detail.note_id:
            detail.note_id = final_id or ""
        return detail

    def download(self, urls: list[str]) -> bytes | None:
        for u in urls:
            try:
                resp = self.ctx.request.get(u, headers={"Referer": REFERER}, timeout=30_000)
            except PlaywrightError as e:
                log.debug("下载失败 %s: %s", u, e)
                continue
            if resp.ok:
                body = resp.body()
                if len(body) > 1024:
                    return body
            log.debug("下载失败 %s: HTTP %s", u, resp.status)
        return None


def apply_search_filters(labels: list[str]) -> Callable[[Page], bool]:
    """尽量点开搜索页的「筛选」，选择排序/时间等条件。页面改版时失败也不影响后续流程。"""

    def run(page: Page) -> bool:
        if not labels:
            return False
        applied = False
        try:
            opener = page.get_by_text("筛选", exact=True).first
            if opener.count() > 0:
                opener.hover(timeout=3_000)
                page.wait_for_timeout(600)
                if not page.get_by_text(labels[0], exact=True).first.is_visible():
                    opener.click(timeout=3_000)
                    page.wait_for_timeout(600)
        except PlaywrightError:
            pass
        for label in labels:
            try:
                el = page.get_by_text(label, exact=True).first
                el.click(timeout=3_000)
                page.wait_for_timeout(random.randint(800, 1500))
                applied = True
                log.info("  已选择筛选条件：%s", label)
            except PlaywrightError:
                log.info("  没找到筛选条件「%s」（页面可能改版），按默认排序继续", label)
        try:
            page.keyboard.press("Escape")
            page.mouse.move(50, 300)
        except PlaywrightError:
            pass
        return applied

    return run
