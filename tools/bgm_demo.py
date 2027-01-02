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


def cues(vtt_text):
    out = []
    for b in vtt_text.split("\n\n"):
        for ln in b.splitlines():
            if "-->" in ln:
                a, _, c = ln.partition("-->")
                f = lambda x: sum(float(p) * m for p, m in zip(x.strip().split(":"), (3600, 60, 1)))
                out.append((f(a), f(c)))
    return out


def norm(src, dst, lufs=-22):
    """先把每首曲子的响度统一（按 EBU R128 测），这样下面的音量才有意义。"""
    ff("-i", src, "-af", f"loudnorm=I={lufs}:TP=-2:LRA=11", "-ar", "44100", "-ac", "1", dst)


def make(opening, button, ending, voice, vtt, dst, bed_db=-16, open_max=40.0, b_len=12.0, c_len=15.0):
    """电台常见做法：
    片头音乐单独放 4 秒 → 开场独白时音乐压低垫在下面（约 -16dB）→ 独白说完音乐升起收个尾再淡出，进入正文（正文不垫音乐）
    → 换段时放 3 秒左右的短过渡 → 结尾音乐从最后一句话下面进来，人声停了升到正常音量，放到曲子自然结束。
    """
    bed = 10 ** (bed_db / 20)
    cs = cues(vtt)
    chs = chapter_starts(voice)
    first_ch = next((c for c in chs if c > 5), open_max)
    # 开场独白：到第一章为止；太长就在 open_max 前最后一句话结束处截断
    a_len = first_ch - 0.3 if first_ch <= open_max + 2 else max(e for a, e in cs if e <= open_max)
    b_start = first_ch if first_ch > a_len else next(a for a, e in cs if a >= a_len + 5)
    dur = duration(voice)
    c_start = min((a for a, e in cs if a >= dur - c_len), default=dur - c_len)
    c_len = dur - c_start
    intro, swell, btn = 4.0, 3.0, 3.5
    a_at = intro
    b_at = a_at + a_len + swell
    btn_at = b_at + b_len + 0.3
    c_at = btn_at + btn
    v_end = c_at + c_len
    tail = 9.0
    # 结尾曲：取它最后一段，让曲子的自然结尾正好落在节目最后
    e_dur = duration(ending)
    e_take = 4.0 + tail
    e_from = max(0.0, e_dur - e_take)
    total = v_end + tail
    o_env = (f"volume='if(lt(t,{a_at}),1,if(lt(t,{a_at+0.8}),1-(1-{bed})*(t-{a_at})/0.8,"
             f"if(lt(t,{a_at+a_len}),{bed},if(lt(t,{a_at+a_len+0.8}),{bed}+(1-{bed})*(t-{a_at+a_len})/0.8,"
             f"max(0,1-(t-{a_at+a_len+0.8})/{swell-0.3})))))':eval=frame")
    b_env = f"volume='0.8*if(lt(t,0.4),t/0.4,if(lt(t,{btn-1.5}),1,max(0,1-(t-{btn-1.5})/1.5)))':eval=frame"
    e_env = f"volume='if(lt(t,4),{bed},min(1,{bed}+(1-{bed})*(t-4)/1.0))':eval=frame"
    fc = (f"[0:a]atrim=0:{b_at+0.2},asetpts=PTS-STARTPTS,{o_env}[o];"
          f"[1:a]atrim=0:{btn},asetpts=PTS-STARTPTS,{b_env},adelay={int(btn_at*1000)}[bt];"
          f"[2:a]atrim={e_from}:{e_dur},asetpts=PTS-STARTPTS,{e_env},adelay={int((v_end-4)*1000)}[e];"
          f"[3:a]aresample=44100,aformat=channel_layouts=mono,asplit=3[v0][v1][v2];"
          f"[v0]atrim=0:{a_len},asetpts=PTS-STARTPTS,afade=t=out:st={a_len-0.3}:d=0.3,adelay={int(a_at*1000)}[va];"
          f"[v1]atrim={b_start}:{b_start+b_len},asetpts=PTS-STARTPTS,afade=t=out:st={b_len-0.5}:d=0.5,adelay={int(b_at*1000)}[vb];"
          f"[v2]atrim={c_start}:{dur},asetpts=PTS-STARTPTS,adelay={int(c_at*1000)}[vc];"
          f"[o][bt][e][va][vb][vc]amix=inputs=6:duration=longest:normalize=0,atrim=0:{total},afade=t=out:st={total-1.5}:d=1.5[out]")
    ff("-i", opening, "-i", button, "-i", ending, "-i", voice, "-filter_complex", fc, "-map", "[out]", "-b:a", "96k", dst)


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
    nf = {}
    for k, f in files.items():
        nf[k] = os.path.join(tmp, "n-" + k + ".wav")
        norm(f, nf[k])
    demos = [
        ("demo-zh.mp3", "中文：高频音那期", "片头和开场独白「さわやかな夏の風」→ 换段「海辺のラジオ」→ 片尾「アコースティック13」",
         nf["01n"], nf["26l"], nf["13n"], f"{SITE}/episodes/2027-01-02-0634"),
        ("demo-ja.mp3", "日文：高频音那期", "片头和开场独白「さわやかな夏の風（アレンジVer.）」→ 换段「海辺のラジオ」→ 片尾「アコースティック13」",
         nf["01bn"], nf["26l"], nf["13n"], f"{SITE}/ja/episodes/2027-01-02-1755"),
    ]
    rows = ""
    for name, label, desc, o, b, e, vurl in demos:
        v = os.path.join(tmp, "v-" + name)
        with open(v, "wb") as f:
            f.write(get(vurl + ".mp3"))
        vtt = get(vurl + ".vtt").decode("utf-8")
        make(o, b, e, v, vtt, os.path.join(OUT, name))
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
<p>片头音乐先单独放 4 秒；开场独白时音乐不停，压低垫在下面；独白说完音乐升起来收个尾，再进入正文（正文不垫音乐）；换段时放 3 秒左右的短过渡；最后一句话下面片尾音乐进来，说完后升到正常音量，放到曲子自然结束。样例把开场、正文开头、换段和结尾拼在一起，所以中间有跳跃。</p>
{rows}
<p>音楽：魔王魂</p>
<p style="font-size:.9em;color:#666">用到的曲子（官网）：</p><ul style="font-size:.9em">{links_html}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
