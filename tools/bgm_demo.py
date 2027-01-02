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


def ramp(points):
    """把 [(时间, 音量)…] 折线写成 ffmpeg 的音量表达式（点和点之间线性过渡）。"""
    expr = str(points[-1][1])
    for (t0, v0), (t1, v1) in reversed(list(zip(points, points[1:]))):
        seg = f"({v0}+({v1}-{v0})*(t-{t0})/{max(t1-t0, 0.001)})"
        expr = f"if(lt(t,{t1}),{seg},{expr})"
    return f"if(lt(t,{points[0][0]}),{points[0][1]},{expr})"


def lufs(path, start=0.0, dur=None):
    args = ["ffmpeg", "-hide_banner", "-ss", str(start)] + (["-t", str(dur)] if dur else []) + ["-i", path, "-af", "ebur128", "-f", "null", "-"]
    r = subprocess.run(args, capture_output=True, text=True)
    vals = [ln.split("I:")[1].split("LUFS")[0] for ln in r.stderr.splitlines() if ln.strip().startswith("I:")]
    try:
        return float(vals[-1])
    except (IndexError, ValueError):
        return -22.0


def full_end(path, step=0.5):
    """曲子「最后还在正常音量」的时间点：之后就是曲子自己的收尾或淡出。"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af",
                        f"asetnsamples={int(44100*step)},astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                        "-f", "null", "-"], capture_output=True, text=True)
    lv = []
    for ln in r.stderr.splitlines():
        if "RMS_level=" in ln:
            v = ln.split("=")[-1]
            lv.append(-120.0 if "inf" in v else float(v))
    if not lv:
        return duration(path)
    med = sorted(lv)[len(lv) // 2]
    last = max(i for i, v in enumerate(lv) if v >= med - 6)
    return (last + 1) * step


def make(opening, button, ending, voice, vtt, dst, body_bed=None, bed_db=-16, body_db=-18,
         open_max=40.0, b_target=12.0, c_target=15.0):
    """电台常见做法（所有切点都放在句子结尾，衔接处都用渐变，不硬切）：
    片头单独 4 秒 → 开场独白下音乐压低垫着 → 独白说完音乐升起收尾 → 正文（A 版垫很轻的ループ版，B 版不垫）
    → 换段 3.5 秒短过渡 → 片尾曲提前在最后几句下面淡入，人声停后留 1 秒再慢慢升到正常音量，放到曲子自然结束。
    """
    g = lambda db: round(10 ** (db / 20), 4)
    bed, body = g(bed_db), g(body_db)
    cs = cues(vtt)
    ends = [e for a, e in cs]
    chs = chapter_starts(voice)
    first_ch = next((c for c in chs if c > 5), open_max)
    a_len = (first_ch - 0.3) if first_ch <= open_max + 2 else max(e for e in ends if e <= open_max)
    b_start = first_ch if first_ch > a_len else next(a for a, e in cs if a >= a_len + 5)
    b_end = min((e for e in ends if e >= b_start + b_target), default=b_start + b_target)  # 在句子结尾切
    b_len = b_end - b_start + 0.25
    dur = duration(voice)
    c_start = min((a for a, e in cs if a >= dur - c_target), default=dur - c_target)
    c_len = dur - c_start
    intro, swell, btn, pre = 4.0, 3.0, 3.5, 6.0
    a_at = intro
    b_at = a_at + a_len + swell
    btn_at = b_at + b_len + 0.2
    c_at = btn_at + btn
    v_end = c_at + c_len
    e_in = v_end - pre           # 片尾曲在最后 6 秒的人声下面淡入
    up0, up1 = v_end + 1.0, v_end + 3.0   # 人声停 1 秒后，用 2 秒升到正常音量
    # 片尾：最后 6 秒人声下面轻轻进来 → 人声停 0.8 秒后用 2 秒升到正常音量 → 再放 7 秒左右 → 接曲子自己的收尾（最多 5 秒淡出）
    up0, up1 = v_end + 0.2, v_end + 1.8
    e_dur = duration(ending)
    fe = full_end(ending)
    hold = up1 + 7.0  # 人声停后大约 8 秒正常音量的片尾曲
    e_from = max(0.0, fe - (hold - e_in))
    e_stop = min(e_dur, fe + 5.0)
    total = e_in + (e_stop - e_from)
    fe_at = e_in + (fe - e_from)
    # 音量以人声为准：单独放的音乐比人声低 3dB 左右，换段短过渡再低一点；每段实际用到的部分分别测响度
    v_l = lufs(voice, 0, 180)
    gain = lambda have, want: round(10 ** (max(-12.0, min(12.0, want - have)) / 20), 4)
    g_o = gain(lufs(opening, 0, intro), v_l - 3)
    g_b = gain(lufs(button, 0, btn), v_l - 5)
    g_e = gain(lufs(ending, e_from + (hold - e_in) - 7.0, 7.0), v_l - 3)
    o_env = ramp([(0, 0), (0.8, 1), (a_at - 0.6, 1), (a_at + 0.6, bed), (a_at + a_len, bed),
                  (a_at + a_len + 1.0, 0.85), (a_at + a_len + 1.6, 0.85), (b_at + 0.4, 0)])
    b_env = ramp([(0, 0), (0.8, 0.7), (btn - 1.6, 0.7), (btn, 0)])
    e_env = ramp([(0, 0), (2.5, bed), (up0 - e_in, bed), (up1 - e_in, 1), (fe_at - e_in, 1), (total - e_in, 0)])
    parts = [f"[0:a]atrim=0:{b_at + 0.5},asetpts=PTS-STARTPTS,volume={g_o},volume='{o_env}':eval=frame[o]",
             f"[1:a]atrim=0:{btn},asetpts=PTS-STARTPTS,volume={g_b},volume='{b_env}':eval=frame,adelay={int(btn_at*1000)}[bt]",
             f"[2:a]atrim={e_from}:{e_stop},asetpts=PTS-STARTPTS,volume={g_e},volume='{e_env}':eval=frame,adelay={int(e_in*1000)}[e]",
             f"[3:a]aresample=44100,aformat=channel_layouts=mono,asplit=3[v0][v1][v2]",
             f"[v0]atrim=0:{a_len},asetpts=PTS-STARTPTS,afade=t=out:st={a_len-0.25}:d=0.25,adelay={int(a_at*1000)}[va]",
             f"[v1]atrim={b_start}:{b_start+b_len},asetpts=PTS-STARTPTS,afade=t=out:st={b_len-0.25}:d=0.25,adelay={int(b_at*1000)}[vb]",
             f"[v2]atrim={c_start}:{dur},asetpts=PTS-STARTPTS,afade=t=in:d=0.15,adelay={int(c_at*1000)}[vc]"]
    inputs = ["-i", opening, "-i", button, "-i", ending, "-i", voice]
    mix = "[o][bt][e][va][vb][vc]"
    n = 6
    if body_bed:
        g_d = gain(lufs(body_bed, 0, 30), v_l - 21)  # 正文垫乐：比人声低约 21dB
        body = 1
        d_env = ramp([(0, 0), (b_at - 0.5, 0), (b_at + 2.0, body), (btn_at - 0.6, body), (btn_at + 0.2, 0),
                      (c_at - 0.3, 0), (c_at + 2.0, body), (e_in, body), (e_in + 3.0, 0)])
        inputs = ["-i", opening, "-i", button, "-i", ending, "-i", voice, "-stream_loop", "-1", "-i", body_bed]
        parts.append(f"[4:a]atrim=0:{total},asetpts=PTS-STARTPTS,volume={g_d},volume='{d_env}':eval=frame[bd]")
        mix += "[bd]"
        n = 7
    parts.append(f"{mix}amix=inputs={n}:duration=longest:normalize=0,atrim=0:{total},alimiter=limit=0.89:level=false,afade=t=out:st={total-0.5}:d=0.5[out]")
    ff(*inputs, "-filter_complex", ";".join(parts), "-map", "[out]", "-b:a", "96k", dst)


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
    zh = ("片头和开场独白「さわやかな夏の風」→ 换段「海辺のラジオ」→ 片尾「アコースティック13」", nf["01n"], f"{SITE}/episodes/2027-01-02-0634")
    ja = ("片头和开场独白「さわやかな夏の風（アレンジVer.）」→ 换段「海辺のラジオ」→ 片尾「アコースティック13」", nf["01bn"], f"{SITE}/ja/episodes/2027-01-02-1755")
    demos = []
    for lang, (desc, op, url) in (("zh", zh), ("ja", ja)):
        name = "中文" if lang == "zh" else "日文"
        demos.append((f"demo-{lang}-a.mp3", f"{name} A 版：正文垫很轻的 BGM", desc + "；正文垫「さわやかな夏の風」ループ版，比人声低约 20dB",
                      op, nf["26l"], nf["13n"], url, nf["01l"]))
        demos.append((f"demo-{lang}-b.mp3", f"{name} B 版：正文不垫 BGM", desc, op, nf["26l"], nf["13n"], url, None))
    rows = ""
    voices = {}
    for name, label, desc, o, b, e, vurl, bd in demos:
        if vurl not in voices:
            v = os.path.join(tmp, f"v{len(voices)}.mp3")
            with open(v, "wb") as f:
                f.write(get(vurl + ".mp3"))
            voices[vurl] = (v, get(vurl + ".vtt").decode("utf-8"))
        v, vtt = voices[vurl]
        make(o, b, e, v, vtt, os.path.join(OUT, name), body_bed=bd)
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
<p>片头音乐先单独放 4 秒；开场独白时音乐不停，压低垫在下面；独白说完音乐升起来收个尾，再进入正文（A 版正文垫很轻的 BGM，B 版不垫）；换段时放 3 秒左右的短过渡；最后几句话下面片尾音乐慢慢进来，说完后马上升到正常音量（比人声略低），再放七八秒，放到曲子自然结束。所有切点都放在句子结尾。样例把开场、正文开头、换段和结尾拼在一起，所以中间有跳跃。</p>
{rows}
<p>音楽：魔王魂</p>
<p style="font-size:.9em;color:#666">用到的曲子（官网）：</p><ul style="font-size:.9em">{links_html}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
