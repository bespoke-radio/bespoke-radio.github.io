"""给已经发布的节目补上配乐（只做一次）：用网站上现有的人声音频重新混，字幕、章节、简介一起更新。

用法：python tools/remix_episodes.py site config.toml
已经有配乐的（episodes.json 里 music 为 true）会跳过。
"""
import json
import os
import shutil
import subprocess
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from radio import extras, music, site, tts  # noqa: E402


def vtt_cues(path):
    out = []
    raw = open(path, encoding="utf-8").read()
    f = lambda x: sum(float(q) * m for q, m in zip(x.strip().split(":"), (3600, 60, 1)))
    for blk in raw.split("\n\n"):
        ls = blk.strip().split("\n")
        for i, ln in enumerate(ls):
            if "-->" in ln:
                a, c = ln.split("-->")
                out.append((f(a), f(c), "".join(ls[i + 1:])))
    return out


def id3_chapters(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", path], capture_output=True, text=True)
    return sorted((float(c["start_time"]), c.get("tags", {}).get("title", "")) for c in json.loads(r.stdout or "{}").get("chapters", []))


def main():
    root, cfg_path = sys.argv[1], sys.argv[2]
    cfg = tomllib.load(open(cfg_path, "rb"))
    show = cfg["show"]
    sub = show.get("site_subdir", "").strip("/")
    site_dir = os.path.join(root, sub) if sub else root
    site_url = os.environ["SITE_URL"].rstrip("/") + (("/" + sub) if sub else "")
    out_dir = os.environ.get("OUT_DIR")  # 先写到别处检查，全部通过才替换
    tracks = music.ensure_tracks(os.environ.get("BGM_CACHE", "bgmcache"))
    if not tracks:
        sys.exit("拿不到配乐曲子")
    eps = site.load_episodes(site_dir)
    done = 0
    for e in eps:
        if not e.get("transcript"):
            continue
        mp3 = os.path.join(site_dir, e["audio"])
        vtt = os.path.join(site_dir, e["transcript"])
        voice_rel = f"voice/{e['id']}.mp3"
        voice = os.path.join(site_dir, voice_rel)
        vjson = os.path.splitext(voice)[0] + ".json"
        if e.get("voice") and os.path.exists(voice) and os.path.exists(vjson):
            # 已经存过人声原件：从原件重新混（不会在混过的音频上再混一次）
            d = json.load(open(vjson, encoding="utf-8"))
            cues, bounds = [tuple(c) for c in d["cues"]], [tuple(b) for b in d["bounds"]]
        elif e.get("music"):
            sys.exit(f"{e['id']} 已有配乐但找不到人声原件")
        else:
            os.makedirs(os.path.dirname(voice), exist_ok=True)
            # 去掉旧的章节标签再存成人声原件
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp3, "-map_metadata", "-1", "-map_chapters", "-1",
                            "-c", "copy", voice], check=True)
            cues, bounds = vtt_cues(vtt), id3_chapters(mp3)
            with open(vjson, "w", encoding="utf-8") as f:
                json.dump({"cues": cues, "bounds": bounds}, f, ensure_ascii=False)
        res = music.mix(voice, cues, bounds, tracks, show.get("language", "zh-CN"), mp3)
        if not res:
            sys.exit(f"{e['id']} 混音或检查没通过，整批都不发布")
        cues, chs, plan = res
        e["music_plan"] = plan
        extras.write_vtt(cues, vtt)
        e["seconds"] = tts.mp3_seconds(mp3)
        if chs:
            extras.embed_chapters(mp3, chs, e["seconds"], show.get("toc_label", "目录"))
        e["bytes"] = os.path.getsize(mp3)
        if music.CREDIT not in e.get("notes", ""):
            e["notes"] = (e.get("notes", "") + "\n\n" + music.CREDIT).strip()
        e["voice"], e["music"] = voice_rel, True
        done += 1
        print(f"完成 {e['id']}：{e['seconds']} 秒，{len(chs)} 章")
    with open(os.path.join(site_dir, "episodes.json"), "w", encoding="utf-8") as f:
        json.dump(eps, f, ensure_ascii=False, indent=1)
    site.write_feed(site_dir, site_url, show, eps)
    site.write_index(site_dir, site_url, show, eps)
    site.write_episode_pages(site_dir, eps, show)
    print(f"共配乐 {done} 期")


if __name__ == "__main__":
    main()
