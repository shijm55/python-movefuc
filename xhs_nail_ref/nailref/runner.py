"""每日采集的主流程。"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from .browser import Blocked, Browser, NotLoggedIn, NoteUnavailable, apply_search_filters
from .config import Config
from .db import DB
from .gallery import build_gallery
from .images import inspect, is_duplicate, to_jpeg
from .parse import NoteRef, note_id_from_url, sniff_image_ext

log = logging.getLogger(__name__)

SEARCH_URL = "https://www.xiaohongshu.com/search_result?keyword={kw}&source=web_search_result_notes"


class Collector:
    def __init__(self, cfg: Config, db: DB, br: Browser):
        self.cfg, self.db, self.br = cfg, db, br
        self.stats = {"ok": 0, "video": 0, "too_old": 0, "duplicate": 0, "failed": 0}

    # ------------------------------------------------------------ 单条笔记
    def process(self, ref: NoteRef, source: str, source_detail: str, max_age_days: int | None = None) -> bool:
        """打开详情、下载图片、写入数据库。成功新增返回 True。"""
        nid = ref.note_id
        try:
            detail = self.br.fetch_note(ref, self.cfg.prefer_original)
        except (Blocked, NotLoggedIn):
            raise
        except NoteUnavailable as e:
            log.warning("  ✗ %s：%s", nid or ref.url, e)
            if nid:
                self.db.save_note(nid, source, source_detail, "failed", error=str(e))
            self.stats["failed"] += 1
            return False
        except Exception as e:  # noqa: BLE001
            log.exception("  ✗ %s：打开失败", nid or ref.url)
            if nid:
                self.db.save_note(nid, source, source_detail, "failed", error=repr(e))
            self.stats["failed"] += 1
            return False

        nid = detail.note_id or nid
        if source == "link" and self.db.is_known(nid):
            log.info("  - %s 已经采集过，跳过", nid)
            return False
        label = f"{nid}「{detail.title[:20]}」 赞{detail.liked}"

        if detail.is_video and self.cfg.skip_video:
            log.info("  - 视频笔记，跳过：%s", label)
            self.db.save_note(nid, source, source_detail, "video", detail)
            self.stats["video"] += 1
            return False
        if max_age_days and detail.published_at and \
                detail.published_at < datetime.now() - timedelta(days=max_age_days):
            log.info("  - 发布超过 %d 天，跳过：%s", max_age_days, label)
            self.db.save_note(nid, source, source_detail, "too_old", detail)
            self.stats["too_old"] += 1
            return False

        saved = self.save_images(nid, detail.images[: self.cfg.max_images_per_note])
        if saved == 0:
            status = "duplicate" if detail.images else "failed"
            log.info("  - 没有新图片（%s）：%s", "全部是重复图" if detail.images else "下载失败", label)
            self.db.save_note(nid, source, source_detail, status, detail,
                              error=None if detail.images else "no images")
            self.stats["duplicate" if detail.images else "failed"] += 1
            return False
        self.db.save_note(nid, source, source_detail, "ok", detail)
        self.stats["ok"] += 1
        log.info("  ✓ %s（%d 张图）", label, saved)
        return True

    def save_images(self, nid: str, image_urls: list[list[str]]) -> int:
        day = datetime.now().strftime("%Y-%m-%d")
        folder = self.cfg.images_dir / day
        folder.mkdir(parents=True, exist_ok=True)
        saved = 0
        for idx, cands in enumerate(image_urls):
            data = self.br.download(cands)
            if not data:
                log.debug("    第 %d 张下载失败", idx + 1)
                continue
            ext = sniff_image_ext(data) or "jpg"
            if ext in ("avif", "heic"):
                converted = to_jpeg(data)
                if converted:
                    data, ext = converted, "jpg"
            info = inspect(data)
            w = h = None
            hsh = None
            if info:
                w, h, hsh = info
                if is_duplicate(hsh, self.db.all_hashes()):
                    log.debug("    第 %d 张是重复图，跳过", idx + 1)
                    continue
            path = folder / f"{nid}_{idx + 1:02d}.{ext}"
            path.write_bytes(data)
            rel = path.relative_to(self.cfg.data_dir).as_posix()
            self.db.save_image(nid, idx, rel, w, h, hsh)
            saved += 1
        return saved

    # ------------------------------------------------------------ 来源：手动链接
    def run_links(self) -> None:
        f: Path = self.cfg.links_file
        if not f.exists():
            return
        lines = [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()]
        urls = []
        for ln in lines:
            if not ln or ln.startswith("#"):
                continue
            # 分享文字里通常夹着链接，取出 http 开头的部分
            for part in ln.split():
                if part.startswith("http"):
                    urls.append(part.rstrip("，,。"))
                    break
        if not urls:
            return
        log.info("【手动链接】%d 条", len(urls))
        done: list[str] = []
        try:
            for url in urls[: self.cfg.links_max]:
                nid = note_id_from_url(url)
                if nid and self.db.is_known(nid):
                    log.info("  - %s 已经采集过，跳过", nid)
                    done.append(url)
                    continue
                self.br.pause()
                self.process(NoteRef(note_id=nid or "", url=url), "link", url)
                done.append(url)
        finally:
            if done:
                remain = [ln for ln in lines if not any(u in ln for u in done)]
                f.write_text("\n".join(remain) + ("\n" if remain else ""), encoding="utf-8")
                with (f.parent / "links_done.txt").open("a", encoding="utf-8") as fp:
                    for u in done:
                        fp.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{u}\n")

    # ------------------------------------------------------------ 来源 A：收藏专辑
    def run_board(self, quota: int) -> int:
        got = 0
        for url in self.cfg.board_urls:
            if got >= quota:
                break
            log.info("【A 收藏专辑】%s（目标 %d 条）", url, quota - got)
            refs = self.br.collect_listing(url, quota - got, self.cfg.board_max_scrolls,
                                           is_new=lambda n: not self.db.is_known(n), default_source="pc_collect")
            new = [r for r in refs if not self.db.is_known(r.note_id)]
            log.info("  专辑中找到 %d 条笔记，其中新笔记 %d 条", len(refs), len(new))
            for r in new:
                if got >= quota:
                    break
                if r.is_video and self.cfg.skip_video:
                    continue
                self.br.pause()
                if self.process(r, "board", url):
                    got += 1
        return got

    # ------------------------------------------------------------ 来源 B：关键词搜索
    def pick_keywords(self) -> list[str]:
        kws = self.cfg.keywords
        if not kws:
            return []
        n = max(1, min(self.cfg.keywords_per_run, len(kws)))
        start = int(self.db.get_state("kw_index", "0") or 0) % len(kws)
        picked = [kws[(start + i) % len(kws)] for i in range(n)]
        self.db.set_state("kw_index", str((start + n) % len(kws)))
        return picked

    def run_search(self, quota: int) -> int:
        kws = self.pick_keywords()
        if not kws:
            return 0
        got = 0
        for i, kw in enumerate(kws):
            if got >= quota:
                break
            # 剩余名额平均分给剩下的关键词
            share = -(-(quota - got) // (len(kws) - i))
            log.info("【B 关键词】「%s」（目标 %d 条，点赞 ≥ %d，%d 天内）", kw, share, self.cfg.min_likes,
                     self.cfg.max_age_days)
            # 多收集一些候选（之后还要按点赞数、发布时间筛选）
            refs = self.br.collect_listing(
                SEARCH_URL.format(kw=quote(kw)), share * 3, self.cfg.search_max_scrolls,
                is_new=lambda n: not self.db.is_known(n), default_source="pc_search",
                on_ready=apply_search_filters(self.cfg.filter_labels),
            )
            cands = [r for r in refs
                     if not self.db.is_known(r.note_id)
                     and not (r.is_video and self.cfg.skip_video)
                     and (r.liked is None or r.liked >= self.cfg.min_likes)]
            cands.sort(key=lambda r: r.liked if r.liked is not None else -1, reverse=True)
            log.info("  搜索到 %d 条，符合条件的新笔记 %d 条", len(refs), len(cands))
            got_kw = 0
            visits = 0
            for r in cands:
                if got_kw >= share or visits >= share * 2 + 2:
                    break
                visits += 1
                self.br.pause()
                if self.process(r, "search", kw, max_age_days=self.cfg.max_age_days):
                    got_kw += 1
            got += got_kw
        return got


def run(cfg: Config, only: str | None = None, setup_hook=None) -> dict:
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    db = DB(cfg.db_path)
    try:
        done_today = db.count_ok_today(("board", "search"))
        remaining = max(0, cfg.daily_total - done_today)
        log.info("今天已采集 %d 条，本次最多再采集 %d 条（手动链接不计入）", done_today, remaining)
        with Browser(cfg, setup_hook=setup_hook) as br:
            c = Collector(cfg, db, br)
            try:
                br.ensure_logged_in()
                if cfg.links_enabled and only in (None, "links"):
                    c.run_links()
                if cfg.board_enabled and only in (None, "board") and remaining > 0:
                    if not cfg.board_urls:
                        log.info("【A 收藏专辑】config.toml 里还没有填写专辑链接，跳过")
                    else:
                        remaining -= c.run_board(min(cfg.board_max, remaining))
                if cfg.search_enabled and only in (None, "search") and remaining > 0:
                    remaining -= c.run_search(remaining)
            except Blocked as e:
                log.error("⚠ 检测到小红书的安全验证（%s）。今天先停止，建议隔天再运行，或者在浏览器里手动完成验证。", e)
                c.stats["blocked"] = 1
            except NotLoggedIn as e:
                log.error("⚠ %s", e)
                c.stats["not_logged_in"] = 1
        log.info("本次结果：新增 %(ok)d 条，跳过视频 %(video)d，太旧 %(too_old)d，重复 %(duplicate)d，失败 %(failed)d",
                 c.stats)
        build_gallery(cfg, db)
        log.info("参考库网页已更新：%s", cfg.gallery_path)
        return c.stats
    finally:
        db.close()
