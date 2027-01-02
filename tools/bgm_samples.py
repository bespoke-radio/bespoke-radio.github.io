"""背景音乐试听页：下载候选曲目，各截 30 秒，再做两段“开场音乐 + 说话时自动压低”的混音样例。

只在手动运行时用。曲目都是允许再分发的（CC BY 4.0 或 CC0）。
"""
import html, json, os, subprocess, sys, urllib.parse, urllib.request

UA = {"User-Agent": "radio/1.0"}
OUT = sys.argv[1]
SITE = sys.argv[2].rstrip("/")
KM_PAGE = "https://incompetech.com/music/royalty-free/music.html"

# (分类, 曲名, 一句话说明)；Kevin MacLeod 的曲目从官方曲目清单 pieces.json 里取地址
KM = [
    ("开场 / 明亮", "Carefree", "尤克里里和马林巴，轻快、让人安心，适合做片头。"),
    ("开场 / 明亮", "Inspired", "吉他和合成器，开阔、向上，片头或换段都行。"),
    ("平静", "Dreamer", "厚实的钢琴和弦加轻打击乐，适合垫在讲述下面。"),
    ("平静", "Meditation Impromptu 02", "纯钢琴，非常安静，没有任何突然的地方。"),
    ("好奇 / 神秘", "Dreamy Flashback", "竖琴和钟声的循环琶音，带一点悬念，适合讲谜题。"),
    ("紧张", "Crypto", "长笛和合成器，情绪低沉，紧张感可轻可重。"),
    ("紧张", "Lightless Dawn", "偏暗、偏神秘，适合讲争议或危机。"),
    ("结尾", "Peaceful Desolation", "从低沉慢慢打开，适合收尾。"),
]
CC0 = [
    ("平静", "Calm Track", "pmiller", "https://opengameart.org/content/calm-track",
     "https://opengameart.org/sites/default/files/calm_track.ogg", "缓慢变化的安静氛围音乐。"),
    ("平静", "Yoiyami Core Theme", "Yoiyami", "https://opengameart.org/content/yoiyami-core-theme-%E2%80%93-deep-blue-ambient-piano",
     "https://opengameart.org/sites/default/files/yoiyami_core_theme_0.wav", "钢琴加空灵铺底，带一点日式的风声。"),
]


def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120).read()


def ff(*a):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)


def clip(src, dst, start=0, dur=30):
    ff("-ss", str(start), "-t", str(dur), "-i", src, "-af", f"afade=t=in:d=1,afade=t=out:st={dur-3}:d=3",
       "-ac", "2", "-b:a", "128k", dst)


def mix(music, voice, dst, voice_sec=45, intro=5, tail=5, bed=0.3):
    """开场先放 intro 秒音乐；人声开始后音乐自动压低；人声结束后音乐回升再淡出。"""
    total = intro + voice_sec + tail
    end = intro + voice_sec
    # 开场满音量 → 说话前 1.5 秒降到垫底音量 → 说完后 1.5 秒升回来
    vol = (f"if(lt(t,{intro-1.5}),1,if(lt(t,{intro}),1-(1-{bed})*(t-{intro-1.5})/1.5,"
           f"if(lt(t,{end}),{bed},min(1,{bed}+(1-{bed})*(t-{end})/1.5))))")
    fc = (f"[1:a]atrim=0:{voice_sec},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,"
          f"adelay={intro*1000},apad=whole_dur={total},asplit=2[v1][v2];"
          f"[0:a]atrim=0:{total},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,volume='{vol}':eval=frame[m];"
          f"[m][v1]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=700[md];"
          f"[md][v2]amix=inputs=2:duration=first:normalize=0,afade=t=in:d=1,afade=t=out:st={total-4}:d=4[out]")
    ff("-i", music, "-i", voice, "-filter_complex", fc, "-map", "[out]", "-b:a", "96k", dst)


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, "_tmp")
    os.makedirs(tmp, exist_ok=True)
    pieces = {p["title"]: p for p in json.loads(get("https://incompetech.com/music/royalty-free/pieces.json"))}
    rows, files = [], {}
    for cat, title, note in KM:
        p = pieces[title]
        raw = os.path.join(tmp, p["filename"])
        with open(raw, "wb") as f:
            f.write(get(p["url"]))
        files[title] = raw
        fn = title.replace(" ", "_") + ".mp3"
        clip(raw, os.path.join(OUT, fn))
        rows.append((cat, title, "Kevin MacLeod", "CC BY 4.0", "要署名（播客里念一句，简介里也写）", KM_PAGE, note, fn, p["length"][3:]))
        print("完成", title)
    for cat, title, author, page, url, note in CC0:
        raw = os.path.join(tmp, os.path.basename(url))
        with open(raw, "wb") as f:
            f.write(get(url))
        files[title] = raw
        fn = title.replace(" ", "_") + ".mp3"
        clip(raw, os.path.join(OUT, fn), start=10)
        rows.append((cat, title, author, "CC0", "不用署名", page, note, fn, ""))
        print("完成", title)

    demos = []
    for name, music, voice, label in [
        ("demo-zh.mp3", "Dreamer", f"{SITE}/episodes/2027-01-02-0634.mp3", "中文：高频音那期的开头，配 Dreamer"),
        ("demo-ja.mp3", "Meditation Impromptu 02", f"{SITE}/ja/episodes/2027-01-02-1431.mp3", "日文：画画那期的开头，配 Meditation Impromptu 02"),
    ]:
        v = os.path.join(tmp, "voice-" + name)
        with open(v, "wb") as f:
            f.write(get(voice))
        mix(files[music], v, os.path.join(OUT, name))
        demos.append((label, name))
        print("完成", name)
    subprocess.run(["rm", "-rf", tmp], check=True)

    e = html.escape
    demo_html = "".join(f'<div class="v"><b>{e(l)}</b><audio controls preload="none" src="{e(n)}"></audio></div>' for l, n in demos)
    row_html = ""
    for cat in dict.fromkeys(r[0] for r in rows):
        row_html += f"<h3>{e(cat)}</h3>"
        for c, t, a, lic, cr, page, note, fn, ln in rows:
            if c != cat:
                continue
            row_html += (f'<div class="v"><b>{e(t)}</b> <span>{e(a)} · {e(lic)} · {e(cr)}'
                         + (f" · 全长 {e(ln)}" if ln else "") + f'</span><br>{e(note)} <a href="{e(page)}">来源</a>'
                         f'<audio controls preload="none" src="{e(fn)}"></audio></div>')
    credits = "".join(f"<li>“{e(t)}” Kevin MacLeod (incompetech.com)，Licensed under Creative Commons: By Attribution 4.0 License，http://creativecommons.org/licenses/by/4.0/</li>"
                      for _, t, _ in KM)
    page = f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>背景音乐试听</title>
<style>body{{font-family:sans-serif;max-width:680px;margin:2em auto;padding:0 1em;line-height:1.6}}
.v{{margin:1em 0}}.v span{{color:#666;font-size:.9em}}audio{{width:100%;margin-top:.3em}}h3{{margin-top:1.6em}}</style>
<h1>背景音乐试听</h1>
<h2>混音样例（约 1 分钟）</h2>
<p>开场先放 5 秒音乐，开始说话后音乐自动压低，说完后音乐回升再淡出。</p>
{demo_html}
<h2>候选曲目（每首截 30 秒）</h2>
{row_html}
<h2>音乐署名</h2><ul style="font-size:.85em;color:#555">{credits}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
