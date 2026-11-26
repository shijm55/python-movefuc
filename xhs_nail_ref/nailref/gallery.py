"""生成本地参考库网页 data/gallery.html（双击即可用浏览器打开）。"""
from __future__ import annotations

import json
from datetime import datetime

from .config import Config
from .db import DB
from .parse import public_note_url


def build_gallery(cfg: Config, db: DB) -> None:
    rows = db.gallery_rows()
    notes = []
    for r in rows:
        notes.append({
            "id": r["note_id"],
            "title": r["title"] or "",
            "desc": r["desc"] or "",
            "tags": r["tags"],
            "author": r["author"] or "",
            "liked": r["liked"] or 0,
            "collected": r["collected"] or 0,
            "comments": r["comments"] or 0,
            "published": r["published_at"] or "",
            "fetched": r["fetched_at"],
            "source": r["source"],
            "sourceDetail": r["source_detail"] or "",
            "url": public_note_url(r["note_id"]),
            "images": r["images"],
            "ai": r["ai"],
        })
    payload = json.dumps({"notes": notes, "generated": datetime.now().strftime("%Y-%m-%d %H:%M")},
                         ensure_ascii=False).replace("</", "<\\/")
    cfg.gallery_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.gallery_path.write_text(TEMPLATE.replace("/*__DATA__*/null", payload), encoding="utf-8")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>美甲参考库</title>
<style>
:root {
  --bg: #faf8f7; --panel: #ffffff; --text: #2b2523; --muted: #8a7f7b; --line: #ece6e3;
  --accent: #d0567a; --accent-soft: #fbe9ef; --shadow: 0 1px 3px rgba(40,20,20,.08), 0 4px 14px rgba(40,20,20,.05);
}
@media (prefers-color-scheme: dark) {
  :root { --bg: #171414; --panel: #221e1e; --text: #f1eceb; --muted: #a39a97; --line: #353030;
          --accent: #f07ea0; --accent-soft: #3a2630; --shadow: 0 1px 3px rgba(0,0,0,.4); }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
       font: 14px/1.6 -apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", "Hiragino Sans", sans-serif; }
header { position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--bg) 92%, transparent);
         backdrop-filter: blur(8px); border-bottom: 1px solid var(--line); }
