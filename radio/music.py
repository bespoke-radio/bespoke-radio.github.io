"""给念好的人声配上片头、换段和片尾音乐（魔王魂）。

做法（照电台的通行做法，和试听页第六版一样）：
  片头音乐单独放 4 秒 → 开场独白时音乐压低垫在下面 → 独白说完音乐升起收个尾，进入正文（正文不垫音乐）
  → 每次换章放 3.5 秒的短过渡 → 片尾曲在最后几句话下面轻轻进来，最后一个字说完后升到正常音量，放到曲子自然结束。
所有切点都放在人声里真正的停顿处，不按字幕的估计时间切。

曲子只在运行时从魔王魂下载，放在 GitHub Actions 的私有缓存里，不进仓库、不放到网站上（魔王魂规约禁止再分发原曲）。
下载不到或出错时返回 None，节目照常发布（只是没有配乐）。
"""

from __future__ import annotations

import os
import re
import subprocess
import urllib.request

CREDIT = "音楽：魔王魂"
PAGES = {"acoustic01": "https://maou.audio/bgm_acoustic01/", "acoustic01b": "https://maou.audio/bgm_acoustic01b/",
         "acoustic26": "https://maou.audio/bgm_acoustic26/", "acoustic13": "https://maou.audio/bgm_acoustic13/"}
# 缓存里的文件名 → (曲目页, 通常版 normal / ループ版 loop)
FILES = {"01n": ("acoustic01", "normal"), "01bn": ("acoustic01b", "normal"),
         "26l": ("acoustic26", "loop"), "13n": ("acoustic13", "normal")}
UA = {"User-Agent": "radio/1.0"}


def _get(u: str, ref: str | None = None) -> bytes:
    h = dict(UA)
    if ref:
        h["Referer"] = ref
    return urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=120).read()


def _links(page: str) -> dict:
    h = _get(page).decode("utf-8", "replace")
    links = sorted(set("https://maou.audio" + m if m.startswith("/") else m
                       for m in re.findall(r'(?:https://maou\.audio)?/dl/[^"\'<> ]+?\.mp3', h)))
    return {"normal": next((u for u in links if "/maou_bgm_" in u), None),
            "loop": next((u for u in links if "/maou_loop_" in u), None)}


