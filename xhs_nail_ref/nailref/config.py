"""读取 config.toml。"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # xhs_nail_ref 目录


@dataclass
class Config:
    root: Path
    # [browser]
    channel: str = "msedge"
    headless: bool = False
    profile_dir: Path = Path("data/browser_profile")
    executable_path: str = ""
    # [paths]
    data_dir: Path = Path("data")
    # [limits]
    daily_total: int = 20
    board_max: int = 10
    max_images_per_note: int = 9
    skip_video: bool = True
    # [delay]
    delay_min: float = 3.0
    delay_max: float = 8.0
    # [board]
    board_enabled: bool = True
    board_urls: list[str] = field(default_factory=list)
    board_max_scrolls: int = 5
    # [search]
    search_enabled: bool = True
    keywords: list[str] = field(default_factory=list)
    keywords_per_run: int = 2
    min_likes: int = 500
    max_age_days: int = 30
    search_max_scrolls: int = 4
    filter_labels: list[str] = field(default_factory=list)
    # [links]
    links_enabled: bool = True
    links_file: Path = Path("links.txt")
    links_max: int = 50
    # [download]
    prefer_original: bool = False

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "nailref.db"

    @property
    def gallery_path(self) -> Path:
        return self.data_dir / "gallery.html"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"


def load_config(path: Path | None = None) -> Config:
    path = Path(path) if path else ROOT / "config.toml"
    root = path.resolve().parent
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    b = data.get("browser", {})
    p = data.get("paths", {})
    lim = data.get("limits", {})
    d = data.get("delay", {})
    bo = data.get("board", {})
    s = data.get("search", {})
    ln = data.get("links", {})
    dl = data.get("download", {})

    def rel(v: str) -> Path:
        q = Path(v)
        return q if q.is_absolute() else root / q

    cfg = Config(
        root=root,
        channel=b.get("channel", "msedge"),
        headless=bool(b.get("headless", False)),
        profile_dir=rel(b.get("profile_dir", "data/browser_profile")),
        executable_path=b.get("executable_path", ""),
        data_dir=rel(p.get("data_dir", "data")),
        daily_total=int(lim.get("daily_total", 20)),
        board_max=int(lim.get("board_max", 10)),
        max_images_per_note=int(lim.get("max_images_per_note", 9)),
        skip_video=bool(lim.get("skip_video", True)),
        delay_min=float(d.get("min", 3.0)),
        delay_max=float(d.get("max", 8.0)),
        board_enabled=bool(bo.get("enabled", True)),
        board_urls=[u for u in bo.get("urls", []) if u.strip()],
        board_max_scrolls=int(bo.get("max_scrolls", 5)),
        search_enabled=bool(s.get("enabled", True)),
        keywords=[k for k in s.get("keywords", []) if k.strip()],
        keywords_per_run=int(s.get("keywords_per_run", 2)),
        min_likes=int(s.get("min_likes", 500)),
        max_age_days=int(s.get("max_age_days", 30)),
        search_max_scrolls=int(s.get("max_scrolls", 4)),
        filter_labels=list(s.get("filter_labels", [])),
        links_enabled=bool(ln.get("enabled", True)),
        links_file=rel(ln.get("file", "links.txt")),
        links_max=int(ln.get("max_per_run", 50)),
        prefer_original=bool(dl.get("prefer_original", False)),
    )
    if cfg.delay_max < cfg.delay_min:
        cfg.delay_max = cfg.delay_min
    return cfg
