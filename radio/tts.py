"""用 edge-tts 把稿子转成 mp3。"""

from __future__ import annotations

import asyncio
import os
import time

import edge_tts


async def _speak(text: str, voice: str, rate: str, pitch: str, out_path: str) -> list:
    """生成 mp3，同时记下每一句的开始和结束时间（用来做同步文字稿和章节）。"""
    proxy = os.environ.get("EDGE_TTS_PROXY") or None
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, proxy=proxy, boundary="SentenceBoundary")
    cues = []
    with open(out_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "SentenceBoundary":
                start = chunk["offset"] / 1e7
                cues.append((start, start + chunk["duration"] / 1e7, chunk["text"]))
    return cues


def synthesize(text: str, out_path: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz", tries: int = 3) -> list:
    last = None
    for i in range(1, tries + 1):
        try:
            cues = asyncio.run(_speak(text, voice, rate, pitch, out_path))
            if os.path.getsize(out_path) > 1000:
                return cues
            raise RuntimeError("生成的文件是空的")
        except Exception as e:
            last = e
            print(f"[tts] 第 {i} 次失败：{e}")
            time.sleep(10 * i)
    raise RuntimeError(f"edge-tts 连续 {tries} 次失败：{last}")


def mp3_seconds(path: str) -> int:
    """时长（秒）。有 ffprobe 就用它量；没有就按 edge-tts 默认的 48kbps 用文件大小估算。"""
    try:
        import subprocess
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60)
        return max(1, round(float(r.stdout.strip())))
    except Exception:
        return max(1, round(os.path.getsize(path) * 8 / 48000))
