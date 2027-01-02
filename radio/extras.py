"""每期的附加信息：简介、相关链接、章节、同步文字稿（VTT）、单期封面。"""

from __future__ import annotations

import os
import re
import shutil

CN_NUM = "一二三四五六七八九十"
HEAD_RE = re.compile(rf"^\s*(开场|第[{CN_NUM}]+段|结尾|オープニング|第[{CN_NUM}0-9０-９]+部|エンディング)[：:]?\s*(.*)$")
META_NOTES = ("简介：", "简介:", "概要：", "概要:")
META_LINK = ("链接：", "链接:", "リンク：", "リンク:")


def parse_meta(text: str) -> tuple[str, dict]:
    """从稿子里取出“简介：”和“链接：名称｜网址”这两种行（这些行不会被念出来）。"""
    notes, links, keep = "", [], []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(META_NOTES):
            notes = re.sub(r"^[^：:]+[：:]", "", s).strip()
        elif s.startswith(META_LINK):
            body = re.sub(r"^[^：:]+[：:]", "", s).strip()
            name, _, url = body.partition("｜") if "｜" in body else body.partition("|")
            if url.strip().startswith("https://"):
                links.append((name.strip(), url.strip()))
        else:
            keep.append(line)
    return "\n".join(keep), {"notes": notes, "links": links}


def notes_text(meta: dict, fallback: str, label: str = "相关链接") -> str:
    text = meta.get("notes") or fallback
    if meta.get("links"):
        text += f"\n\n{label}：\n" + "\n".join(f"{n}：{u}" for n, u in meta["links"])
    return text.strip()


def _ts(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"


def write_vtt(cues: list[tuple[float, float, str]], path: str) -> None:
    cues = [c for c in cues if c[1] > c[0]]  # 不念的小标题只用来做章节，不放进文字稿
    lines = ["WEBVTT", ""]
    for i, (a, b, t) in enumerate(cues, 1):
        nxt = cues[i][0] if i < len(cues) else b
        lines += [str(i), f"{_ts(a)} --> {_ts(max(b, nxt))}", t.strip(), ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def chapters_from_cues(cues: list[tuple[float, float, str]], opening: str = "开场") -> list[tuple[float, str]]:
    """把“第一段：……”“结尾：……”这样的小标题当成章节。"""
    chs = []
    for a, _, t in cues:
        m = HEAD_RE.match(t)
        if m:
            name = m.group(2).strip().rstrip("。.") or m.group(1)
            chs.append((max(0.0, a - 0.3), name))
    if chs and chs[0][0] > 1:
        chs.insert(0, (0.0, opening))
    return chs if len(chs) >= 2 else []


def embed_chapters(mp3: str, chapters: list[tuple[float, str]], total_sec: float, toc: str = "目录") -> bool:
    """把章节写进 mp3（ID3 CHAP/CTOC），Apple Podcasts 等 App 能跳章。"""
    try:
        from mutagen.id3 import CHAP, CTOC, ID3, TIT2, CTOCFlags, ID3NoHeaderError
    except ImportError:
        print("[extras] 没装 mutagen，跳过章节")
        return False
    try:
        try:
            tags = ID3(mp3)
        except ID3NoHeaderError:
            tags = ID3()
        ids = [f"chp{i}" for i in range(len(chapters))]
        tags.add(CTOC(element_id="toc", flags=CTOCFlags.TOP_LEVEL | CTOCFlags.ORDERED,
                      child_element_ids=ids, sub_frames=[TIT2(text=[toc])]))
        for i, (st, name) in enumerate(chapters):
            en = chapters[i + 1][0] if i + 1 < len(chapters) else total_sec
            tags.add(CHAP(element_id=ids[i], start_time=int(st * 1000), end_time=int(en * 1000),
                          start_offset=0xFFFFFFFF, end_offset=0xFFFFFFFF, sub_frames=[TIT2(text=[name])]))
        tags.save(mp3, v2_version=3)
        return True
    except Exception as e:  # 章节失败不影响出节目
        print(f"[extras] 写章节失败：{e}")
        return False


def copy_cover(src: str | None, site_dir: str, ep_id: str) -> str | None:
    if src and os.path.exists(src):
        rel = f"episodes/{ep_id}-cover{os.path.splitext(src)[1].lower()}"
        shutil.copyfile(src, os.path.join(site_dir, rel))
        return rel
    return None
