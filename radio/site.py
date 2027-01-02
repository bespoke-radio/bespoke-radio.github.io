"""生成 GitHub Pages 用的网站：播客 RSS（feed.xml）、网页播放器（index.html）和封面。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import zlib
from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape
from zoneinfo import ZoneInfo

TOKYO = ZoneInfo("Asia/Tokyo")

# 网页和 feed 里固定的几句话（按节目语言换）
LABELS = {
    "zh": {"html": "zh-CN", "synced": "同步文字稿", "text": "文字稿", "feed": "播客订阅地址", "back": "← 返回"},
    "ja": {"html": "ja", "synced": "同期テキスト", "text": "テキスト", "feed": "ポッドキャストの購読URL", "back": "← 戻る"},
}


def labels(show: dict) -> dict:
    return LABELS.get(show.get("language", "zh-cn")[:2].lower(), LABELS["zh"])


def _png(path: str, size: int = 1400) -> None:
    """画一张简单的渐变色封面（Apple 播客要求 1400～3000 像素的正方形图）。"""
    rows = []
    for y in range(size):
        t = y / (size - 1)
        r, g, b = int(255 - 40 * t), int(170 - 90 * t), int(60 + 60 * t)
        rows.append(b"\x00" + bytes((r, g, b)) * size)
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", raw))
        f.write(chunk(b"IEND", b""))


def load_episodes(site_dir: str) -> list[dict]:
    p = os.path.join(site_dir, "episodes.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return []


def add_episode(site_dir: str, ep: dict, keep: int) -> list[dict]:
    # 每期用自己的编号（日期+时间），同一天可以有好几期，不会互相覆盖
    eps = [e for e in load_episodes(site_dir) if e.get("id", e["date"]) != ep["id"]]
    if "number" not in ep:  # 节目编号：接着已有的最大编号往下排，删旧节目也不会重排
        ep["number"] = max((e.get("number", 0) for e in eps), default=0) + 1
    eps.append(ep)
    eps.sort(key=lambda e: e["published"], reverse=True)
    for old in eps[keep:]:  # 删掉太旧的
        for k in ("audio", "text", "image", "transcript", "page", "voice"):
            fp = os.path.join(site_dir, old.get(k, ""))
            if old.get(k) and os.path.exists(fp):
                os.remove(fp)
    eps = eps[:keep]
    with open(os.path.join(site_dir, "episodes.json"), "w", encoding="utf-8") as f:
        json.dump(eps, f, ensure_ascii=False, indent=1)
    return eps


def _dur(sec: int) -> str:
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _rfc822(iso: str) -> str:
    # 播客 App 最常见的写法：UTC 时间加 GMT，例如 Thu, 31 Dec 2026 07:25:58 GMT
    return format_datetime(datetime.fromisoformat(iso).astimezone(timezone.utc), usegmt=True)


def _cover_version(site_dir: str) -> str:
    with open(os.path.join(site_dir, "cover.png"), "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()[:8]


def write_feed(site_dir: str, site_url: str, show: dict, eps: list[dict]) -> None:
    base = site_url.rstrip("/")
    lb, lang = labels(show), show.get("language", "zh-cn")
    cover = f"{base}/cover.png?v={_cover_version(site_dir)}"  # 换封面后让 App 重新下载
    items = []
    for e in eps:
        pub = _rfc822(e["published"])
        guid = e.get("guid") or f"{base}/{e['date']}-{e['published'].replace(':', '').replace('-', '')[:15]}"
        desc = e.get("notes") or e.get("summary", "")  # 有单期简介就用简介
        image = f'\n   <itunes:image href="{escape(base)}/{escape(e["image"])}"/>' if e.get("image") else ""
        if e.get("transcript"):
            image += f'\n   <podcast:transcript url="{escape(base)}/{escape(e["transcript"])}" type="text/vtt" language="{escape(lang)}"/>'
        if e.get("number"):
            image += f'\n   <itunes:episode>{int(e["number"])}</itunes:episode>\n   <itunes:episodeType>full</itunes:episodeType>'
        if e.get("page"):
            desc = f"{desc}\n\n{lb['synced']}：{base}/{e['page']}"
        items.append(f"""  <item>
   <title>{escape(e['title'])}</title>
   <description>{escape(desc)}</description>
   <pubDate>{pub}</pubDate>
   <guid isPermaLink="false">{escape(guid)}</guid>
   <enclosure url="{escape(base)}/{e['audio']}" length="{e['bytes']}" type="audio/mpeg"/>
   <itunes:duration>{_dur(e['seconds'])}</itunes:duration>
   <itunes:explicit>false</itunes:explicit>{image}
  </item>""")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:podcast="https://podcastindex.org/namespace/1.0">
 <channel>
  <title>{escape(show['title'])}</title>
  <link>{escape(base)}/</link>
  <atom:link href="{escape(base)}/feed.xml" rel="self" type="application/rss+xml"/>
  <description>{escape(show['description'])}</description>
  <language>{escape(show.get('language', 'zh-cn'))}</language>
  <itunes:author>{escape(show.get('author', show['title']))}</itunes:author>
  <itunes:image href="{escape(cover)}"/>
  <image><url>{escape(cover)}</url><title>{escape(show['title'])}</title><link>{escape(base)}/</link></image>
  <lastBuildDate>{_rfc822(datetime.now(timezone.utc).isoformat())}</lastBuildDate>
  <itunes:category text="Technology"/>
  <itunes:explicit>false</itunes:explicit>
  <itunes:block>Yes</itunes:block>
{chr(10).join(items)}
 </channel>
</rss>
"""
    with open(os.path.join(site_dir, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(xml)


def write_index(site_dir: str, site_url: str, show: dict, eps: list[dict]) -> None:
    base = site_url.rstrip("/")
    lb = labels(show)
    rows = []
    for e in eps:
        rows.append(
            f'<li><h2>{escape(e["date"])}　{escape(e["title"])}</h2>'
            f'<audio controls preload="none" src="{escape(e["audio"])}"></audio>'
            + (f' <a href="{escape(e["page"])}">{lb["synced"]}</a>' if e.get("page") else f' <a href="{escape(e["text"])}">{lb["text"]}</a>')
            + '</li>'
        )
    # 另一种语言的版本（中文首页 ↔ 日文首页）
    other = (f'<p><a href="{escape(show["other_url"])}">{escape(show["other_label"])}</a></p>\n'
             if show.get("other_url") and show.get("other_label") else "")
    page = f"""<!doctype html>
<html lang="{lb['html']}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{escape(show['title'])}</title>
<link rel="alternate" type="application/rss+xml" href="feed.xml">
<link rel="apple-touch-icon" href="cover.png?v={_cover_version(site_dir)}">
<style>body{{font-family:system-ui,sans-serif;max-width:640px;margin:2em auto;padding:0 1em}}
li{{list-style:none;margin:1.5em 0}}audio{{width:100%}}h2{{font-size:1.05em}}code{{word-break:break-all}}</style>
</head><body>
<img src="cover.png?v={_cover_version(site_dir)}" alt="" style="width:160px;border-radius:12px">
<h1>{escape(show['title'])}</h1>
<p>{escape(show['description'])}</p>
<p>{lb["feed"]}：<code>{escape(base)}/feed.xml</code></p>
{other}<ul>
{chr(10).join(rows)}
</ul>
</body></html>
"""
    with open(os.path.join(site_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


EP_PAGE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:680px;margin:0 auto;padding:0 1em 4em;line-height:1.7}}
.bar{{position:sticky;top:0;background:#fff;padding:.8em 0;border-bottom:1px solid #ddd}}audio{{width:100%}}
p.c{{margin:.35em 0;padding:.15em .4em;border-radius:6px;cursor:pointer;color:#555}}
p.c.on{{background:#ffe9b8;color:#000}}</style></head><body>
<div class="bar"><a href="../index.html">{back}</a><h1 style="font-size:1.1em">{title}</h1>
<audio id="a" controls preload="metadata" src="{audio}"></audio></div>
<div id="t"></div>
<script>
const a=document.getElementById('a'),box=document.getElementById('t');
function sec(s){{const p=s.split(':');return (+p[0])*3600+(+p[1])*60+parseFloat(p[2]);}}
fetch('{vtt}').then(r=>r.text()).then(v=>{{
  const cues=[];v.split(/\\n\\n+/).forEach(b=>{{const l=b.trim().split('\\n');const i=l.findIndex(x=>x.includes('-->'));
    if(i<0)return;const [s,e]=l[i].split('-->').map(x=>sec(x.trim()));cues.push({{s,e,t:l.slice(i+1).join(' ')}});}});
  cues.forEach((c,i)=>{{const p=document.createElement('p');p.className='c';p.textContent=c.t;
    p.onclick=()=>{{a.currentTime=c.s+0.01;a.play();}};box.appendChild(p);c.el=p;}});
  let cur=-1;a.addEventListener('timeupdate',()=>{{const t=a.currentTime;
    const i=cues.findIndex(c=>t>=c.s&&t<c.e);if(i!==cur){{if(cur>=0)cues[cur].el.classList.remove('on');
    if(i>=0){{cues[i].el.classList.add('on');cues[i].el.scrollIntoView({{block:'center',behavior:'smooth'}});}}cur=i;}}}});
}});
</script></body></html>
"""


def write_episode_pages(site_dir: str, eps: list[dict], show: dict | None = None) -> None:
    lb = labels(show or {})
    for e in eps:
        if not (e.get("transcript") and e.get("page")):
            continue
        html = EP_PAGE.format(lang=lb["html"], back=lb["back"], title=escape(e["title"]), audio=escape(os.path.basename(e["audio"])),
                              vtt=escape(os.path.basename(e["transcript"])))
        with open(os.path.join(site_dir, e["page"]), "w", encoding="utf-8") as f:
            f.write(html)


def build(site_dir: str, site_url: str, show: dict, ep: dict) -> list[dict]:
    os.makedirs(os.path.join(site_dir, "episodes"), exist_ok=True)
    cover = os.path.join(site_dir, "cover.png")
    src = show.get("cover", os.path.join("assets", "cover.png"))
    if os.path.exists(src):
        shutil.copyfile(src, cover)  # 用仓库里自己的封面
    elif not os.path.exists(cover):
        _png(cover)
    open(os.path.join(site_dir, ".nojekyll"), "w").close()
    eps = add_episode(site_dir, ep, int(show.get("keep_episodes", 14)))
    write_feed(site_dir, site_url, show, eps)
    write_index(site_dir, site_url, show, eps)
    write_episode_pages(site_dir, eps, show)
    return eps
