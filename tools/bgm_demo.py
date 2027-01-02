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


def cue_texts(vtt_text):
    out = []
    for blk in vtt_text.split("\n\n"):
        ls = blk.strip().splitlines()
        for i, ln in enumerate(ls):
            if "-->" in ln:
                out.append("".join(ls[i + 1:]).strip())
    return out


SENT_END = tuple("。！？!?」』")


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


def silences(path, db=-40, d=0.15):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", f"silencedetect=n={db}dB:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True)
    out, st = [], None
    for ln in r.stderr.splitlines():
        if "silence_start:" in ln:
            st = float(ln.split("silence_start:")[1].split()[0])
        elif "silence_end:" in ln and st is not None:
            out.append((max(0.0, st), float(ln.split("silence_end:")[1].split()[0])))
            st = None
    return out


def speech_end_after(sil, t):
    """字幕时间只是估计；找 t 附近真正没声音的地方，返回「话真正说完」的时间。
    句子之间的停顿比逗号处长，所以优先取 0.4 秒以上的停顿。"""
    near = [(a, b) for a, b in sil if b > t - 1.2 and a < t + 1.5]
    long_ = [a for a, b in near if b - a >= 0.4]
    c = long_ or [a for a, b in near]
    return min(c, key=lambda a: abs(a - t)) if c else t


def speech_start_before(sil, t):
    """t 附近那段停顿结束、开始说话的时间（优先取覆盖 t 的那段停顿）。"""
    touch = [b for a, b in sil if a <= t + 0.3 and b >= t - 0.3]
    if touch:
        return min(touch, key=lambda b: abs(b - t))
    near = [(a, b) for a, b in sil if t - 1.5 < b < t + 1.2]
    long_ = [b for a, b in near if b - a >= 0.4]
    c = long_ or [b for a, b in near]
    return min(c, key=lambda b: abs(b - t)) if c else t


def track_end(path):
    """曲子真正结束（余音消失）的时间。"""
    sil = silences(path, db=-55, d=0.3)
    dur = duration(path)
    tail = [a for a, b in sil if b >= dur - 0.05]
    return tail[0] if tail else dur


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


