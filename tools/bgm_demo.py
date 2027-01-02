"""用魔王魂的曲子做混音样例：开场通常版 → 说话时ループ版垫底并自动压低 → 结尾通常版收尾淡出。

原曲只在运行时下载、用完即删，不放进仓库，页面上只放混好的样例（魔王魂规约禁止再分发原曲）。
魔王魂每天最多下载 5 首，所以这里正好下载 5 个文件。
"""
import html, os, re, subprocess, sys, urllib.request

UA = {"User-Agent": "radio/1.0"}
OUT, SITE = sys.argv[1], sys.argv[2].rstrip("/")


def get(u, ref=None):
    h = dict(UA)
    if ref:
        h["Referer"] = ref
    return urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=120).read()


def mp3_links(page):
    """从曲目页面上读出 mp3 下载链接（不自己拼地址）。"""
    h = get(page).decode("utf-8", "replace")
    links = sorted(set("https://maou.audio" + m if m.startswith("/") else m
                       for m in re.findall(r'(?:https://maou\.audio)?/dl/[^"\'<> ]+?\.mp3', h)))
    if not links:
        i = h.find(".mp3")
        print("NOLINK", page, len(h), h[max(0, i - 300):i + 100] if i >= 0 else h[:500])
    normal = [u for u in links if "/maou_bgm_" in u]
    loop = [u for u in links if "/maou_loop_" in u]
    return (normal[0] if normal else None), (loop[0] if loop else None)


def ff(*a):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)


def make(opening, bed, ending, voice, dst, voice_sec=45, lead=6.0, xf=1.5, end_len=12, bedvol=0.28):
    o_len = lead + 1.0
    b_len = lead + voice_sec - (o_len - xf) + xf  # 让结尾曲正好在说话结束时进来
    end_t = lead + voice_sec
    total = o_len + b_len - xf + end_len - xf
    vol = (f"if(lt(t,{lead-1.5}),1,if(lt(t,{lead}),1-(1-{bedvol})*(t-{lead-1.5})/1.5,"
           f"if(lt(t,{end_t}),{bedvol},min(1,{bedvol}+(1-{bedvol})*(t-{end_t})/1.5))))")
    fc = (f"[0:a]atrim=0:{o_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono[o];"
          f"[1:a]atrim=0:{b_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono[b];"
          f"[2:a]atrim=0:{end_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono[e];"
          f"[o][b]acrossfade=d={xf}[ob];[ob][e]acrossfade=d={xf},volume='{vol}':eval=frame[m];"
          f"[3:a]atrim=0:{voice_sec},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,"
          f"adelay={int(lead*1000)},apad=whole_dur={total},asplit=2[v1][v2];"
          f"[m][v1]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=700[md];"
          f"[md][v2]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={total-4}:d=4[out]")
    ff("-i", opening, "-stream_loop", "-1", "-i", bed, "-i", ending, "-i", voice,
       "-filter_complex", fc, "-map", "[out]", "-t", str(total), "-b:a", "96k", dst)


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, "_tmp")
    os.makedirs(tmp, exist_ok=True)
    pages = {k: f"https://maou.audio/bgm_{k}/" for k in ("acoustic01", "acoustic01b", "acoustic26", "acoustic13")}
    links = {k: mp3_links(p) for k, p in pages.items()}
    print({k: [bool(x) for x in v] for k, v in links.items()})
    need = {"01n": links["acoustic01"][0], "01l": links["acoustic01"][1], "26l": links["acoustic26"][1],
            "13n": links["acoustic13"][0], "01bn": links["acoustic01b"][0]}
    missing = [k for k, u in need.items() if not u]
    if missing:
        sys.exit(f"找不到下载链接：{missing}")  # 先全部确认再下载，不浪费每天 5 首的额度
    ref = {"01n": pages["acoustic01"], "01l": pages["acoustic01"], "26l": pages["acoustic26"],
           "13n": pages["acoustic13"], "01bn": pages["acoustic01b"]}
    if os.environ.get("PROBE"):
        d = get(need["01n"], ref["01n"])
        print("PROBE", len(d), d[:300])
        sys.exit(0)
    files = {}
    for k, u in need.items():
        files[k] = os.path.join(tmp, k + ".mp3")
        d = get(u, ref[k])
        if not (d[:3] == b"ID3" or d[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
            sys.exit(f"{k} 下载到的不是 mp3：{d[:120]!r}")
        with open(files[k], "wb") as f:
            f.write(d)
    demos = [
        ("demo-zh.mp3", "中文：高频音那期的开头", "开场「さわやかな夏の風」→ 垫底「海辺のラジオ」ループ版 → 结尾「アコースティック13」",
         files["01n"], files["26l"], files["13n"], f"{SITE}/episodes/2027-01-02-0634.mp3"),
        ("demo-ja.mp3", "日文：画画那期的开头", "开场「さわやかな夏の風（アレンジVer.）」→ 垫底「さわやかな夏の風」ループ版 → 结尾「アコースティック13」",
         files["01bn"], files["01l"], files["13n"], f"{SITE}/ja/episodes/2027-01-02-1431.mp3"),
    ]
    rows = ""
    for name, label, desc, o, b, e, vurl in demos:
        v = os.path.join(tmp, "v-" + name)
        with open(v, "wb") as f:
            f.write(get(vurl))
        make(o, b, e, v, os.path.join(OUT, name))
        rows += f'<div class="v"><b>{html.escape(label)}</b><br><span>{html.escape(desc)}</span><audio controls preload="none" src="{name}"></audio></div>'
        print("完成", name)
    subprocess.run(["rm", "-rf", tmp], check=True)
    links_html = "".join(f'<li><a href="{html.escape(p)}">{html.escape(p)}</a></li>' for p in pages.values())
    page = f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>背景音乐混音样例</title>
<style>body{{font-family:sans-serif;max-width:680px;margin:2em auto;padding:0 1em;line-height:1.6}}
.v{{margin:1.2em 0}}.v span{{color:#666;font-size:.9em}}audio{{width:100%;margin-top:.3em}}</style>
<h1>背景音乐混音样例</h1>
<p>开场先放通常版约 5 秒，开始说话后换成ループ版垫在下面并自动压低，说完后换成另一首的通常版，音量升回来再淡出。</p>
{rows}
<p>音楽：魔王魂</p>
<p style="font-size:.9em;color:#666">用到的曲子（官网）：</p><ul style="font-size:.9em">{links_html}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
