"""与浏览器无关的纯解析函数（便于测试）。

小红书页面结构经常变化，这里尽量用"宽松"的方式解析：
- 列表页：从 API 返回的 JSON 中递归查找带 xsec_token 的笔记；同时从页面链接中提取。
- 详情页：从 HTML 里的 window.__INITIAL_STATE__ 读取笔记数据。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlparse

NOTE_ID_RE = re.compile(r"^[0-9a-f]{24}$")
# 各种可能出现笔记 ID 的链接形式
NOTE_PATH_RE = re.compile(
    r"/(?:explore|search_result|discovery/item|user/profile/[0-9a-zA-Z]+)/([0-9a-f]{24})(?:[/?#]|$)"
)


@dataclass
class NoteRef:
    """列表页上找到的一条笔记（还没打开详情）。"""

    note_id: str
    xsec_token: str = ""
    xsec_source: str = ""
    title: str = ""
    liked: int | None = None
    is_video: bool = False
    url: str = ""  # 手动链接时使用原始链接

    def merge(self, other: "NoteRef") -> None:
        self.xsec_token = self.xsec_token or other.xsec_token
        self.xsec_source = self.xsec_source or other.xsec_source
        self.title = self.title or other.title
        if self.liked is None:
            self.liked = other.liked
        self.is_video = self.is_video or other.is_video


@dataclass
class NoteDetail:
    note_id: str
    title: str = ""
    desc: str = ""
    note_type: str = ""
    tags: list[str] = field(default_factory=list)
    author: str = ""
    author_id: str = ""
    liked: int = 0
    collected: int = 0
    comments: int = 0
    published_at: datetime | None = None
    # 每张图的候选下载地址（按优先顺序）
    images: list[list[str]] = field(default_factory=list)

    @property
    def is_video(self) -> bool:
        return self.note_type == "video"


# ---------------------------------------------------------------- 数字

def parse_count(value) -> int:
    """把 "1.2万" "10万+" "1,234" "赞" 等转换成整数。"""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip().replace(",", "").replace("+", "")
    if not s:
        return 0
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([万wWkK千亿]?)", s)
    if not m:
        return 0
    num = float(m.group(1))
    unit = m.group(2)
    mult = {"万": 10_000, "w": 10_000, "W": 10_000, "千": 1_000, "k": 1_000, "K": 1_000, "亿": 100_000_000}.get(unit, 1)
    return int(round(num * mult))


# ---------------------------------------------------------------- 链接

def ref_from_href(href: str) -> NoteRef | None:
    """从链接中提取笔记 ID 和 xsec_token。"""
    if not href:
        return None
    m = NOTE_PATH_RE.search(href)
    if not m:
        return None
    qs = parse_qs(urlparse(href).query)
    return NoteRef(
        note_id=m.group(1),
        xsec_token=(qs.get("xsec_token") or [""])[0],
        xsec_source=(qs.get("xsec_source") or [""])[0],
    )


def note_url(ref: NoteRef, default_source: str = "pc_search") -> str:
    url = f"https://www.xiaohongshu.com/explore/{ref.note_id}"
    if ref.xsec_token:
        url += f"?xsec_token={ref.xsec_token}&xsec_source={ref.xsec_source or default_source}"
    return url


def public_note_url(note_id: str) -> str:
    return f"https://www.xiaohongshu.com/explore/{note_id}"


# ---------------------------------------------------------------- API JSON

def _first(d: dict, *keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def find_note_refs(obj) -> list[NoteRef]:
    """递归查找 JSON 中的笔记（有 24 位 ID 且带 xsec_token 的对象）。"""
    out: list[NoteRef] = []

    def walk(o):
        if isinstance(o, dict):
            nid = _first(o, "note_id", "noteId", "id")
            token = o.get("xsec_token") or o.get("xsecToken")
            if isinstance(nid, str) and NOTE_ID_RE.match(nid) and token:
                model_type = o.get("model_type")
                if model_type in (None, "note"):
                    card = o.get("note_card") or o.get("noteCard") or {}
                    interact = (
                        o.get("interact_info") or o.get("interactInfo")
                        or card.get("interact_info") or card.get("interactInfo") or {}
                    )
                    liked_raw = _first(interact, "liked_count", "likedCount")
                    ntype = _first(o, "type") or _first(card, "type") or ""
                    out.append(
                        NoteRef(
                            note_id=nid,
                            xsec_token=token,
                            title=_first(o, "display_title", "displayTitle", "title")
                            or _first(card, "display_title", "displayTitle", "title") or "",
                            liked=parse_count(liked_raw) if liked_raw is not None else None,
                            is_video=(ntype == "video"),
                        )
                    )
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(obj)
    return out


# ---------------------------------------------------------------- 详情页

_STATE_RE = re.compile(r"window\.__INITIAL_STATE__\s*=\s*(.*?)\s*;?\s*</script>", re.S)
_UNDEF_RE = re.compile(r"(?<=[:\[,])\s*undefined(?=\s*[,\]}])")


def extract_initial_state(html: str) -> dict | None:
    m = _STATE_RE.search(html or "")
    if not m:
        return None
    raw = _UNDEF_RE.sub("null", m.group(1))
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _unref(v):
    """Vue 的 ref 对象在序列化后可能是 {"_value": ...} / {"value": ...}。"""
    if isinstance(v, dict):
        for k in ("_rawValue", "_value", "value"):
            if k in v and isinstance(v[k], (dict, list)):
                return v[k]
    return v


def raw_note_from_state(state: dict | None, note_id: str | None) -> dict | None:
    if not state:
        return None
    note_state = _unref(state.get("note") or {})
    detail_map = _unref(note_state.get("noteDetailMap") or {})
    if not isinstance(detail_map, dict) or not detail_map:
        return None
    entry = detail_map.get(note_id) if note_id else None
    if entry is None:
        # 只有一条时直接取（手动短链接时可能不知道 ID）
        candidates = [v for k, v in detail_map.items() if NOTE_ID_RE.match(str(k))]
        entry = candidates[0] if len(candidates) == 1 else None
    if not isinstance(entry, dict):
        return None
    note = _unref(entry.get("note"))
    if isinstance(note, dict) and (note.get("noteId") or note.get("note_id") or note.get("imageList")):
        return note
    return None


def image_token(url: str) -> str | None:
    """从 CDN 地址提取图片 token，用于拼接原图地址。

    例: http://sns-webpic-qc.xhscdn.com/202403211626/c4fc.../110/0/01e5..._0.jpg!nd_dft_wlteh_webp_3
        -> 110/0/01e5..._0.jpg
    """
    try:
        path = urlparse(url).path
    except ValueError:
        return None
    parts = [p for p in path.split("/") if p]
    if len(parts) < 3:
        return None
    token = "/".join(parts[2:]).split("!")[0]
    return token or None


def _https(url: str) -> str:
    return "https://" + url[len("http://"):] if url.startswith("http://") else url


def image_candidates(img: dict, prefer_original: bool) -> list[str]:
    urls: list[str] = []
    default = img.get("urlDefault") or img.get("url_default") or img.get("url") or ""
    infos = img.get("infoList") or img.get("info_list") or []
    by_scene = {i.get("imageScene") or i.get("image_scene"): i.get("url") for i in infos if isinstance(i, dict)}
    if prefer_original and default:
        tok = image_token(default)
        if tok:
            urls.append(f"https://sns-img-bd.xhscdn.com/{tok}")
    for u in (default, by_scene.get("WB_DFT"), by_scene.get("WB_PRV"), img.get("urlPre")):
        if u:
            u = _https(u)
            if u not in urls:
                urls.append(u)
    return urls


def detail_from_raw(raw: dict, prefer_original: bool = False) -> NoteDetail:
    user = raw.get("user") or {}
    interact = raw.get("interactInfo") or raw.get("interact_info") or {}
    ts = raw.get("time") or raw.get("lastUpdateTime")
    published = None
    if isinstance(ts, (int, float)) and ts > 0:
        published = datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts)
    tags = []
    for t in raw.get("tagList") or raw.get("tag_list") or []:
        name = t.get("name") if isinstance(t, dict) else None
        if name and name not in tags:
            tags.append(name)
    images = [image_candidates(i, prefer_original) for i in (raw.get("imageList") or raw.get("image_list") or [])]
    return NoteDetail(
        note_id=raw.get("noteId") or raw.get("note_id") or "",
        title=(raw.get("title") or "").strip(),
        desc=(raw.get("desc") or "").strip(),
        note_type=raw.get("type") or "",
        tags=tags,
        author=user.get("nickname") or user.get("nickName") or "",
        author_id=user.get("userId") or user.get("user_id") or "",
        liked=parse_count(_first(interact, "likedCount", "liked_count")),
        collected=parse_count(_first(interact, "collectedCount", "collected_count")),
        comments=parse_count(_first(interact, "commentCount", "comment_count")),
        published_at=published,
        images=[c for c in images if c],
    )


def note_id_from_url(url: str) -> str | None:
    ref = ref_from_href(url)
    return ref.note_id if ref else None


# ---------------------------------------------------------------- 图片格式

def sniff_image_ext(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"mif1", b"msf1"):
            return "heic"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None
