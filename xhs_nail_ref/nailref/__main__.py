"""命令行入口：

    python -m nailref login     # 第一次：打开浏览器扫码登录小红书小号
    python -m nailref run       # 采集（A 收藏专辑 + B 关键词 + 手动链接），并更新参考库网页
    python -m nailref run --only board|search|links
    python -m nailref gallery   # 只重新生成参考库网页
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

from .config import load_config


def setup_logging(cfg) -> None:
    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    fh = logging.FileHandler(cfg.logs_dir / f"{datetime.now():%Y-%m-%d}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.addHandler(sh)
    root.addHandler(fh)


def cmd_login(cfg) -> int:
    from .browser import HOME, Browser

    with Browser(cfg, headless=False) as br:
        br.goto(HOME)
        print()
        print("=" * 56)
        print(" 浏览器已打开小红书。")
        print(" 1. 在浏览器里点「登录」，用手机小红书扫码登录【小号】")
        print(" 2. 登录成功后，回到这个窗口按【回车】")
        print("=" * 56)
        input()
        br.goto(HOME)
        state = br.is_logged_in()
        if state is False:
            print("✗ 看起来还没有登录成功，请重新运行 login.bat。")
            return 1
        print("✓ 登录状态已保存。以后运行 run.bat 会自动使用这个登录状态。" if state else
              "登录状态已保存（无法自动确认是否成功，如果采集时提示未登录，请重新运行 login.bat）。")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="nailref", description="小红书美甲参考库")
    ap.add_argument("--config", help="配置文件路径（默认 config.toml）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="打开浏览器扫码登录")
    r = sub.add_parser("run", help="采集并更新参考库网页")
    r.add_argument("--only", choices=["board", "search", "links"], help="只运行某一种来源")
    sub.add_parser("gallery", help="只重新生成参考库网页")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    setup_logging(cfg)

    if args.cmd == "login":
        return cmd_login(cfg)
    if args.cmd == "run":
        from .runner import run

        stats = run(cfg, only=args.only)
        return 2 if stats.get("blocked") or stats.get("not_logged_in") else 0
    if args.cmd == "gallery":
        from .db import DB
        from .gallery import build_gallery

        db = DB(cfg.db_path)
        build_gallery(cfg, db)
        db.close()
        print(f"已生成：{cfg.gallery_path}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