.bar { max-width: 1500px; margin: 0 auto; padding: 12px 16px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
h1 { font-size: 18px; margin: 0 12px 0 0; letter-spacing: .02em; }
h1 small { font-weight: normal; color: var(--muted); font-size: 12px; margin-left: 6px; }
input, select { font: inherit; color: var(--text); background: var(--panel); border: 1px solid var(--line);
                border-radius: 8px; padding: 6px 10px; }
input[type=search] { min-width: 200px; flex: 1 1 200px; max-width: 320px; }
input:focus, select:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
.count { color: var(--muted); margin-left: auto; font-size: 13px; }
main { max-width: 1500px; margin: 0 auto; padding: 16px; }
.grid { column-width: 230px; column-gap: 14px; }
.card { break-inside: avoid; margin: 0 0 14px; background: var(--panel); border-radius: 12px; overflow: hidden;
        box-shadow: var(--shadow); cursor: pointer; transition: transform .15s; }
.card:hover { transform: translateY(-2px); }
.thumb { position: relative; background: var(--line); }
.thumb img { display: block; width: 100%; height: auto; min-height: 120px; }
.badge { position: absolute; right: 8px; top: 8px; background: rgba(0,0,0,.55); color: #fff; font-size: 12px;
         border-radius: 10px; padding: 0 8px; }
.src { position: absolute; left: 8px; top: 8px; color: #fff; font-size: 11px; border-radius: 10px; padding: 0 8px; background: rgba(0,0,0,.45); }
.info { padding: 8px 10px 10px; }
.title { font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.meta { color: var(--muted); font-size: 12px; display: flex; flex-wrap: wrap; gap: 0 10px; margin-top: 4px; }
.meta span { white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
.chip { background: var(--accent-soft); color: var(--accent); border-radius: 10px; padding: 0 8px; font-size: 12px; }
.empty { text-align: center; color: var(--muted); padding: 80px 16px; }
/* 详情弹窗 */
.modal { position: fixed; inset: 0; background: rgba(10,6,6,.78); display: none; z-index: 20; }
.modal.open { display: flex; }
.mbox { margin: auto; width: min(1200px, 96vw); height: min(860px, 94vh); background: var(--panel); border-radius: 14px;
        display: grid; grid-template-columns: minmax(0, 1fr) 340px; overflow: hidden; }
.viewer { position: relative; background: #000; display: flex; flex-direction: column; min-height: 0; }
.viewer .main { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; }
.viewer .main img { max-width: 100%; max-height: 100%; object-fit: contain; }
.nav { position: absolute; top: 45%; border: 0; background: rgba(255,255,255,.18); color: #fff; width: 40px; height: 40px;
       border-radius: 50%; font-size: 20px; cursor: pointer; }
.nav:hover { background: rgba(255,255,255,.35); }
.prev { left: 10px; } .next { right: 10px; }
.strip { display: flex; gap: 6px; padding: 8px; overflow-x: auto; background: #111; }
.strip img { height: 64px; width: 64px; object-fit: cover; border-radius: 6px; opacity: .55; cursor: pointer; flex: none; }
.strip img.on { opacity: 1; outline: 2px solid var(--accent); }
.side { padding: 18px; overflow-y: auto; }
.side h2 { font-size: 17px; margin: 0 28px 8px 0; }
.side .desc { white-space: pre-wrap; word-break: break-word; margin: 10px 0; }
.side dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; color: var(--muted); font-size: 13px; margin: 12px 0; }
.side dd { margin: 0; color: var(--text); word-break: break-all; }
.side a.btn { display: inline-block; background: var(--accent); color: #fff; text-decoration: none; padding: 6px 14px;
              border-radius: 8px; margin-top: 8px; }
.ai { border-top: 1px solid var(--line); margin-top: 14px; padding-top: 12px; }
.ai h3 { font-size: 14px; margin: 0 0 6px; }
.close { position: absolute; right: 14px; top: 10px; background: none; border: 0; font-size: 26px; color: var(--muted); cursor: pointer; }
@media (max-width: 800px) {
  .mbox { grid-template-columns: 1fr; grid-template-rows: 55% 45%; height: 96vh; }
  .grid { column-width: 160px; column-gap: 10px; }
  input[type=search] { max-width: none; }
}
</style>
</head>
<body>
<header>
  <div class="bar">
    <h1>美甲参考库<small id="gen"></small></h1>
    <input type="search" id="q" placeholder="搜索标题、正文、标签、关键词…">
    <select id="src">
      <option value="">全部来源</option>
      <option value="board">A 收藏专辑</option>
      <option value="search">B 关键词</option>
      <option value="link">手动链接</option>
    </select>
    <select id="kw"><option value="">全部关键词</option></select>
    <select id="cat" hidden><option value="">全部分类</option></select>
    <select id="period">
      <option value="">全部时间</option>
      <option value="1">今天采集</option>
      <option value="7">最近 7 天</option>
      <option value="30">最近 30 天</option>
    </select>
    <select id="sort">
      <option value="fetched">按采集时间</option>
      <option value="liked">按点赞数</option>
      <option value="collected">按收藏数</option>
      <option value="published">按发布时间</option>
    </select>
    <span class="count" id="count"></span>
  </div>
</header>
<main>
  <div class="grid" id="grid"></div>
  <div class="empty" id="empty" hidden>还没有符合条件的作品。</div>
</main>

<div class="modal" id="modal">
  <div class="mbox">
    <div class="viewer">
      <div class="main"><img id="big" alt=""></div>
      <button class="nav prev" id="prev" aria-label="上一张">‹</button>
      <button class="nav next" id="next" aria-label="下一张">›</button>
      <div class="strip" id="strip"></div>
    </div>
    <div class="side" style="position:relative">
      <button class="close" id="close" aria-label="关闭">×</button>
      <div id="detail"></div>
    </div>
  </div>
</div>

<script>
const DATA = /*__DATA__*/null;
const SRC = { board: "A 收藏专辑", search: "B 关键词", link: "手动链接" };
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtNum = n => n >= 10000 ? (n / 10000).toFixed(1).replace(/\.0$/, "") + "万" : String(n);
const day = s => (s || "").slice(0, 10);

// AI 分类（第二期）：note.ai = { categories: {维度: [标签...]}, description_ja: "..." }
function aiTags(n) {
  const c = n.ai && n.ai.categories;
  if (!c) return [];
  return Object.values(c).flat().filter(Boolean);
}

const notes = DATA.notes;
$("gen").textContent = "更新于 " + DATA.generated;
for (const k of [...new Set(notes.filter(n => n.source === "search").map(n => n.sourceDetail))].sort()) {
  $("kw").insertAdjacentHTML("beforeend", `<option>${esc(k)}</option>`);
}
const cats = [...new Set(notes.flatMap(aiTags))].sort();
if (cats.length) {
  $("cat").hidden = false;
  for (const c of cats) $("cat").insertAdjacentHTML("beforeend", `<option>${esc(c)}</option>`);
}

let shown = [];
function render() {
  const q = $("q").value.trim().toLowerCase();
  const src = $("src").value, kw = $("kw").value, cat = $("cat").value, period = +$("period").value, sort = $("sort").value;
  const since = period ? new Date(Date.now() - (period - 1) * 864e5).toISOString().slice(0, 10) : "";
  shown = notes.filter(n => {
    if (src && n.source !== src) return false;
    if (kw && n.sourceDetail !== kw) return false;
    if (cat && !aiTags(n).includes(cat)) return false;
    if (since && day(n.fetched) < since) return false;
    if (q) {
      const hay = [n.title, n.desc, n.tags.join(" "), n.sourceDetail, n.author, aiTags(n).join(" "),
                   n.ai && n.ai.description_ja].join(" ").toLowerCase();
      if (!q.split(/\s+/).every(w => hay.includes(w))) return false;
    }
    return true;
  });
  shown.sort((a, b) => sort === "fetched" || sort === "published"
    ? String(b[sort]).localeCompare(String(a[sort])) : b[sort] - a[sort]);
  $("count").textContent = `${shown.length} / ${notes.length} 条`;
  $("empty").hidden = shown.length > 0;
  $("grid").innerHTML = shown.map((n, i) => `
    <div class="card" data-i="${i}">
      <div class="thumb">
        <img loading="lazy" src="${esc(n.images[0])}" alt="${esc(n.title)}">
        <span class="src">${esc(n.source === "search" ? n.sourceDetail : SRC[n.source] || n.source)}</span>
        ${n.images.length > 1 ? `<span class="badge">${n.images.length} 张</span>` : ""}
      </div>
      <div class="info">
        <div class="title">${esc(n.title || "（无标题）")}</div>
        <div class="meta"><span>♥ ${fmtNum(n.liked)}</span><span>★ ${fmtNum(n.collected)}</span><span>${day(n.published) || day(n.fetched)}</span></div>
        ${aiTags(n).length ? `<div class="chips">${aiTags(n).slice(0, 4).map(t => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : ""}
      </div>
    </div>`).join("");
}

let cur = null, idx = 0;
function openNote(n) {
  cur = n; idx = 0;
  $("strip").innerHTML = n.images.map((src, i) => `<img src="${esc(src)}" data-k="${i}" alt="">`).join("");
  const ai = n.ai ? `<div class="ai"><h3>AI 分析</h3>
      ${aiTags(n).length ? `<div class="chips">${aiTags(n).map(t => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : ""}
      ${n.ai.description_ja ? `<p class="desc" lang="ja">${esc(n.ai.description_ja)}</p>` : ""}</div>` : "";
  $("detail").innerHTML = `
    <h2>${esc(n.title || "（无标题）")}</h2>
    ${n.tags.length ? `<div class="chips">${n.tags.map(t => `<span class="chip">#${esc(t)}</span>`).join("")}</div>` : ""}
    <div class="desc">${esc(n.desc)}</div>
    <dl>
      <dt>点赞</dt><dd>${n.liked.toLocaleString()}</dd>
      <dt>收藏</dt><dd>${n.collected.toLocaleString()}</dd>
      <dt>评论</dt><dd>${n.comments.toLocaleString()}</dd>
      <dt>作者</dt><dd>${esc(n.author)}</dd>
      <dt>发布</dt><dd>${esc(n.published.replace("T", " ").slice(0, 16)) || "-"}</dd>
      <dt>采集</dt><dd>${esc(n.fetched.replace("T", " ").slice(0, 16))}</dd>
      <dt>来源</dt><dd>${esc(SRC[n.source] || n.source)}${n.source === "search" ? "：" + esc(n.sourceDetail) : ""}</dd>
    </dl>
    <a class="btn" href="${esc(n.url)}" target="_blank" rel="noopener">在小红书打开</a>
    ${ai}`;
  show(0);
  $("modal").classList.add("open");
}
function show(k) {
  if (!cur) return;
  idx = (k + cur.images.length) % cur.images.length;
  $("big").src = cur.images[idx];
  document.querySelectorAll("#strip img").forEach((im, i) => im.classList.toggle("on", i === idx));
  const multi = cur.images.length > 1;
  $("prev").hidden = $("next").hidden = !multi;
  $("strip").hidden = !multi;
}
function closeModal() { $("modal").classList.remove("open"); cur = null; }

$("grid").addEventListener("click", e => { const c = e.target.closest(".card"); if (c) openNote(shown[+c.dataset.i]); });
$("strip").addEventListener("click", e => { if (e.target.dataset.k) show(+e.target.dataset.k); });
$("prev").onclick = () => show(idx - 1);
$("next").onclick = () => show(idx + 1);
$("close").onclick = closeModal;
$("modal").addEventListener("click", e => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", e => {
  if (!cur) return;
  if (e.key === "Escape") closeModal();
  if (e.key === "ArrowLeft") show(idx - 1);
  if (e.key === "ArrowRight") show(idx + 1);
});
for (const id of ["q", "src", "kw", "cat", "period", "sort"]) $(id).addEventListener("input", render);
render();
</script>
</body>
</html>
"""