def make(opening, button, ending, voice, vtt, dst, body_bed=None, script=None, open_max=40.0, body_from_chapter=False, bed_db=-16, body_db=-18,
         b_target=12.0, c_target=15.0):
    """电台常见做法（所有切点都放在句子结尾，衔接处都用渐变，不硬切）：
    片头单独 4 秒 → 开场独白下音乐压低垫着 → 独白说完音乐升起收尾 → 正文（A 版垫很轻的ループ版，B 版不垫）
    → 换段 3.5 秒短过渡 → 片尾曲提前在最后几句下面淡入，人声停后留 1 秒再慢慢升到正常音量，放到曲子自然结束。
    """
    g = lambda db: round(10 ** (db / 20), 4)
    bed, body = g(bed_db), g(body_db)
    cs = cues(vtt)
    tx = cue_texts(vtt)
    if len(tx) != len(cs):
        tx = ["。"] * len(cs)
    # 日文长句会被拆成几条字幕，只在「一句话真正结束」的地方切
    ends = [e for (a, e), t in zip(cs, tx) if t.endswith(SENT_END)]
    starts = [cs[0][0]] + [cs[i][0] for i in range(1, len(cs)) if tx[i - 1].endswith(SENT_END)]
    sil = silences(voice)
    dur = duration(voice)
    chs = chapter_starts(voice)
    first_ch = next((c for c in chs if c > 5), open_max)
    # 开场独白：到第一章前「话真正说完」的地方
    a_guess = (first_ch - 0.3) if first_ch <= open_max + 2 else max(e for e in ends if e <= open_max)
    a_speech = speech_end_after(sil, a_guess)
    a_len = a_speech + 0.45                     # 留一点呼吸再让音乐起来
    if body_from_chapter:   # 正文从第一章的第一句开始（日文的小标题不念，章节点就在停顿里）
        b_start = speech_start_before(sil, first_ch) - 0.1
    else:
        b_start = speech_start_before(sil, first_ch if first_ch > a_len else next(a for a, e in cs if a >= a_len + 5)) - 0.1
    b_guess = min((e for e in ends if e >= b_start + b_target), default=b_start + b_target)
    b_speech = speech_end_after(sil, b_guess)
    b_start = max(b_start, a_speech + 0.3)
    b_len = b_speech - b_start + 0.45
    # 结尾段从「一个段落的开头」开始，不从半截话开始；取剩下 10～25 秒、最接近 c_target 的那个段落
    paras = [ln.strip() for ln in (script or "").splitlines() if ln.strip()]
    p_starts = [cs[i][0] for i in range(len(cs)) if any(p.startswith(tx[i][:12]) for p in paras)] if paras else []
    cand = [a for a in p_starts if 10 <= dur - a <= 25]
    if cand:
        c_guess = min(cand, key=lambda a: abs((dur - a) - c_target))
    else:
        c_guess = min((a for a in starts if a >= dur - c_target), default=dur - c_target)
    c_start = speech_start_before(sil, c_guess) - 0.1
    last_speech = max([a for a, e in sil if e >= dur - 0.2] or [dur])  # 最后一句话真正结束
    c_len = dur - c_start
    intro, swell, btn, pre = 4.0, 3.0, 3.5, 6.0
    a_at = intro
    b_at = a_at + a_len + swell
    btn_at = b_at + b_len + 0.2
    c_at = btn_at + btn
    v_end = c_at + (last_speech - c_start)      # 节目里最后一个字说完的时刻
    e_in = v_end - pre
    # 片尾：最后 6 秒人声下面轻轻进来 → 最后一个字说完后 0.4 秒开始、用 1.6 秒升到正常音量 → 再放约 7 秒 → 放到曲子自己的结尾
    up0, up1 = v_end + 0.4, v_end + 2.0
    e_dur = duration(ending)
    fe = full_end(ending)
    hold = up1 + 7.0
    e_from = max(0.0, fe - (hold - e_in))
    e_stop = track_end(ending)
    total = e_in + (e_stop - e_from) + 0.3
    fe_at = e_in + (fe - e_from)
    # 音量以人声为准：单独放的音乐比人声低 3dB 左右，换段短过渡再低一点；每段实际用到的部分分别测响度
    v_l = lufs(voice, 0, 180)
    gain = lambda have, want: round(10 ** (max(-12.0, min(12.0, want - have)) / 20), 4)
    g_o = gain(lufs(opening, 0, intro), v_l - 3)
    g_b = gain(lufs(button, 0, btn), v_l - 5)
    g_e = gain(lufs(ending, e_from + (hold - e_in) - 7.0, 7.0), v_l - 3)
    o_env = ramp([(0, 0), (0.8, 1), (a_at - 0.6, 1), (a_at + 0.6, bed), (a_at + a_len, bed),
                  (a_at + a_len + 1.0, 0.85), (a_at + a_len + 1.8, 0.85), (b_at - 0.1, 0)])
    b_env = ramp([(0, 0), (0.8, 0.7), (btn - 1.6, 0.7), (btn, 0)])
    e_env = ramp([(0, 0), (2.5, bed), (up0 - e_in, bed), (up1 - e_in, 1)])
    parts = [f"[0:a]atrim=0:{b_at + 0.5},asetpts=PTS-STARTPTS,volume={g_o},volume='{o_env}':eval=frame[o]",
             f"[1:a]atrim=0:{btn},asetpts=PTS-STARTPTS,volume={g_b},volume='{b_env}':eval=frame,adelay={int(btn_at*1000)}[bt]",
             f"[2:a]atrim={e_from}:{e_stop},asetpts=PTS-STARTPTS,volume={g_e},volume='{e_env}':eval=frame,adelay={int(e_in*1000)}[e]",
             f"[3:a]aresample=44100,aformat=channel_layouts=mono,asplit=3[v0][v1][v2]",
             f"[v0]atrim=0:{a_len},asetpts=PTS-STARTPTS,afade=t=out:st={a_len-0.2}:d=0.2,adelay={int(a_at*1000)}[va]",
             f"[v1]atrim={b_start}:{b_start+b_len},asetpts=PTS-STARTPTS,afade=t=out:st={b_len-0.2}:d=0.2,adelay={int(b_at*1000)}[vb]",
             f"[v2]atrim={c_start}:{dur},asetpts=PTS-STARTPTS,afade=t=in:d=0.08,adelay={int(c_at*1000)}[vc]"]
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
    parts.append(f"{mix}amix=inputs={n}:duration=longest:normalize=0,atrim=0:{total},alimiter=limit=0.89:level=false[out]")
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
        demos.append((f"v6-{lang}.mp3", f"{name}", desc, op, nf["26l"], nf["13n"], url, None))
    rows = ""
    voices = {}
    for name, label, desc, o, b, e, vurl, bd in demos:
        if vurl not in voices:
            v = os.path.join(tmp, f"v{len(voices)}.mp3")
            with open(v, "wb") as f:
                f.write(get(vurl + ".mp3"))
            voices[vurl] = (v, get(vurl + ".vtt").decode("utf-8"), get(vurl + ".txt").decode("utf-8"))
        v, vtt, script = voices[vurl]
        ja = "/ja/" in vurl
        make(o, b, e, v, vtt, os.path.join(OUT, name), body_bed=bd, script=script,
             open_max=50.0 if ja else 40.0, body_from_chapter=ja)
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
<p>片头音乐先单独放 4 秒；开场独白时音乐不停，压低垫在下面；独白说完音乐升起来收个尾，再进入正文（正文不垫音乐）；换段时放 3 秒左右的短过渡；最后几句话下面片尾音乐慢慢进来，说完后马上升到正常音量（比人声略低），再放七八秒，放到曲子自然结束。所有切点都按人声里真正的停顿来切。样例把开场、正文开头、换段和结尾拼在一起，所以中间有跳跃。</p>
{rows}
<p>音楽：魔王魂</p>
<p style="font-size:.9em;color:#666">用到的曲子（官网）：</p><ul style="font-size:.9em">{links_html}</ul>
</html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
