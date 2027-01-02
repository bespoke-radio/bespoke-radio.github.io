"""抽查用：从配好乐的成品里剪出开头、第一次换段、结尾三个片段，做成一个试听页（只放混好的片段，不放原曲）。
用法：python tools/excerpts.py site 输出目录
"""
import html
import json
import os
import subprocess
import sys

root, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
rows = ""
for sub, label in (("", "中文"), ("ja", "日文")):
    eps = json.load(open(os.path.join(root, sub, "episodes.json"), encoding="utf-8"))
    for e in eps:
        if not e.get("music"):
            continue
        p = e["music_plan"]
        src = os.path.join(root, sub, e["audio"])
        cuts = [("开头", 0, p["opening"][1] + 15)]
        if p["buttons"]:
            cuts.append(("第一次换段", max(0, p["buttons"][0] - 12), 30))
        cuts.append(("结尾", max(0, p["ending"][0] - 15), p["ending"][1] - p["ending"][0] + 16))
        rows += f"<h3>{html.escape(label)}：{html.escape(e['title'])}</h3>"
        for name, a, d in cuts:
            fn = f"{sub or 'zh'}-{e['id']}-{len(rows) % 100000}.mp3"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(a), "-t", str(d), "-i", src, "-c", "copy", os.path.join(out, fn)], check=True)
            rows += f'<div class="v">{html.escape(name)}<audio controls preload="none" src="{fn}"></audio></div>'
page = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>配乐抽查</title>
<style>body{{font-family:sans-serif;max-width:680px;margin:2em auto;padding:0 1em}}.v{{margin:.6em 0}}audio{{width:100%}}</style>
<h1>配乐抽查</h1><p>每期剪出开头、第一次换段、结尾三段。音乐：魔王魂</p>{rows}"""
open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(page)
print("片段页完成")
