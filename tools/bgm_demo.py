"""用魔王魂的曲子做混音样例：开场通常版 → 说话时ループ版垫底并自动压低 → 结尾通常版收尾淡出。

原曲只在运行时下载、用完即删，不放进仓库，页面上只放混好的样例（魔王魂规约禁止再分发原曲）。
魔王魂每天最多下载 5 首，所以这里正好下载 5 个文件。
"""
import html, json, os, re, subprocess, sys, urllib.request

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


def chapter_starts(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", path], capture_output=True, text=True)
    return sorted(float(c["start_time"]) for c in json.loads(r.stdout or "{}").get("chapters", []))


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def make(opening, bridge, ending, voice, dst, music=0.2, bridge_vol=0.16, a_len=22, b_len=20, c_len=14):
    """正文不垫音乐：开场音乐淡出 → 第一段人声 → 换段处短暂的音乐过渡 → 第二段人声 → 结尾人声 → 结尾音乐淡入再淡出。"""
    chs = chapter_starts(voice)
    b_start = next((c for c in chs if c > a_len + 5), 60.0)  # 下一章的开头
    c_start = duration(voice) - c_len
    lead, pause, gap = 5.0, 4.0, 1.0
    a_at = lead
    br_at = a_at + a_len - 1.0           # 过渡音乐在第一段最后 1 秒悄悄进来
    b_at = a_at + a_len + pause
    c_at = b_at + b_len + gap
    e_at = c_at + c_len - 3.0            # 结尾音乐在最后一句话的尾巴下淡入
    total = e_at + 13.0
    env_o = f"volume='{music}*if(lt(t,4.5),min(1,t/1.5),max(0,1-(t-4.5)/5))':eval=frame"
    env_b = (f"volume='{bridge_vol}*if(lt(t,2.5),t/2.5,if(lt(t,{pause+1-0.5}),1,max(0,1-(t-{pause+0.5})/4)))':eval=frame")
    env_e = f"volume='{music}*if(lt(t,3),t/3,if(lt(t,9),1,max(0,1-(t-9)/4)))':eval=frame"
    fc = (f"[0:a]atrim=0:11,asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,{env_o}[o];"
          f"[1:a]atrim=0:{pause+6},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,{env_b},adelay={int(br_at*1000)}[br];"
          f"[2:a]atrim=0:13,asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,{env_e},adelay={int(e_at*1000)}[e];"
          f"[3:a]asplit=3[v0][v1][v2];"
          f"[v0]atrim=0:{a_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,afade=t=out:st={a_len-0.4}:d=0.4,adelay={int(a_at*1000)}[va];"
          f"[v1]atrim={b_start}:{b_start+b_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,afade=t=out:st={b_len-0.4}:d=0.4,adelay={int(b_at*1000)}[vb];"
          f"[v2]atrim={c_start}:{c_start+c_len},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,afade=t=in:d=0.3,adelay={int(c_at*1000)}[vc];"
          f"[o][br][e][va][vb][vc]amix=inputs=6:duration=longest:normalize=0,atrim=0:{total}[out]")
    ff("-i", opening, "-stream_loop", "-1", "-i", bridge, "-i", ending, "-i", voice,
       "-filter_complex", fc, "-map", "[out]", "-b:a", "96k", dst)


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
    cache = os.environ.get("BGM_CACHE", tmp)
    os.makedirs(cache, exist_ok=True)
    files = {}
    for k, u in need.items():
        files[k] = os.path.join(cache, k + ".mp3")
        if os.path.exists(files[k]) and os.path.getsize(files[k]) > 10000:
            print("用缓存", k)
            continue
        d = get(u, ref[k])
        if not (d[:3] == b"ID3" or d[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
            sys.exit(f"{k} 下载到的不是 mp3：{d[:120]!r}")
        with open(files[k], "wb") as f:
            f.write(d)
    demos = [
        ("demo-zh.mp3", "中文：高频音那期的开头", "开场「さわやかな夏の風」→ 换段过渡「海辺のラジオ」ループ版 → 结尾「アコースティック13」",
         files["01n"], files["26l"], files["13n"], f"{SITE}/episodes/2027-01-02-0634.mp3"),
        ("demo-ja.mp3", "日文：画画那期的开头", "开场「さわやかな夏の風（アレンジVer.）」→ 换段过渡「さわやかな夏の風」ループ版 → 结尾「アコースティック13」",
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
<p>正文不垫音乐。开场音乐在开口后几秒内慢慢淡出；换段时有几秒的过渡音乐；最后一句话的尾巴下，结尾音乐慢慢进来再淡出。样例为了一分钟内听全，把开头、第二段开头和结尾三处拼在了一起。</p>
{rows}
<p>音楽：魔王魂</p>
<p style="font-size:.9em;color:#666">用到的曲子（官网）：</p><ul style="font-size:.9em">{links_html}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
