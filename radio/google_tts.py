"""用 Google Cloud Text-to-Speech（比如 Chirp 3 HD）把稿子转成 mp3。

一段一段地请求（每段几百字），拿回的是 WAV，拼起来以后再统一转成 mp3。
因为每段的长度是准确的，所以每句话的开始时间也能算出来（段内按字数分配）。
密钥从环境变量 GOOGLE_TTS_API_KEY 读取，放在请求头里，不会打印出来。
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import wave

API = "https://texttospeech.googleapis.com/v1/text:synthesize"
MAX_CHARS = 700  # 一次请求的上限是 5000 字节，日语一个字约 3 字节，留足余量
SENT_RE = re.compile(r"[^。！？!?\n]*[。！？!?]+[」』）)]*|[^。！？!?\n]+")


def _sentences(par: str) -> list[str]:
    return [s.strip() for s in SENT_RE.findall(par) if s.strip()]


MAX_SENT = 70  # Google 对一句话的长度有上限，太长的句子在“、”处断开再送过去


def _speakable(sent: str) -> str:
    """把太长的句子在“、”处改成“。”（只改送去合成的文字，文字稿不变）。"""
    out, cur = [], sent
    while len(cur) > MAX_SENT:
        cut = cur.rfind("、", 0, MAX_SENT)
        if cut <= 0:
            cut = cur.find("、", MAX_SENT)
        if cut <= 0:
            break
        out.append(cur[:cut] + "。")
        cur = cur[cut + 1:]
    out.append(cur)
    return "".join(out)


def _chunks(text: str) -> list[list[str]]:
    """按段落切，太长的段落再按句子切。每块是一组句子。"""
    out = []
    for par in re.split(r"\n\s*\n|\n", text):
        sents = _sentences(par)
        cur, n = [], 0
        for s in sents:
            if cur and n + len(s) > MAX_CHARS:
                out.append(cur)
                cur, n = [], 0
            cur.append(s)
            n += len(s)
        if cur:
            out.append(cur)
    return out


def _request(text: str, lang: str, voice: str, rate: float, tries: int = 4) -> bytes:
    key = os.environ.get("GOOGLE_TTS_API_KEY", "")
    if not key:
        raise RuntimeError("没有设置 GOOGLE_TTS_API_KEY")
    body = {
        "input": {"text": text},
        "voice": {"languageCode": lang, "name": voice},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000, "speakingRate": rate},
    }
    last = None
    for i in range(1, tries + 1):
        req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST",
                                     headers={"X-Goog-Api-Key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return base64.b64decode(json.load(r)["audioContent"])
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}"
            if e.code in (400, 401, 403):
                break
        except Exception as e:
            last = str(e)
        print(f"[google-tts] 第 {i} 次失败：{last}")
        time.sleep(5 * i)
    raise RuntimeError(f"Google TTS 失败：{last}")


def synthesize(text: str, out_path: str, voice: str, lang: str = "ja-JP", rate: float = 1.0,
               gap: float = 0.35, head_gap: float = 0.8) -> list:
    """生成 mp3，返回每句的 (开始秒, 结束秒, 文字)。段与段之间加一点停顿。

    “オープニング”“第一部：……”“エンディング”这样的小标题不念出来，
    只在那里停一下，并记下时间，用来做章节。
    """
    from .extras import HEAD_RE

    pcm, cues, sr, t = bytearray(), [], 24000, 0.0
    silence = b"\x00\x00" * int(sr * gap)
    for sents in _chunks(text):
        if len(sents) == 1 and HEAD_RE.match(sents[0]):
            cues.append((round(t, 3), round(t, 3), sents[0]))
            pcm += b"\x00\x00" * int(sr * head_gap)
            t += head_gap
            continue
        data = _request("".join(_speakable(x) for x in sents), lang, voice, rate)
        with wave.open(io.BytesIO(data)) as w:
            sr = w.getframerate()
            frames = w.readframes(w.getnframes())
        dur = len(frames) / 2 / sr
        total = sum(len(s) for s in sents) or 1
        a = t
        for s in sents:
            b = a + dur * len(s) / total
            cues.append((round(a, 3), round(b, 3), s))
            a = b
        pcm += frames + silence
        t += dur + gap
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "all.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(bytes(pcm))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", wav, "-ac", "1", "-b:a", "48k",
                        "-codec:a", "libmp3lame", out_path], check=True)
    print(f"[google-tts] 共 {len(cues)} 句，约 {int(t)} 秒")
    return cues
