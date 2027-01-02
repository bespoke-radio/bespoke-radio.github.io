"""独听（Audience of One）：取新闻 → 写稿 → 念成 mp3 → 更新网站和播客 RSS。

用法（在仓库根目录）：
  python -m radio.main --site-dir site --site-url https://你的用户名.github.io/仓库名
  python -m radio.main --text-file 我的稿子.txt ...   # 直接念自己的稿子
  一天想发两期：放 input/日期-1.txt 和 input/日期-2.txt
  python -m radio.main --dry-run                      # 只写稿，不生成音频
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib
from datetime import datetime, timedelta

import json
import shutil

from . import extras, google_tts, music, news, site, tts, writer


def today_tokyo():
    return datetime.now(site.TOKYO)


def load_config(path: str) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def manual_scripts(args, d, input_dir: str = "input") -> list[tuple[str, str | None]]:
    """自己放的稿子：命令行指定的文件 > 环境变量 SCRIPT_TEXT > input/日期*.txt

    一天可以放好几份：input/日期.txt、input/日期-1.txt、input/日期-2.txt……
    有几份就生成几期，按文件名顺序排（日期.txt 排最前）。
    """
    if args.text_file:
        with open(args.text_file, encoding="utf-8") as f:
            return [(f.read(), args.text_file)]
    if os.environ.get("SCRIPT_TEXT", "").strip():
        return [(os.environ["SCRIPT_TEXT"], None)]
    day = f"{d:%Y-%m-%d}"
    paths = []
    if os.path.isdir(input_dir):
        for name in os.listdir(input_dir):
            stem, ext = os.path.splitext(name)
            if ext != ".txt":
                continue
            if stem == day:
                paths.append((0, name))
            elif stem.startswith(day + "-") and stem[len(day) + 1:].isdigit():
                paths.append((int(stem[len(day) + 1:]), name))
    texts = []
    for _, name in sorted(paths):
        with open(os.path.join(input_dir, name), encoding="utf-8") as f:
            t = f.read()
        if t.strip():
            texts.append((t, os.path.join(input_dir, name)))
    return texts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--site-dir", default="site")
    ap.add_argument("--site-url", default=os.environ.get("SITE_URL", "http://localhost:8000"))
    ap.add_argument("--text-file")
    ap.add_argument("--dry-run", action="store_true", help="只写稿子，不生成音频")
    args = ap.parse_args()

    cfg = load_config(args.config)
    show = cfg["show"]
    now = today_tokyo()
    d = now.date()
    # 另一种语言的节目放在网站的子目录里（例如 ja/），有自己的 feed
    sub = show.get("site_subdir", "").strip("/")
    if sub:
        args.site_dir = os.path.join(args.site_dir, sub)
        args.site_url = args.site_url.rstrip("/") + "/" + sub

    scripts = manual_scripts(args, d, show.get("input_dir", "input"))
    if not scripts and not show.get("auto_write", True):
        print("[main] 今天没有稿子，这个节目不自动写稿，跳过")
        return 0
    if scripts:
        print(f"[main] 使用自己放的稿子，共 {len(scripts)} 份")
        parts = []
        for t, path in scripts:
            t, meta = extras.parse_meta(t)
            title, body = writer.split_title(t, show.get("title_fallback", "{m}月{d}日的独听").format(m=d.month, d=d.day))
            # 同名的 .png/.jpg 就是这一期的封面，例如 input/2027-01-03-1.png
            cover = next((os.path.splitext(path)[0] + x for x in (".png", ".jpg") if path and os.path.exists(os.path.splitext(path)[0] + x)), None)
            parts.append((title, writer.clean_for_speech(body), meta, cover))
    else:
        items = news.fetch_all(cfg.get("feeds", []))
        title, body = writer.write_script(cfg, items, d)
        parts = [(title, body, {"notes": "", "links": []}, None)]

    # 同一天同一标题已经发布过（比如定时任务晚到、又手动补跑过）就跳过，避免重复
    if scripts and not args.text_file:
        done = {e.get("title") for e in site.load_episodes(args.site_dir)}
        skipped = [p for p in parts if f"{d.month}/{d.day} {p[0]}" in done]
        for p in skipped:
            print(f"[main] 已经发布过，跳过：{p[0]}")
        parts = [p for p in parts if p not in skipped]
        if not parts:
            return 0

    for title, body, *_ in parts:
        print(f"[main] 标题：{title}（{len(body)} 字）")
    if args.dry_run:
        for _, body, *_ in parts:
            print(body)
        return 0

    ep_dir = os.path.join(args.site_dir, "episodes")
    os.makedirs(ep_dir, exist_ok=True)
    v = cfg.get("voice", {})
    base_id = f"{now:%Y-%m-%d-%H%M}"  # 每次运行一个新编号，补跑也不会顶掉已有的节目
    first_audio, first_title = None, None
    many = len(parts) > 1
    # 配乐（魔王魂）：曲子在私有缓存里，拿不到就照常发布不带配乐的版本
    mcfg = cfg.get("music", {})
    tracks = music.ensure_tracks(os.environ.get("BGM_CACHE", "bgmcache")) if mcfg.get("enabled") else None
    for n, (title, body, meta, cover) in enumerate(parts, 1):
        ep_id = f"{base_id}-{n}" if many else base_id
        audio_rel, text_rel = f"episodes/{ep_id}.mp3", f"episodes/{ep_id}.txt"
        audio_path = os.path.join(args.site_dir, audio_rel)
        if v.get("engine", "edge") == "google":
            cues = google_tts.synthesize(body, audio_path, v["name"], v.get("language", "ja-JP"), float(v.get("rate", 1.0)))
        else:
            cues = tts.synthesize(body, audio_path, v.get("name", "zh-CN-XiaoxiaoNeural"), v.get("rate", "+0%"), v.get("pitch", "+0Hz"))
        bounds = extras.chapters_from_cues(cues, show.get("opening_label", "开场")) if cues else []
        mixed = False
        if tracks and cues:
            # 人声原件留在 voice/ 下，以后调整配乐时可以重新混，不用重新念
            voice_rel = f"voice/{ep_id}.mp3"
            voice_path = os.path.join(args.site_dir, voice_rel)
            os.makedirs(os.path.dirname(voice_path), exist_ok=True)
            shutil.move(audio_path, voice_path)
            with open(os.path.splitext(voice_path)[0] + ".json", "w", encoding="utf-8") as f:
                json.dump({"cues": cues, "bounds": bounds}, f, ensure_ascii=False)
            res = music.mix(voice_path, cues, bounds, tracks, show.get("language", "zh-CN"), audio_path)
            if res:
                cues, bounds, _plan = res
                mixed = True
                print("[main] 已配乐")
            else:
                shutil.copyfile(voice_path, audio_path)
        seconds = tts.mp3_seconds(audio_path)  # 在写章节之前算，章节信息会让文件稍微变大
        with open(os.path.join(args.site_dir, text_rel), "w", encoding="utf-8") as f:
            f.write(f"{title}\n\n{body}\n")
        # 第 1 期的发布时间最新，在播客里排最上面；后面的每期早 1 分钟
        published = (now - timedelta(minutes=n - 1)).replace(microsecond=0)
        ep = {
            "id": ep_id,
            "date": f"{d:%Y-%m-%d}",
            "title": f"{d.month}/{d.day} {title}",
            "summary": body[:120].replace("\n", " ") + "…",
            "notes": extras.notes_text(meta, "", show.get("links_label", "相关链接")),
            "audio": audio_rel,
            "text": text_rel,
            "seconds": seconds,
            "published": published.isoformat(),
        }
        if mixed:
            ep["notes"] = (ep["notes"] + "\n\n" + music.CREDIT).strip()
            ep["voice"], ep["music"] = voice_rel, True
        if cues:
            vtt_rel = f"episodes/{ep_id}.vtt"
            extras.write_vtt(cues, os.path.join(args.site_dir, vtt_rel))
            ep["transcript"], ep["page"] = vtt_rel, f"episodes/{ep_id}.html"
            chs = bounds
            if chs and extras.embed_chapters(audio_path, chs, seconds, show.get("toc_label", "目录")):
                print(f"[main] 写入 {len(chs)} 个章节")
        img = extras.copy_cover(cover, args.site_dir, ep_id)
        if img:
            ep["image"] = img
        if not ep["notes"]:
            del ep["notes"]
        ep["bytes"] = os.path.getsize(audio_path)
        eps = site.build(args.site_dir, args.site_url, show, ep)
        print(f"[main] 完成：{audio_rel}（约 {ep['seconds'] // 60} 分 {ep['seconds'] % 60} 秒），网站共 {len(eps)} 期")
        if first_audio is None:
            first_audio, first_title = audio_path, ep["title"]

    # 给 GitHub Actions 的后续步骤用（Telegram 只发第 1 期）
    out = os.environ.get("GITHUB_OUTPUT")
    if out and first_audio:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"audio={first_audio}\ntitle={first_title}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