def ensure_tracks(cache: str, need=("01n", "01bn", "26l", "13n")) -> dict | None:
    os.makedirs(cache, exist_ok=True)
    out, missing = {}, []
    for k in need:
        p = os.path.join(cache, k + ".mp3")
        if os.path.exists(p) and os.path.getsize(p) > 10000:
            out[k] = p
        else:
            missing.append(k)
    try:
        for k in missing:
            page, kind = FILES[k]
            u = _links(PAGES[page])[kind]
            if not u:
                print(f"[music] 找不到 {k} 的下载链接")
                return None
            d = _get(u, PAGES[page])
            if not (d[:3] == b"ID3" or d[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
                print(f"[music] {k} 下载到的不是 mp3")
                return None
            p = os.path.join(cache, k + ".mp3")
            with open(p, "wb") as f:
                f.write(d)
            out[k] = p
            print(f"[music] 下载了 {k}")
    except Exception as e:
        print(f"[music] 下载曲子失败：{e}")
        return None
    return out


# ---------- 音频小工具 ----------

def _ff(*a):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)


def duration(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def silences(path: str, db: int = -40, d: float = 0.15) -> list[tuple[float, float]]:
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


def lufs(path: str, start: float = 0.0, dur: float | None = None) -> float:
    args = ["ffmpeg", "-hide_banner", "-ss", str(start)] + (["-t", str(dur)] if dur else []) + ["-i", path, "-af", "ebur128", "-f", "null", "-"]
    r = subprocess.run(args, capture_output=True, text=True)
    vals = [ln.split("I:")[1].split("LUFS")[0] for ln in r.stderr.splitlines() if ln.strip().startswith("I:")]
    try:
        return float(vals[-1])
    except (IndexError, ValueError):
        return -22.0


def _full_end(path: str, step: float = 0.5) -> float:
    """曲子最后还在正常音量的时间点，之后是曲子自己的收尾。"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af",
                        f"asetnsamples={int(44100 * step)},astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                        "-f", "null", "-"], capture_output=True, text=True)
    lv = []
    for ln in r.stderr.splitlines():
        if "RMS_level=" in ln:
            v = ln.split("=")[-1]
            lv.append(-120.0 if "inf" in v else float(v))
    if not lv:
        return duration(path)
    med = sorted(lv)[len(lv) // 2]
    return (max(i for i, v in enumerate(lv) if v >= med - 6) + 1) * step


def _levels(path: str, step: float = 0.5) -> list[float]:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af",
                        f"asetnsamples={int(44100 * step)},astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                        "-f", "null", "-"], capture_output=True, text=True)
    out = []
    for ln in r.stderr.splitlines():
        if "RMS_level=" in ln:
            v = ln.split("=")[-1]
            out.append(-120.0 if "inf" in v else float(v))
    return out


def _track_end(path: str) -> float:
    dur = duration(path)
    tail = [a for a, b in silences(path, db=-55, d=0.3) if b >= dur - 0.05]
    return tail[0] if tail else dur


def _ramp(points) -> str:
    expr = str(points[-1][1])
    for (t0, v0), (t1, v1) in reversed(list(zip(points, points[1:]))):
        expr = f"if(lt(t,{t1}),({v0}+({v1}-{v0})*(t-{t0})/{max(t1 - t0, 0.001)}),{expr})"
    return f"if(lt(t,{points[0][0]}),{points[0][1]},{expr})"


def _gap_at(sil, t: float):
    """t 附近的停顿 (开始, 结束)：优先取覆盖 t 的，再取附近 0.4 秒以上的。"""
    touch = [(a, b) for a, b in sil if a <= t + 0.3 and b >= t - 0.3]
    if touch:
        return max(touch, key=lambda x: x[1] - x[0])
    near = [(a, b) for a, b in sil if b > t - 1.5 and a < t + 1.5]
    long_ = [x for x in near if x[1] - x[0] >= 0.4] or near
    return min(long_, key=lambda x: abs(x[0] - t)) if long_ else (t, t)


SENT_END = tuple("。！？!?」』")


# ---------- 混音 ----------

def mix(voice: str, cues: list, bounds: list[tuple[float, str]], tracks: dict, lang: str, dst: str,
        bed_db: float = -16.0) -> tuple[list, list] | None:
    """voice：人声 mp3；cues：[(开始, 结束, 文字)]；bounds：章节 [(时间, 名字)]，第一个是开场（0 秒）。
    返回 (挪过时间的字幕, 新的章节, 各段音乐的时间)，混音失败或检查没通过返回 None。"""
    try:
        return _mix(voice, cues, bounds, tracks, lang, dst, bed_db)
    except Exception as e:
        print(f"[music] 混音失败，发布不带配乐的版本：{e}")
        return None


def _mix(voice, cues, bounds, tracks, lang, dst, bed_db):
    bounds = sorted(bounds)
    sil = silences(voice)
    dur = duration(voice)
    bed = round(10 ** (bed_db / 20), 4)
    opening = tracks["01bn" if lang.startswith("ja") else "01n"]
    button, ending = tracks["26l"], tracks["13n"]
    heads = [t for t, _ in bounds if t > 1.0]
    if not heads:  # 没有章节：开场独白到 20 秒后第一个句子结尾为止
        ends = [b for a, b, t in cues if b >= 20 and t.strip().endswith(SENT_END)]
        heads = [ends[0] + 0.3] if ends else []
    # 每个章节点处：前一段在停顿里切（话说完再留 0.45 秒），后一段从停顿结束前 0.1 秒开始
    segs, start = [], 0.0
    for h in heads:
        a, b = _gap_at(sil, h + 0.3)
        cut = min(a + 0.45, max(a, b - 0.05))
        segs.append((start, cut, a))
        start = max(b - 0.1, cut)
    last_gap = [a for a, b in sil if b >= dur - 0.2]
    last_speech = last_gap[0] if last_gap else dur
    segs.append((start, dur, last_speech))

    intro, swell, btn, pre = 4.0, 3.0, 3.5, 6.0
    place, t = [], intro
    btn_at = []
    for i, (s, e, sp) in enumerate(segs):
        place.append(t)
        t += e - s
        if i == 0:
            t += swell
        elif i < len(segs) - 1:
            btn_at.append(t + 0.2)
            t += 0.2 + btn
    a_at, a_len = place[0], segs[0][1] - segs[0][0]
    v_end = place[-1] + (segs[-1][2] - segs[-1][0])
    e_in = v_end - pre
    up0, up1 = v_end + 0.4, v_end + 2.0
    fe, e_stop = _full_end(ending), _track_end(ending)
    hold = up1 + 7.0
    e_from = max(0.0, fe - (hold - e_in))
    total = e_in + (e_stop - e_from) + 0.3

    v_l = lufs(voice, 0, 180)
    gain = lambda have, want: round(10 ** (max(-12.0, min(12.0, want - have)) / 20), 4)
    g_o = gain(lufs(opening, 0, intro), v_l - 3)
    g_b = gain(lufs(button, 0, btn), v_l - 5)
    g_e = gain(lufs(ending, max(0.0, fe - 7.0), 7.0), v_l - 3)

    o_end = place[1] if len(place) > 1 else a_at + a_len + swell
    o_env = _ramp([(0, 0), (0.8, 1), (a_at - 0.6, 1), (a_at + 0.6, bed), (a_at + a_len, bed),
                   (a_at + a_len + 1.0, 0.85), (a_at + a_len + 1.8, 0.85), (o_end - 0.1, 0)])
    b_env = _ramp([(0, 0), (0.8, 0.7), (btn - 1.6, 0.7), (btn, 0)])
    e_env = _ramp([(0, 0), (2.5, bed), (up0 - e_in, bed), (up1 - e_in, 1)])
    n = len(segs)
    MONO = "aresample=44100,aformat=channel_layouts=mono"   # 曲子是立体声：先变成单声道，不然 adelay 只推迟一个声道

    def render(out, keep=("o", "b", "e", "v"), fmt=None):
        g = lambda k: "" if k in keep else "volume=0,"
        parts = [f"[0:a]{MONO},atrim=0:{o_end + 0.5},asetpts=PTS-STARTPTS,{g('o')}volume={g_o},volume='{o_env}':eval=frame[o]",
                 f"[2:a]{MONO},atrim={e_from}:{e_stop},asetpts=PTS-STARTPTS,{g('e')}volume={g_e},volume='{e_env}':eval=frame,"
                 f"adelay={int(e_in * 1000)}:all=1[e]",
                 f"[3:a]{MONO},{g('v')}asplit={n}" + "".join(f"[s{i}]" for i in range(n))]
        labels = "[o][e]"
        if btn_at:
            parts.append(f"[1:a]{MONO},atrim=0:{btn},asetpts=PTS-STARTPTS,{g('b')}volume={g_b},volume='{b_env}':eval=frame,"
                         f"asplit={len(btn_at)}" + "".join(f"[b{i}]" for i in range(len(btn_at))))
            for i, bt in enumerate(btn_at):
                parts.append(f"[b{i}]adelay={int(bt * 1000)}:all=1[bd{i}]")
                labels += f"[bd{i}]"
        for i, (s, e, sp) in enumerate(segs):
            ln = e - s
            fades = "afade=t=in:d=0.08," if i > 0 else ""
            if i < n - 1:
                fades += f"afade=t=out:st={max(0.0, ln - 0.2)}:d=0.2,"
            parts.append(f"[s{i}]atrim={s}:{e},asetpts=PTS-STARTPTS,{fades}adelay={int(place[i] * 1000)}:all=1[v{i}]")
            labels += f"[v{i}]"
        k = 2 + len(btn_at) + n
        parts.append(f"{labels}amix=inputs={k}:duration=longest:normalize=0,atrim=0:{total},alimiter=limit=0.89:level=false[out]")
        enc = ["-c:a", "pcm_s16le"] if fmt == "wav" else ["-b:a", "64k"]
        _ff("-i", opening, "-i", button, "-i", ending, "-i", voice, "-filter_complex", ";".join(parts),
            "-map", "[out]", "-ac", "1", *enc, out)

    render(dst)

    # ---- 发布前检查：每种音乐只能在它该响的时间段里响，正文完全没有音乐 ----
    windows = {"o": [(0.0, o_end + 0.1)], "b": [(bt - 0.05, bt + btn + 0.1) for bt in btn_at], "e": [(e_in - 0.05, total + 0.1)]}
    tmp = dst + ".check.wav"
    problems = []
    ref = {}
    for key, name in (("o", "片头"), ("b", "换段"), ("e", "片尾")):
        render(tmp, keep=(key,), fmt="wav")
        lv = _levels(tmp, 0.25)
        # 记下这几处「只有这一种音乐、没有人声」的时间段的响度，成品检查时拿来对照
        if key == "o":
            ref["intro"] = [0.5, 3.5, round(lufs(tmp, 0.5, 3.0), 1)]
        elif key == "e":
            ref["outro"] = [round(up1 + 0.5, 2), round(up1 + 4.5, 2), round(lufs(tmp, up1 + 0.5, 4.0), 1)]
        elif btn_at:
            ref["button"] = [round(btn_at[0] + 0.9, 2), round(btn_at[0] + 1.9, 2), round(lufs(tmp, btn_at[0] + 0.9, 1.0), 1)]
        inside = lambda t: any(a - 0.3 <= t <= b + 0.3 for a, b in windows[key])  # 0.25 秒一格，边上留一格的余量
        loud_out = [i * 0.25 for i, v in enumerate(lv) if v > -70 and not inside(i * 0.25 + 0.125)]
        if loud_out:
            problems.append(f"{name}音乐在不该响的地方出现（第 {loud_out[0]:.1f} 秒等 {len(loud_out)} 处）")
        for a, b in windows[key]:
            seg = lv[int((a + 0.3) / 0.25):int(max(a + 0.6, b - 0.5) / 0.25)]
            if not seg or max(seg) < -50:
                problems.append(f"{name}音乐在 {a:.1f} 秒该响却没有声音")
    # 全部音乐合在一起：正文（片头收尾之后、片尾进来之前，除了换段）必须完全安静
    render(tmp, keep=("o", "b", "e"), fmt="wav")
    lv = _levels(tmp, 0.25)
    allw = [w for ws in windows.values() for w in ws]
    body_loud = [i * 0.25 for i, v in enumerate(lv) if v > -70 and not any(a - 0.3 <= i * 0.25 + 0.125 <= b + 0.3 for a, b in allw)]
    if body_loud:
        problems.append(f"正文里有音乐（第 {body_loud[0]:.1f} 秒等 {len(body_loud)} 处）")
    # 同一时刻只能有一种音乐
    for (k1, w1), (k2, w2) in [(("o", windows["o"]), ("b", windows["b"])), (("o", windows["o"]), ("e", windows["e"])),
                               (("b", windows["b"]), ("e", windows["e"]))]:
        for a1, b1 in w1:
            for a2, b2 in w2:
                if min(b1, b2) - max(a1, a2) > 0.3:
                    problems.append(f"两种音乐在 {max(a1, a2):.1f} 秒重叠")
    os.remove(tmp)
    if problems:
        raise RuntimeError("；".join(problems))
    print(f"[music] 检查通过：片头 0–{o_end:.0f} 秒，换段 {len(btn_at)} 次，片尾 {e_in:.0f} 秒起，正文无音乐")
    plan = {"opening": [0.0, round(o_end, 2)], "buttons": [round(x, 2) for x in btn_at], "ending": [round(e_in, 2), round(total, 2)],
            "ref": ref}

    # 字幕和章节跟着挪
    def shift(x: float) -> float:
        for i, (s, e, sp) in enumerate(segs):
            if x < e or i == n - 1:
                return place[i] + min(max(x - s, 0.0), e - s)
            if x < segs[i + 1][0]:      # 落在切掉的停顿里：算到下一段开头
                return place[i + 1]
        return place[-1]

    new_cues = [(round(shift(a), 3), round(shift(b) if b > a else shift(a), 3), txt) for a, b, txt in cues]
    new_ch = [(0.0, bounds[0][1] if bounds else "")]
    for i, (tt, name) in enumerate(bounds[1:]):
        # 第一章从开场音乐收尾时开始；之后每章从换段音乐开始
        ct = place[1] - 0.3 if i == 0 else btn_at[i - 1]
        new_ch.append((round(ct, 3), name))
    return new_cues, (new_ch if len(bounds) >= 2 else []), plan
